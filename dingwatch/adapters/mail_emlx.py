#!/usr/bin/env python3
"""Local Apple Mail (.emlx) and standard RFC 5322 (.eml) incremental email collector."""

from __future__ import annotations

import datetime as dt
import email
import email.header
import email.policy
import email.utils
import hashlib
import html as _html
import json
import mimetypes
import os
import re
from pathlib import Path
from typing import Any

from ..ocr import extract_image_text, extract_pdf_text, is_image_filename
from ..store import AppError, assert_write_allowed, atomic_json, local_tz, resolve_path
from .base import BaseAdapter, classify_tags, is_protected_path
from .local_dir import OFFICE_EXTS, extract_office_text

DEFAULT_MAX_MAIL_PER_RUN = 5000
MAX_EMLX_READ_BYTES = 32 * 1024 * 1024
MAX_ATTACHMENT_BYTES = 32 * 1024 * 1024
CHARSET_ALIASES = {
    "gb2312": "gb18030",
    "gbk": "gb18030",
    "x-gbk": "gb18030",
    "unknown-8bit": "utf-8",
    "x-unknown": "utf-8",
}


def parse_emlx_bytes(raw: bytes, *, is_emlx: bool = False) -> email.message.EmailMessage:
    """Parse Apple Mail .emlx (byte-count prefix + RFC822 + plist trailer) or plain .eml."""
    payload = raw
    first_nl = raw.find(b"\n")
    if 0 < first_nl <= 16:
        first_line = raw[:first_nl].strip()
        if first_line.isdigit():
            byte_len = int(first_line)
            start = first_nl + 1
            if 0 < byte_len <= len(raw) - start:
                payload = raw[start : start + byte_len]
            elif is_emlx and byte_len > 0:
                # Truncated >16 MiB .emlx still has the byte-count line 1; strip it so RFC822 headers parse cleanly
                payload = raw[start:]
    return email.message_from_bytes(payload, policy=email.policy.default)


def _strip_html(html_text: str) -> str:
    text = re.sub(r"<!--.*?-->", " ", html_text or "", flags=re.S)
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", _html.unescape(text)).strip()


def _decode_part_text(part: email.message.Message) -> str:
    """Safely decode an email text part with CJK charset aliasing and fallback."""
    charset = (part.get_content_charset() or "utf-8").strip().lower()
    mapped = CHARSET_ALIASES.get(charset, charset)
    raw_bytes = part.get_payload(decode=True)
    if isinstance(raw_bytes, bytes):
        for enc in (mapped, "utf-8", "gb18030", "latin-1"):
            try:
                return raw_bytes.decode(enc)
            except (LookupError, UnicodeDecodeError):
                continue
        return raw_bytes.decode("utf-8", errors="replace")
    try:
        content = part.get_content()
        return content if isinstance(content, str) else ""
    except Exception:
        return ""


def _safe_att_filename(raw_name: str, fallback_ext: str = ".bin", idx: int = 1) -> str:
    base = os.path.basename((raw_name or "").replace("\\", "/").strip())
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", base).strip(". ")
    if not cleaned:
        cleaned = f"attachment_{idx}{fallback_ext}"
    return cleaned[:160]


def _find_apple_mail_external_attachments(emlx_path: str) -> list[dict[str, Any]]:
    """Locate Apple Mail V10 external Attachments/<msg_id>/ files for .emlx / .partial.emlx."""
    p = Path(emlx_path)
    m = re.match(r"^(\d+)(?:\.partial)?\.emlx$", p.name, re.IGNORECASE)
    if not m:
        return []
    msg_num = m.group(1)
    # Apple Mail layout: <Mailbox>.mbox/.../Data/.../Messages/<num>.emlx -> sibling Attachments/<num>/...
    cand_dirs = [
        p.parent.parent / "Attachments" / msg_num,
        p.parent / "Attachments" / msg_num,
    ]
    found: list[dict[str, Any]] = []
    for cdir in cand_dirs:
        if not cdir.is_dir() or cdir.is_symlink():
            continue
        for dirpath, _dirnames, filenames in os.walk(cdir):
            for fname in filenames:
                fpath = Path(dirpath) / fname
                if fpath.is_symlink() or not fpath.is_file() or is_protected_path(str(fpath)):
                    continue
                try:
                    sz = fpath.stat().st_size
                    if 0 < sz <= MAX_ATTACHMENT_BYTES:
                        raw = fpath.read_bytes()
                        found.append(
                            {
                                "filename": _safe_att_filename(fname, idx=len(found) + 1),
                                "content_type": mimetypes.guess_type(fname)[0] or "application/octet-stream",
                                "bytes": raw,
                                "source": "apple_mail_external",
                            }
                        )
                except OSError:
                    continue
    return found


