#!/usr/bin/env python3
"""Local directory / mounted SMB share incremental collector with mtime manifest & Office text extraction."""

from __future__ import annotations

import datetime as dt
import fnmatch
import json
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from ..ocr import extract_image_text, extract_pdf_text, is_image_filename
from ..store import AppError, assert_write_allowed, atomic_json, local_tz, resolve_path
from .base import BaseAdapter, classify_tags, extract_preview_text, is_protected_path

MAX_SCAN_FILES = 10000
DEFAULT_EXCLUDE_DIRS = (".git", "node_modules", "__pycache__", ".venv", ".mypy_cache", ".pytest_cache")
OFFICE_EXTS = {".docx", ".xlsx", ".pptx"}
MAX_OFFICE_ZIP_BYTES = 20 * 1024 * 1024
MAX_OFFICE_XML_READ = 2 * 1024 * 1024


def extract_office_text(file_path: str, filename: str) -> str:
    """Zero-dependency text extraction for .docx, .xlsx, .pptx using stdlib zipfile + ElementTree."""
    ext = os.path.splitext(filename.lower())[1]
    if ext not in OFFICE_EXTS:
        return ""
    try:
        if os.path.getsize(file_path) > MAX_OFFICE_ZIP_BYTES:
            return ""
        chunks: list[str] = []
        total_xml = 0
        with zipfile.ZipFile(file_path, "r") as zf:
            names = zf.namelist()
            if ext == ".docx":
                targets = [n for n in names if n in ("word/document.xml", "word/header1.xml", "word/footer1.xml")]
            elif ext == ".xlsx":
                targets = [n for n in names if n == "xl/sharedStrings.xml" or (n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))]
            else:
                targets = sorted(n for n in names if n.startswith("ppt/slides/slide") and n.endswith(".xml"))
            for member in targets[:40]:
                info = zf.getinfo(member)
                if info.file_size > MAX_OFFICE_XML_READ or total_xml + info.file_size > MAX_OFFICE_XML_READ * 3:
                    continue
                total_xml += info.file_size
                raw_xml = zf.read(member)
                try:
                    root = ET.fromstring(raw_xml)
                except ET.ParseError:
                    continue
                texts = [el.text.strip() for el in root.iter() if el.text and el.text.strip()]
                if texts:
                    chunks.append(" ".join(texts))
                if sum(len(c) for c in chunks) >= 64000:
                    break
        return re.sub(r"\s+", " ", "\n".join(chunks)).strip()[:64000]
    except (OSError, zipfile.BadZipFile, KeyError, ValueError):
        return ""


def _decode_text_smart(data: bytes, filename: str) -> str:
    preview = extract_preview_text(data, filename)
    if preview and "\ufffd" not in preview[:400]:
        return preview
    for enc in ("utf-8-sig", "gb18030", "big5", "utf-16"):
        try:
            decoded = data.decode(enc)
            if decoded.strip():
                return decoded[:64000]
        except UnicodeDecodeError:
            continue
    return preview


def scan_local_dir(
    raw_root: str,
    maximum: int,
    *,
    include_globs: list[str] | None = None,
    exclude_globs: list[str] | None = None,
) -> tuple[str, list[tuple[str, int, int]], int, int]:
    """Scan local directory returning ``(root, [(path, size, mtime_ns)], skipped, total_bytes)``."""
    root = resolve_path(raw_root, "Source directory", must_exist=True)
    if not os.path.isdir(root) or os.path.islink(root):
        raise AppError("Source must be a regular directory")
    if is_protected_path(root):
        raise AppError("Source directory is inside a protected credential path", 403, "protected_source")

    files: list[tuple[str, int, int]] = []
    skipped = 0
    total = 0
    excludes = list(exclude_globs or [])

    def _is_excluded(rel: str, name: str, is_dir: bool) -> bool:
        if is_dir and name in DEFAULT_EXCLUDE_DIRS:
            return True
        if name == ".DS_Store":
            return True
        return bool(excludes and any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(name, g) for g in excludes))

    def walk(directory: str) -> None:
        nonlocal skipped, total
        try:
            scanner = os.scandir(directory)
        except (PermissionError, FileNotFoundError, OSError):
            skipped += 1
            return
        with scanner as entries:
            for entry in entries:
                try:
                    if entry.is_symlink():
                        skipped += 1
                        continue
                    path = entry.path
                    if is_protected_path(path):
                        skipped += 1
                        continue
                    rel = os.path.relpath(path, root).replace(os.sep, "/")
                    if entry.is_dir(follow_symlinks=False):
                        if _is_excluded(rel, entry.name, True):
                            skipped += 1
                            continue
                        walk(path)
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        skipped += 1
                        continue
                    if _is_excluded(rel, entry.name, False):
                        skipped += 1
                        continue
                    if include_globs and not any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(entry.name, g) for g in include_globs):
                        skipped += 1
                        continue
                    info = entry.stat(follow_symlinks=False)
                except (PermissionError, FileNotFoundError, OSError):
                    skipped += 1
                    continue
                if info.st_size > maximum:
                    skipped += 1
                    continue
                total += info.st_size
                files.append((path, info.st_size, int(info.st_mtime_ns)))
                if len(files) >= MAX_SCAN_FILES:
                    return

    walk(root)
    return root, files, skipped, total


