#!/usr/bin/env python3
"""Local-first offline image OCR engine powered by macOS Vision.framework."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .store import AppError, AppStore, path_within

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".heic", ".tiff", ".tif", ".bmp", ".gif"}


def is_image_filename(name: str) -> bool:
    return os.path.splitext((name or "").lower())[1] in IMAGE_EXTS


def find_ocr_binary(store: AppStore | None = None) -> str | None:
    """Locate prebuilt dingwatch-ocr helper binary if available."""
    env_bin = os.environ.get("DINGWATCH_OCR_BIN", "").strip()
    if env_bin and os.path.isfile(env_bin) and os.access(env_bin, os.X_OK):
        return env_bin

    candidates: list[Path] = []
    repo_root = Path(__file__).resolve().parent.parent
    candidates.append(repo_root / "macos" / "dingwatch-ocr")
    # Inside macOS .app bundle: Resources/app/dingwatch/ocr.py -> Contents/MacOS/dingwatch-ocr
    candidates.append(repo_root.parent.parent / "MacOS" / "dingwatch-ocr")
    if store is not None:
        candidates.append(Path(store.root) / "bin" / "dingwatch-ocr")

    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def ensure_ocr_binary(store: AppStore | None = None) -> str | None:
    """Return existing OCR helper or compile it once locally on macOS via swiftc."""
    existing = find_ocr_binary(store)
    if existing:
        return existing
    if platform.system() != "Darwin":
        return None
    swiftc = shutil.which("swiftc")
    swift_src = Path(__file__).resolve().parent.parent / "macos" / "ocr_helper.swift"
    if not swiftc or not swift_src.is_file():
        return None
    out_dir = Path(store.root) / "bin" if store is not None else (Path(__file__).resolve().parent.parent / "macos")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_bin = out_dir / "dingwatch-ocr"
    tmp_bin = out_dir / f"dingwatch-ocr.tmp.{os.getpid()}"
    try:
        proc = subprocess.run(
            [
                swiftc,
                "-O",
                "-framework",
                "Vision",
                "-framework",
                "ImageIO",
                "-framework",
                "PDFKit",
                "-framework",
                "Cocoa",
                str(swift_src),
                "-o",
                str(tmp_bin),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode == 0 and tmp_bin.is_file():
            os.chmod(tmp_bin, 0o755)
            os.replace(tmp_bin, out_bin)
            return str(out_bin)
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        if tmp_bin.exists():
            try:
                tmp_bin.unlink()
            except OSError:
                pass
    return None


def extract_image_text(image_path: str, store: AppStore | None = None, timeout: int = 30) -> str:
    """Run local macOS Vision OCR on an image file and return recognized UTF-8 text."""
    ocr_bin = ensure_ocr_binary(store)
    if not ocr_bin:
        raise AppError(
            "Local OCR helper is unavailable (requires macOS Vision / swiftc)",
            503,
            "ocr_unavailable",
        )
    safe_env = {k: v for k, v in os.environ.items() if not any(t in k.upper() for t in ("KEY", "UIN", "SECRET", "TOKEN", "PASSWORD"))}
    try:
        proc = subprocess.run([ocr_bin, image_path], capture_output=True, text=True, timeout=timeout, env=safe_env)
    except subprocess.TimeoutExpired:
        raise AppError("Local OCR timed out", 504, "ocr_timeout")
    except OSError as exc:
        raise AppError(f"Failed to invoke OCR helper: {type(exc).__name__}", 500, "ocr_failed")
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip()[:200]
        raise AppError(f"OCR failed: {detail or 'unreadable image'}", 422, "ocr_failed")
    return (proc.stdout or "").strip()


def extract_pdf_text(pdf_path: str, store: AppStore | None = None, timeout: int = 45) -> str:
    """Extract embedded text (with automatic Vision OCR on scanned pages) from a PDF on macOS."""
    ocr_bin = ensure_ocr_binary(store)
    if not ocr_bin:
        return ""
    safe_env = {k: v for k, v in os.environ.items() if not any(t in k.upper() for t in ("KEY", "UIN", "SECRET", "TOKEN", "PASSWORD"))}
    try:
        proc = subprocess.run([ocr_bin, pdf_path], capture_output=True, text=True, timeout=timeout, env=safe_env)
        if proc.returncode == 0:
            return (proc.stdout or "").strip()[:64000]
    except (OSError, subprocess.SubprocessError):
        return ""
    return ""


def ocr_stored_item(store: AppStore, item_id: str) -> dict[str, Any]:
    """Run local Vision OCR / PDFKit extraction on a stored attachment and index into FTS5."""
    item = store.get_item(item_id)
    if not item:
        raise AppError("Item not found", 404, "not_found")
    if not item.get("object_path"):
        raise AppError("Item has no local attachment file to OCR", 400, "no_attachment")
    fname = item.get("relative_path") or item.get("title") or ""
    is_pdf = fname.lower().endswith(".pdf")
    if not (is_image_filename(fname) or is_pdf):
        raise AppError("Local Vision/PDFKit extraction supports image and PDF attachments", 400, "unsupported_media")

    full_path = os.path.realpath(os.path.join(store.root, item["object_path"]))
    if not path_within(full_path, store.objects_dir) or not os.path.isfile(full_path):
        raise AppError("Attachment object missing or invalid", 404, "object_missing")

    text = extract_pdf_text(full_path, store=store) if is_pdf else extract_image_text(full_path, store=store)
    existing = (item.get("content_text") or "").strip()
    if existing and text and text not in existing and "[OCR]" not in existing:
        merged_text = f"{existing}\n\n[OCR]\n{text}"
    else:
        merged_text = text or existing
    updated = store.update_item_content(item_id, merged_text, extra_tags=["pdf" if is_pdf else "ocr"])
    return {"item": updated, "chars": len(text), "text": text}