def extract_email_record(path: str, *, extract_attachments: bool = True) -> dict[str, Any]:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as fh:
        raw = fh.read(MAX_EMLX_READ_BYTES)
    is_emlx = path.lower().endswith(".emlx")
    msg = parse_emlx_bytes(raw, is_emlx=is_emlx)

    def _safe_hdr(name: str, default: str = "") -> str:
        try:
            val = msg.get(name)
            return str(val).strip() if val is not None else default
        except Exception:
            return default

    subject = _safe_hdr("Subject", "(No Subject)") or "(No Subject)"
    sender = _safe_hdr("From")
    recipients = _safe_hdr("To")
    message_id = _safe_hdr("Message-ID")
    occurred_at = None
    date_hdr = _safe_hdr("Date")
    if date_hdr:
        try:
            parsed = email.utils.parsedate_to_datetime(date_hdr)
            if parsed is not None:
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=local_tz())
                occurred_at = parsed.astimezone(local_tz()).isoformat(timespec="seconds")
        except (TypeError, ValueError, OverflowError):
            occurred_at = None

    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[str] = []
    attachment_blobs: list[dict[str, Any]] = []
    seen_blob_hashes: set[str] = set()

    if msg.is_multipart():
        for part in msg.walk():
            if part.is_multipart():
                continue
            cdisp = str(part.get_content_disposition() or "").lower()
            ctype = (part.get_content_type() or "application/octet-stream").lower()
            fname = part.get_filename()
            is_att = bool(fname or cdisp == "attachment" or (cdisp == "inline" and ctype.startswith("image/")) or ctype.startswith("image/"))
            if is_att:
                ext_guess = mimetypes.guess_extension(ctype) or ".bin"
                safe_name = _safe_att_filename(str(fname or ""), fallback_ext=ext_guess, idx=len(attachments) + 1)
                attachments.append(safe_name)
                if extract_attachments:
                    payload_bytes = part.get_payload(decode=True)
                    if isinstance(payload_bytes, bytes) and 0 < len(payload_bytes) <= MAX_ATTACHMENT_BYTES:
                        bh = hashlib.sha256(payload_bytes).hexdigest()
                        if bh not in seen_blob_hashes:
                            seen_blob_hashes.add(bh)
                            attachment_blobs.append(
                                {
                                    "filename": safe_name,
                                    "content_type": ctype,
                                    "bytes": payload_bytes,
                                    "source": "mime",
                                }
                            )
                continue
            if ctype not in ("text/plain", "text/html"):
                continue
            content = _decode_part_text(part)
            if not content:
                continue
            if ctype == "text/plain":
                plain_parts.append(content)
            else:
                html_parts.append(content)
    else:
        body = _decode_part_text(msg)
        if body:
            if msg.get_content_type() == "text/html":
                html_parts.append(body)
            else:
                plain_parts.append(body)

    if extract_attachments and is_emlx:
        for ext_blob in _find_apple_mail_external_attachments(path):
            bh = hashlib.sha256(ext_blob["bytes"]).hexdigest()
            if bh not in seen_blob_hashes:
                seen_blob_hashes.add(bh)
                attachment_blobs.append(ext_blob)
                if ext_blob["filename"] not in attachments:
                    attachments.append(ext_blob["filename"])

    body_text = "\n".join(plain_parts).strip()
    if not body_text and html_parts:
        body_text = _strip_html("\n".join(html_parts))

    digest = hashlib.sha256(raw).hexdigest()
    return {
        "subject": subject,
        "sender": sender,
        "recipients": recipients,
        "message_id": message_id,
        "occurred_at": occurred_at,
        "body": body_text[:64000],
        "attachments": attachments,
        "attachment_blobs": attachment_blobs,
        "size": len(raw),
        "sha256": digest,
    }


