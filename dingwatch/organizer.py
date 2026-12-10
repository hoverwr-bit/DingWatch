#!/usr/bin/env python3
"""Dry-Run Smart Filing & 1-Click Undo Engine for DingWatch v1.2.

Organizes messy Desktop / Downloads (or any user-selected local folder) into clean
date & category buckets under a target root (default ~/Documents/Organized).

Safety Iron Laws:
1. Dry-run preview first — plan_smart_filing() NEVER mutates the filesystem.
2. Zero overwrites — identical SHA-256 destinations are skipped; differing files get
   an explicit 'stem (2).ext' suffix shown in the preview before apply.
3. Protected paths, symlinks, dotfiles, bundles (.app/.pkg), active partial downloads,
   and recently modified files (< min_age_minutes) are always skipped.
4. Cross-volume moves execute copy2 -> SHA-256 verify -> unlink src.
5. Every applied batch writes a persistent SQLite Undo ledger (filing_batches +
   filing_moves) so users can revert any batch in one click.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from .adapters.base import is_protected_path
from .store import AppError, AppStore, now_iso, resolve_path

INACTIVE_DOWNLOAD_EXTS = {".download", ".crdownload", ".part", ".tmp", ".partial"}
BUNDLE_SUFFIXES = {".app", ".bundle", ".framework", ".xcodeproj", ".xcworkspace", ".photoslibrary"}

DOCUMENT_EXTS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".pages", ".numbers", ".key", ".md", ".txt", ".rtf", ".csv", ".odt", ".ods",
}
MEDIA_EXTS = {
    ".png", ".jpg", ".jpeg", ".heic", ".heif", ".webp", ".gif", ".svg", ".bmp", ".tiff",
    ".mp4", ".mov", ".mkv", ".avi", ".mp3", ".m4a", ".wav", ".flac",
}
ARCHIVE_EXTS = {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar"}
INSTALLER_EXTS = {".dmg", ".pkg", ".iso", ".msi", ".exe"}

_INVOICE_RE = re.compile(
    r"(?:invoice|receipt|billing|tax[\s_-]?form|statement|reimburse|发票|收据|报销|账单|电子票)",
    re.IGNORECASE,
)
_CONTRACT_RE = re.compile(
    r"(?:contract|agreement|\bnda\b|quotation|quote|proposal|po[\s_-]?\d|合同|协议|报价单|采购单)",
    re.IGNORECASE,
)
_SCREENSHOT_RE = re.compile(
    r"^(?:screenshot|screen[\s_-]?shot|cleanshot|snipaste|截屏|截图|微信图片|wx_camera|img_\d{4})",
    re.IGNORECASE,
)


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _lookup_indexed_text_hints(store: AppStore, filenames: list[str]) -> dict[str, str]:
    """Fetch OCR / extracted text snippets from DingWatch SQLite index by title (read-only)."""
    if not filenames:
        return {}
    hints: dict[str, str] = {}
    conn = store.connect()
    try:
        # Query in bounded chunks to avoid SQLite variable limits
        unique_names = list(dict.fromkeys(filenames))
        for i in range(0, len(unique_names), 100):
            chunk = unique_names[i : i + 100]
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"""
                SELECT title, summary, content_text
                FROM items
                WHERE is_latest = 1 AND archived = 0 AND title IN ({placeholders})
                """,
                chunk,
            ).fetchall()
            for r in rows:
                snippet = f"{r['summary'] or ''} {(r['content_text'] or '')[:600]}".strip()
                if snippet:
                    hints[r["title"]] = snippet
    finally:
        conn.close()
    return hints


def _classify_file(
    name: str,
    mtime: float,
    *,
    ocr_hint: str = "",
    include_other: bool = False,
) -> tuple[str, str, str, bool]:
    """Return (bucket_key, bucket_label, relative_subdir, ocr_matched)."""
    dt_obj = dt.datetime.fromtimestamp(mtime)
    year = dt_obj.strftime("%Y")
    ym = dt_obj.strftime("%Y-%m")
    ext = Path(name).suffix.lower()
    stem = Path(name).stem

    # 1) Finance / Invoices (filename or OCR text)
    if _INVOICE_RE.search(stem):
        return "finance", "Invoices & Receipts", os.path.join("Finance", year), False
    if ocr_hint and _INVOICE_RE.search(ocr_hint):
        return "finance", "Invoices & Receipts (OCR)", os.path.join("Finance", year), True

    # 2) Contracts & Quotes (filename or OCR text)
    if _CONTRACT_RE.search(stem):
        return "contracts", "Contracts & Quotes", os.path.join("Contracts", year), False
    if ocr_hint and _CONTRACT_RE.search(ocr_hint):
        return "contracts", "Contracts & Quotes (OCR)", os.path.join("Contracts", year), True

    # 3) Screenshots
    if ext in {".png", ".jpg", ".jpeg", ".webp", ".heic"} and _SCREENSHOT_RE.search(stem):
        return "screenshots", "Screenshots", os.path.join("Screenshots", ym), False

    # 4) Installers
    if ext in INSTALLER_EXTS:
        return "installers", "Installers", "Installers", False

    # 5) Documents
    if ext in DOCUMENT_EXTS:
        return "documents", "Documents & PDFs", os.path.join("Documents", year), False

    # 6) Archives
    if ext in ARCHIVE_EXTS or name.lower().endswith(".tar.gz"):
        return "archives", "Archives", os.path.join("Archives", year), False

    # 7) Media
    if ext in MEDIA_EXTS:
        return "media", "Images & Media", os.path.join("Media", ym), False

    if include_other:
        return "other", "Other Files", os.path.join("Other", year), False
    return "", "", "", False


def _allocate_non_colliding_dst(src_path: str, desired_dst: str, reserved: set[str]) -> tuple[str, str]:
    """Return (final_dst, status) where status is 'ready' or 'duplicate_skip'."""
    parent = os.path.dirname(desired_dst)
    base = Path(desired_dst)
    stem, suffix = base.stem, base.suffix

    # If desired destination already exists on disk, check exact SHA-256 first
    if os.path.exists(desired_dst) and os.path.isfile(desired_dst) and not os.path.islink(desired_dst):
        try:
            if _sha256_file(src_path) == _sha256_file(desired_dst):
                return desired_dst, "duplicate_skip"
        except OSError:
            pass

    cand = desired_dst
    idx = 2
    while os.path.exists(cand) or cand in reserved:
        cand = os.path.join(parent, f"{stem} ({idx}){suffix}")
        idx += 1
        if idx > 999:
            raise AppError(f"Too many filename collisions for {base.name}", 409, "collision_overflow")
    reserved.add(cand)
    return cand, "ready"


def default_organize_sources() -> list[str]:
    home = Path.home()
    out: list[str] = []
    for name in ("Desktop", "Downloads"):
        p = home / name
        if p.is_dir() and not p.is_symlink():
            out.append(os.path.realpath(str(p)))
    return out


def default_dest_root() -> str:
    return os.path.join(os.path.realpath(str(Path.home() / "Documents")), "Organized")


def plan_smart_filing(
    store: AppStore,
    sources: list[str] | None = None,
    dest_root: str = "",
    *,
    min_age_minutes: int = 10,
    use_ocr_hints: bool = True,
    include_other: bool = False,
    max_files: int = 300,
) -> dict[str, Any]:
    """Strictly read-only dry-run filing plan for messy local folders."""
    raw_sources = sources if sources else default_organize_sources()
    if not raw_sources:
        raise AppError("Provide at least one source folder to organize", 400, "empty_sources")

    resolved_dest = resolve_path(dest_root or default_dest_root(), "Destination folder", must_exist=False)
    if is_protected_path(resolved_dest):
        raise AppError("Destination overlaps a protected system or credential directory", 403, "protected_destination")

    clean_sources: list[str] = []
    for s in raw_sources[:10]:
        rs = resolve_path(s, "Source folder", must_exist=True)
        if not os.path.isdir(rs):
            raise AppError(f"Source is not a directory: {rs}", 400, "invalid_source")
        if is_protected_path(rs):
            raise AppError(f"Source overlaps a protected directory: {rs}", 403, "protected_source")
        if rs not in clean_sources:
            clean_sources.append(rs)

    now_ts = time.time()
    min_age_sec = max(0, int(min_age_minutes)) * 60
    candidates: list[tuple[str, str, os.stat_result]] = []
    skipped: list[dict[str, str]] = []

    for src_dir in clean_sources:
        try:
            with os.scandir(src_dir) as entries:
                for entry in sorted(entries, key=lambda e: e.name.lower()):
                    if len(candidates) >= max_files:
                        break
                    name = entry.name
                    if name.startswith(".") or name in ("Icon\r", "Thumbs.db", "desktop.ini"):
                        continue
                    try:
                        if entry.is_symlink():
                            skipped.append({"src": entry.path, "reason": "symlink"})
                            continue
                        if is_protected_path(entry.path):
                            skipped.append({"src": entry.path, "reason": "protected"})
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            # Never dismantle folders/git repos/macOS bundles in top-level filing
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        ext = Path(name).suffix.lower()
                        if ext in INACTIVE_DOWNLOAD_EXTS or ext in BUNDLE_SUFFIXES:
                            skipped.append({"src": entry.path, "reason": "active_or_bundle"})
                            continue
                        st = entry.stat(follow_symlinks=False)
                        if min_age_sec > 0 and (now_ts - st.st_mtime) < min_age_sec:
                            skipped.append({"src": entry.path, "reason": "recently_modified"})
                            continue
                        candidates.append((src_dir, entry.path, st))
                    except OSError:
                        skipped.append({"src": entry.path, "reason": "unreadable"})
        except PermissionError:
            skipped.append({"src": src_dir, "reason": "permission_denied"})

    ocr_hints = _lookup_indexed_text_hints(store, [os.path.basename(p) for _, p, _ in candidates]) if use_ocr_hints else {}

    planned_moves: list[dict[str, Any]] = []
    bucket_summary: dict[str, dict[str, Any]] = {}
    reserved: set[str] = set()
    total_bytes = 0

    for _src_dir, src_path, st in candidates:
        name = os.path.basename(src_path)
        hint_text = ocr_hints.get(name, "")
        bucket_key, bucket_label, rel_sub, ocr_matched = _classify_file(
            name, st.st_mtime, ocr_hint=hint_text, include_other=include_other
        )
        if not bucket_key:
            skipped.append({"src": src_path, "reason": "uncategorized"})
            continue

        desired_dst = os.path.join(resolved_dest, rel_sub, name)
        if os.path.abspath(src_path) == os.path.abspath(desired_dst):
            skipped.append({"src": src_path, "reason": "already_organized"})
            continue

        final_dst, status = _allocate_non_colliding_dst(src_path, desired_dst, reserved)
        if status == "duplicate_skip":
            skipped.append({"src": src_path, "reason": "exact_duplicate_at_destination"})
            continue

        age_days = int((now_ts - st.st_mtime) / 86400)
        stale_installer = bucket_key == "installers" and age_days >= 30
        item = {
            "src": src_path,
            "dst": final_dst,
            "filename": name,
            "bucket": bucket_key,
            "bucket_label": bucket_label,
            "size": int(st.st_size),
            "age_days": age_days,
            "ocr_matched": ocr_matched,
            "stale_installer_hint": stale_installer,
        }
        planned_moves.append(item)
        total_bytes += int(st.st_size)
        bs = bucket_summary.setdefault(bucket_key, {"bucket": bucket_key, "label": bucket_label, "count": 0, "bytes": 0})
        bs["count"] += 1
        bs["bytes"] += int(st.st_size)

    return {
        "ok": True,
        "dry_run": True,
        "sources": clean_sources,
        "dest_root": resolved_dest,
        "use_ocr_hints": bool(use_ocr_hints),
        "planned_count": len(planned_moves),
        "total_bytes": total_bytes,
        "buckets": sorted(bucket_summary.values(), key=lambda x: (-x["count"], x["bucket"])),
        "moves": planned_moves,
        "skipped_count": len(skipped),
        "skipped_sample": skipped[:30],
    }


def _safe_move_file(src: str, dst: str) -> str:
    """Move src -> dst without overwriting. Cross-volume moves verify SHA-256 before unlinking src."""
    if os.path.exists(dst) or os.path.islink(dst):
        raise AppError(f"Refusing to overwrite existing destination: {dst}", 409, "destination_exists")
    sha = _sha256_file(src)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        # Fast atomic same-filesystem move
        os.rename(src, dst)
        return sha
    except OSError:
        # Cross-device move: copy2 -> verify SHA-256 -> atomic rename -> unlink src
        tmp_dst = f"{dst}.dingwatch-move-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        try:
            shutil.copy2(src, tmp_dst)
            copied_sha = _sha256_file(tmp_dst)
            if copied_sha != sha:
                raise AppError("SHA-256 mismatch during cross-volume move; source left intact", 500, "hash_mismatch")
            os.replace(tmp_dst, dst)
            os.unlink(src)
            return sha
        except Exception:
            if os.path.exists(tmp_dst):
                try:
                    os.unlink(tmp_dst)
                except OSError:
                    pass
            raise


def apply_smart_filing(store: AppStore, moves: list[dict[str, Any]], *, dest_root: str = "") -> dict[str, Any]:
    """Execute user-confirmed filing moves and persist an Undo ledger batch in SQLite."""
    if not isinstance(moves, list) or not moves:
        raise AppError("Select at least one planned file move to apply", 400, "empty_moves")

    batch_id = f"flt_{uuid.uuid4().hex[:12]}"
    created_at = now_iso()
    applied: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    total_bytes = 0
    inferred_root = dest_root

    for entry in moves[:500]:
        if not isinstance(entry, dict):
            continue
        raw_src = str(entry.get("src") or "").strip()
        raw_dst = str(entry.get("dst") or "").strip()
        bucket = str(entry.get("bucket") or "other")[:40]
        if not raw_src or not raw_dst:
            continue
        try:
            src = resolve_path(raw_src, "Source file", must_exist=True)
            dst = resolve_path(raw_dst, "Destination file", must_exist=False)
            if is_protected_path(src) or is_protected_path(dst):
                raise AppError("Move touches a protected path", 403, "protected_path")
            if not os.path.isfile(src) or os.path.islink(src):
                raise AppError("Source is not a regular file", 400, "not_a_file")
            if os.path.abspath(src) == os.path.abspath(dst):
                continue
            size = os.path.getsize(src)
            sha = _safe_move_file(src, dst)
            if not inferred_root:
                inferred_root = os.path.dirname(os.path.dirname(dst))
            applied.append({"src": src, "dst": dst, "bucket": bucket, "sha256": sha, "size": size})
            total_bytes += size
        except AppError as exc:
            errors.append({"src": raw_src, "dst": raw_dst, "error": exc.message})
        except OSError as exc:
            errors.append({"src": raw_src, "dst": raw_dst, "error": str(exc)})

    if applied:
        with store._write_lock:
            conn = store.connect()
            try:
                conn.execute(
                    """
                    INSERT INTO filing_batches (id, dest_root, status, moved_count, total_bytes, created_at)
                    VALUES (?, ?, 'applied', ?, ?, ?)
                    """,
                    (batch_id, inferred_root or default_dest_root(), len(applied), total_bytes, created_at),
                )
                conn.executemany(
                    """
                    INSERT INTO filing_moves (batch_id, src_path, dst_path, bucket, sha256, size, status)
                    VALUES (?, ?, ?, ?, ?, ?, 'moved')
                    """,
                    [(batch_id, m["src"], m["dst"], m["bucket"], m["sha256"], m["size"]) for m in applied],
                )
                conn.commit()
            finally:
                conn.close()

    return {
        "ok": True,
        "batch_id": batch_id if applied else "",
        "moved_count": len(applied),
        "total_bytes": total_bytes,
        "error_count": len(errors),
        "errors": errors[:20],
        "can_undo": bool(applied),
    }


def list_filing_history(store: AppStore, *, limit: int = 20) -> dict[str, Any]:
    conn = store.connect()
    try:
        rows = conn.execute(
            """
            SELECT id, dest_root, status, moved_count, total_bytes, created_at, undone_at
            FROM filing_batches
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (max(1, min(100, int(limit))),),
        ).fetchall()
        items = [dict(r, can_undo=(r["status"] in ("applied", "partial_undone"))) for r in rows]
    finally:
        conn.close()
    return {"ok": True, "batches": items}