class LocalDirAdapter(BaseAdapter):
    name = "local_dir"
    label = "Local Directory / SMB"
    description = (
        "Incrementally collect files from a local folder or mounted share with (mtime, size) manifest, "
        "Office (.docx/.xlsx/.pptx) text extraction, Vision OCR, and SHA256 deduplication."
    )

    def _manifest_path(self, watcher_id: str) -> Path:
        p = Path(self.store.state_dir) / "local_dir"
        p.mkdir(parents=True, exist_ok=True)
        return p / f"{watcher_id}.json"

    def test_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        cfg = payload.get("config") or {}
        root, files, skipped, total = scan_local_dir(
            payload.get("source") or "",
            int(payload.get("max_bytes") or 64 * 1024 ** 2),
            include_globs=cfg.get("include_globs"),
            exclude_globs=cfg.get("exclude_globs"),
        )
        return {"ok": True, "adapter": self.name, "source": root, "files": len(files), "skipped": skipped, "bytes": total}

    def collect(
        self, watcher: dict[str, Any], *, confirm_large: bool = False
    ) -> tuple[str, dict[str, Any], str | None]:
        cfg = watcher.get("config") or {}
        stats = {"scanned": 0, "added": 0, "duplicates": 0, "unchanged": 0, "failed": 0, "skipped": 0, "bytes": 0}
        root, files, skipped, _total_seen = scan_local_dir(
            watcher["source"],
            watcher["max_bytes"],
            include_globs=cfg.get("include_globs"),
            exclude_globs=cfg.get("exclude_globs"),
        )
        stats["skipped"] = skipped

        manifest_file = self._manifest_path(watcher["id"])
        old_manifest: dict[str, list[int]] = {}
        if manifest_file.is_file():
            try:
                old_manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                old_manifest = {}

        # Filter to only new or modified files before hashing/copying/OCR
        changed: list[tuple[str, str, int, int]] = []
        new_manifest: dict[str, list[int]] = {}
        for path, size, mtime_ns in files:
            rel_path = os.path.relpath(path, root).replace(os.sep, "/")
            stats["scanned"] += 1
            prev = old_manifest.get(rel_path)
            if isinstance(prev, list) and len(prev) == 2 and prev[0] == mtime_ns and prev[1] == size:
                new_manifest[rel_path] = prev
                stats["unchanged"] += 1
                stats["duplicates"] += 1
                continue
            changed.append((path, rel_path, size, mtime_ns))

        store_blobs = bool(cfg.get("store_blobs", True))
        est_write = sum(item[2] for item in changed) if store_blobs else len(changed) * 4096
        if est_write > 0:
            assert_write_allowed(self.store.objects_dir, est_write, confirm_large)
        tz = local_tz()

        for path, rel_path, expected_size, mtime_ns in changed:
            filename = os.path.basename(path)
            try:
                if store_blobs:
                    object_path, digest, size = self.objects.ingest_file(path, expected_size)
                    full_obj = os.path.join(self.store.root, object_path)
                else:
                    import hashlib as _hl
                    h = _hl.sha256()
                    size = 0
                    with open(path, "rb") as _fh:
                        while True:
                            chunk = _fh.read(256 * 1024)
                            if not chunk:
                                break
                            h.update(chunk)
                            size += len(chunk)
                    digest = h.hexdigest()
                    object_path = ""
                    full_obj = path
                mtime = dt.datetime.fromtimestamp(mtime_ns / 1e9, tz).isoformat(timespec="seconds")
                content_text = ""
                extra_tags = ["file"]
                ext = os.path.splitext(filename.lower())[1]
                if ext in OFFICE_EXTS:
                    content_text = extract_office_text(full_obj, filename)
                    extra_tags.append("office")
                elif ext == ".pdf" and size <= 32 * 1024 * 1024:
                    content_text = extract_pdf_text(full_obj, store=self.store)
                    extra_tags.append("pdf")
                elif is_image_filename(filename):
                    if cfg.get("enable_ocr") and size <= 20 * 1024 * 1024:
                        try:
                            content_text = extract_image_text(full_obj, store=self.store)
                            if content_text:
                                extra_tags.append("ocr")
                        except AppError:
                            content_text = ""
                elif size <= 4 * 1024 * 1024:
                    with open(full_obj, "rb") as fh:
                        content_text = _decode_text_smart(fh.read(128 * 1024), filename)
                tags = classify_tags(watcher, rel_path, filename, content_text[:500], extra_tags=extra_tags)
                res = self.store.record_item(
                    watcher,
                    rel_path,
                    filename,
                    item_kind="file",
                    channel=os.path.basename(root),
                    relative_path=rel_path,
                    content_text=content_text,
                    size=size,
                    occurred_at=mtime,
                    sha256=digest,
                    object_path=object_path,
                    tags=tags,
                    extra={"source_path": path, "index_only": not store_blobs} if not store_blobs else {},
                )
                new_manifest[rel_path] = [mtime_ns, size]
                if res["created"]:
                    stats["added"] += 1
                    stats["bytes"] += size
                else:
                    stats["duplicates"] += 1
            except (AppError, OSError):
                stats["failed"] += 1

        atomic_json(str(manifest_file), new_manifest)
        if stats["failed"]:
            status = "partial" if (stats["added"] or stats["duplicates"]) else "failed"
            return status, stats, f"{stats['failed']} file(s) failed to ingest"
        return "success", stats, None