def scan_mail_dir(raw_root: str, *, since_mtime_ns: int = 0) -> tuple[str, list[tuple[str, int]], int]:
    """Return ``(root, [(path, mtime_ns)] sorted newest-first, perm_errors)``."""
    root = resolve_path(raw_root, "Mail directory", must_exist=True)
    if not os.path.isdir(root) or os.path.islink(root):
        raise AppError("Mail source must be a directory")
    if is_protected_path(root):
        raise AppError("Mail directory overlaps protected credential path", 403, "protected_source")
    files: list[tuple[str, int]] = []
    perm_errors = 0

    def _on_err(_exc: OSError) -> None:
        nonlocal perm_errors
        perm_errors += 1

    for dirpath, _dirnames, filenames in os.walk(root, onerror=_on_err):
        for fname in filenames:
            low = fname.lower()
            if not (low.endswith(".emlx") or low.endswith(".eml")):
                continue
            full = os.path.join(dirpath, fname)
            if os.path.islink(full) or is_protected_path(full):
                continue
            try:
                st = os.stat(full, follow_symlinks=False)
            except OSError:
                continue
            if since_mtime_ns > 0 and st.st_mtime_ns < since_mtime_ns:
                continue
            files.append((full, int(st.st_mtime_ns)))
    # Newest first so recent mail is never dropped when batching large mailboxes
    files.sort(key=lambda pair: pair[1], reverse=True)
    return root, files, perm_errors