def undo_filing_batch(store: AppStore, batch_id: str) -> dict[str, Any]:
    """Revert an applied filing batch back to original source paths without overwriting occupied paths."""
    conn = store.connect()
    try:
        batch = conn.execute("SELECT * FROM filing_batches WHERE id = ?", (batch_id,)).fetchone()
        if not batch:
            raise AppError(f"Filing batch not found: {batch_id}", 404, "batch_not_found")
        if batch["status"] == "undone":
            raise AppError("This filing batch has already been undone", 409, "already_undone")
        moves = conn.execute(
            "SELECT * FROM filing_moves WHERE batch_id = ? AND status = 'moved' ORDER BY id DESC",
            (batch_id,),
        ).fetchall()
    finally:
        conn.close()

    restored = 0
    conflicts: list[dict[str, str]] = []
    undone_ids: list[int] = []

    for row in moves:
        src_orig = row["src_path"]
        dst_cur = row["dst_path"]
        if not os.path.isfile(dst_cur) or os.path.islink(dst_cur):
            conflicts.append({"src": src_orig, "dst": dst_cur, "error": "Moved file no longer exists at destination"})
            continue
        if os.path.exists(src_orig) or os.path.islink(src_orig):
            conflicts.append({"src": src_orig, "dst": dst_cur, "error": "Original path is now occupied; refusing to overwrite"})
            continue
        try:
            if row["sha256"] and _sha256_file(dst_cur) != row["sha256"]:
                conflicts.append({"src": src_orig, "dst": dst_cur, "error": "File modified since move; refusing automatic undo"})
                continue
            _safe_move_file(dst_cur, src_orig)
            restored += 1
            undone_ids.append(int(row["id"]))
        except (AppError, OSError) as exc:
            conflicts.append({"src": src_orig, "dst": dst_cur, "error": str(exc)})

    new_status = "undone" if not conflicts else ("partial_undone" if restored > 0 else "applied")
    with store._write_lock:
        conn = store.connect()
        try:
            for mid in undone_ids:
                conn.execute("UPDATE filing_moves SET status = 'undone' WHERE id = ?", (mid,))
            conn.execute(
                "UPDATE filing_batches SET status = ?, undone_at = CASE WHEN ? = 'undone' THEN ? ELSE undone_at END WHERE id = ?",
                (new_status, new_status, now_iso(), batch_id),
            )
            conn.commit()
        finally:
            conn.close()

    return {
        "ok": True,
        "batch_id": batch_id,
        "status": new_status,
        "restored_count": restored,
        "conflict_count": len(conflicts),
        "conflicts": conflicts[:20],
    }