class MailEmlxAdapter(BaseAdapter):
    name = "mail_emlx"
    label = "Local Mail (.emlx / .eml)"
    description = (
        "Incrementally extract subjects, senders, CJK bodies, and attachment metadata from local Apple Mail "
        "(.emlx) or RFC822 (.eml) folders."
    )

    def _state_path(self, watcher_id: str) -> Path:
        p = Path(self.store.state_dir) / "mail"
        p.mkdir(parents=True, exist_ok=True)
        return p / f"{watcher_id}.json"

    def test_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        root, files, perm_errors = scan_mail_dir(payload.get("source") or "")
        out: dict[str, Any] = {"ok": True, "adapter": self.name, "source": root, "mail_files": len(files)}
        if perm_errors:
            out["permission_denied"] = True
            out["permission_errors"] = perm_errors
            out["note"] = "Grant Full Disk Access in macOS System Settings if Mail folders were skipped."
        return out

    def collect(
        self, watcher: dict[str, Any], *, confirm_large: bool = False
    ) -> tuple[str, dict[str, Any], str | None]:
        cfg = watcher.get("config") or {}
        max_per_run = max(50, min(int(cfg.get("max_files_per_run") or DEFAULT_MAX_MAIL_PER_RUN), 50000))
        state_file = self._state_path(watcher["id"])
        prev_mtime_ns = 0
        if state_file.is_file():
            try:
                prev_mtime_ns = int(json.loads(state_file.read_text(encoding="utf-8")).get("last_mtime_ns") or 0)
            except (OSError, ValueError):
                prev_mtime_ns = 0

        root, files, perm_errors = scan_mail_dir(watcher["source"], since_mtime_ns=prev_mtime_ns)
        if perm_errors and not files:
            raise AppError(
                "Permission denied reading Mail directory; grant Full Disk Access to DingWatch in macOS System Settings",
                403,
                "tcc_permission_denied",
            )
        batch = files[:max_per_run]
        assert_write_allowed(self.store.root, len(batch) * 4096, confirm_large)
        want_attachments = bool(cfg.get("download_attachments", True))
        attachments_root = (
            resolve_path(str(cfg["attachments_dir"]), "Mail attachments directory")
            if cfg.get("attachments_dir")
            else os.path.join(self.store.root, "downloads", "mail")
        )
        stats = {
            "scanned": 0,
            "added": 0,
            "duplicates": 0,
            "attachments_downloaded": 0,
            "failed": 0,
            "permission_errors": perm_errors,
            "remaining": max(0, len(files) - len(batch)),
            "bytes": 0,
        }
        max_seen_mtime = prev_mtime_ns
        for path, mtime_ns in batch:
            stats["scanned"] += 1
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            try:
                rec = extract_email_record(path, extract_attachments=want_attachments)
                source_key = rec["message_id"] or rel
                channel_name = os.path.basename(os.path.dirname(path)) or "Mailbox"
                body_full = rec["body"]
                saved_att_paths: list[str] = []

                if want_attachments and rec.get("attachment_blobs"):
                    month_dir = (rec["occurred_at"] or dt.datetime.now(local_tz()).isoformat())[:7]
                    safe_chan = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", channel_name)[:60] or "Mailbox"
                    target_dir = Path(attachments_root) / safe_chan / month_dir
                    target_dir.mkdir(parents=True, exist_ok=True)
                    att_notes: list[str] = []
                    for idx, blob in enumerate(rec["attachment_blobs"], 1):
                        raw_b = blob["bytes"]
                        fname = blob["filename"]
                        obj_path, att_sha, att_size = self.objects.ingest_bytes(raw_b)
                        # Export readable copy for Finder browsing
                        out_file = target_dir / f"{att_sha[:8]}_{fname}"
                        if not out_file.exists():
                            try:
                                out_file.write_bytes(raw_b)
                            except OSError:
                                pass
                        saved_att_paths.append(str(out_file))
                        full_obj = os.path.join(self.store.root, obj_path)
                        fext = os.path.splitext(fname.lower())[1]
                        extracted = ""
                        att_tags = ["email", "attachment"]
                        if fext in OFFICE_EXTS:
                            extracted = extract_office_text(full_obj, fname)
                            att_tags.append("office")
                        elif fext == ".pdf":
                            extracted = extract_pdf_text(full_obj, store=self.store)
                            att_tags.append("pdf")
                        elif is_image_filename(fname) and cfg.get("ocr_media", True):
                            try:
                                extracted = extract_image_text(full_obj, store=self.store)
                                if extracted:
                                    att_tags.append("ocr")
                            except AppError:
                                extracted = ""
                        if extracted:
                            att_notes.append(f"[Attachment {fname}]\n{extracted[:4000]}")
                        att_rec = self.store.record_item(
                            watcher,
                            f"{source_key}#att:{idx}:{att_sha[:12]}",
                            f"[{rec['subject'][:60]}] Attachment: {fname}",
                            item_kind="file",
                            channel=channel_name,
                            author=rec["sender"],
                            relative_path=fname,
                            content_text=extracted or f"Email attachment from {rec['sender']} ({rec['subject']})",
                            size=att_size,
                            occurred_at=rec["occurred_at"],
                            sha256=att_sha,
                            object_path=obj_path,
                            tags=classify_tags(watcher, fname, rec["sender"], extracted[:400], extra_tags=att_tags),
                            extra={
                                "parent_email_key": source_key,
                                "parent_subject": rec["subject"],
                                "content_type": blob["content_type"],
                                "local_attachment_path": str(out_file),
                            },
                        )
                        if att_rec["created"]:
                            stats["attachments_downloaded"] += 1
                            stats["bytes"] += att_size
                    if att_notes:
                        body_full = (body_full + "\n\n" + "\n\n".join(att_notes)).strip()[:64000]

                tags = classify_tags(
                    watcher, rec["subject"], rec["sender"], body_full[:500], extra_tags=["email"]
                )
                res = self.store.record_item(
                    watcher,
                    source_key,
                    rec["subject"],
                    item_kind="email",
                    channel=channel_name,
                    author=rec["sender"],
                    relative_path=rel,
                    content_text=body_full,
                    size=rec["size"],
                    occurred_at=rec["occurred_at"],
                    sha256=rec["sha256"],
                    tags=tags,
                    extra={
                        "recipients": rec["recipients"],
                        "message_id": rec["message_id"],
                        "attachments": rec["attachments"],
                        "local_attachment_paths": saved_att_paths,
                    },
                )
                if mtime_ns > max_seen_mtime:
                    max_seen_mtime = mtime_ns
                if res["created"]:
                    stats["added"] += 1
                    stats["bytes"] += rec["size"]
                else:
                    stats["duplicates"] += 1
            except Exception:
                stats["failed"] += 1

        if stats["failed"] == 0 and stats["remaining"] == 0 and max_seen_mtime > prev_mtime_ns:
            atomic_json(str(state_file), {"last_mtime_ns": max_seen_mtime})

        if stats["failed"]:
            status = "partial" if (stats["added"] or stats["duplicates"]) else "failed"
            return status, stats, f"{stats['failed']} email(s) failed to parse"
        return "success", stats, None
