#!/usr/bin/env python3
"""Read-only IMAP-over-SSL (993) email adapter with domain auto-presets and Keychain credentials.

100% Python 3.9+ standard library (`imaplib`, `ssl`, `email`).
Never stores passwords in SQLite — retrieves App Password exclusively via `dingwatch.keychain`.
Always opens mailboxes with `readonly=True` so unread flags and remote state are never altered.
"""

from __future__ import annotations

import email
import email.header
import email.utils
import imaplib
import re
import ssl
from typing import Any

from .. import keychain
from ..store import AppError, AppStore
from .base import BaseAdapter, ObjectIngestor, classify_tags

IMAP_PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "gmail",
        "name": "Gmail / Google Workspace",
        "domains": ["gmail.com", "googlemail.com"],
        "host": "imap.gmail.com",
        "port": 993,
        "guide_en": "Enable 2-Step Verification in Google Account → Security → App Passwords, then generate a 16-char Mail password.",
        "guide_zh": "在 Google 账号「安全性 → 两步验证 → 应用专用密码」生成一个 16 位邮件专用密码。",
    },
    {
        "id": "qq",
        "name": "QQ Mail (QQ 邮箱)",
        "domains": ["qq.com", "foxmail.com"],
        "host": "imap.qq.com",
        "port": 993,
        "guide_en": "QQ Mail Web → Settings → Account → Enable IMAP/SMTP service and copy the 16-char Authorization Code.",
        "guide_zh": "QQ 邮箱网页版 → 设置 → 账号 → 开启 IMAP/SMTP 服务，复制 16 位授权码（非 QQ 密码）。",
    },
    {
        "id": "netease_163",
        "name": "163 / 126 Mail (网易邮箱)",
        "domains": ["163.com", "126.com", "yeah.net"],
        "host": "imap.163.com",
        "port": 993,
        "guide_en": "163 Mail Web → Settings → POP3/SMTP/IMAP → Enable IMAP and generate an Authorization Password.",
        "guide_zh": "网易邮箱网页版 → 设置 → POP3/SMTP/IMAP → 开启 IMAP 并新增授权密码。",
    },
    {
        "id": "icloud",
        "name": "iCloud Mail",
        "domains": ["icloud.com", "me.com", "mac.com"],
        "host": "imap.mail.me.com",
        "port": 993,
        "guide_en": "appleid.apple.com → Sign-In and Security → App-Specific Passwords → Generate.",
        "guide_zh": "登录 appleid.apple.com → 登录与安全 → App 专用密码 → 生成专用密码。",
    },
    {
        "id": "outlook",
        "name": "Outlook / Hotmail / Live",
        "domains": ["outlook.com", "hotmail.com", "live.com"],
        "host": "outlook.office365.com",
        "port": 993,
        "guide_en": "Microsoft Account → Security → Advanced Security Options → Create an App Password.",
        "guide_zh": "Microsoft 账号 → 安全性 → 高级安全选项 → 创建应用密码。",
    },
    {
        "id": "tencent_exmail",
        "name": "Tencent Exmail (腾讯企业邮)",
        "domains": ["exmail.qq.com"],
        "host": "imap.exmail.qq.com",
        "port": 993,
        "guide_en": "Exmail Web → Settings → Client Settings → Generate Client-Specific Password.",
        "guide_zh": "腾讯企业邮网页版 → 设置 → 客户端设置 → 获取客户端专用密码。",
    },
    {
        "id": "aliyun_mail",
        "name": "Aliyun Enterprise Mail (阿里企业邮)",
        "domains": ["qiye.aliyun.com", "aliyun.com"],
        "host": "imap.qiye.aliyun.com",
        "port": 993,
        "guide_en": "Aliyun Mail Web → Settings → Account Security → Enable Third-Party Client Password.",
        "guide_zh": "阿里企业邮网页版 → 设置 → 账号安全 → 开启第三方客户端安全密码。",
    },
    {
        "id": "fastmail",
        "name": "Fastmail",
        "domains": ["fastmail.com", "fastmail.fm"],
        "host": "imap.fastmail.com",
        "port": 993,
        "guide_en": "Fastmail Settings → Privacy & Security → App Passwords → New App Password (IMAP).",
        "guide_zh": "Fastmail 设置 → 隐私与安全 → App Passwords → 新建仅限 IMAP 的专用密码。",
    },
]

_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_IMAP_LIST_RE = re.compile(r'\((?P<flags>[^)]*)\)\s+"(?P<delim>[^"]*)"\s+(?P<name>.+)$')


def detect_imap_provider(email_addr: str) -> dict[str, Any]:
    """Guess standard IMAP-over-SSL host/port from an email address domain."""
    addr = str(email_addr or "").strip().lower()
    domain = addr.split("@", 1)[1] if "@" in addr else ""
    for p in IMAP_PROVIDERS:
        if domain in p["domains"]:
            host = f"imap.{domain}" if domain in ("126.com", "yeah.net") else p["host"]
            return {"matched": True, "provider": p["id"], "name": p["name"], "host": host, "port": p["port"], "guide_en": p["guide_en"], "guide_zh": p["guide_zh"]}
    guess_host = f"imap.{domain}" if domain else ""
    return {
        "matched": False,
        "provider": "custom",
        "name": "Custom IMAP (SSL 993)",
        "host": guess_host,
        "port": 993,
        "guide_en": "Enter your mail server IMAP SSL host (port 993) and an App Password.",
        "guide_zh": "请输入您的企业邮箱 IMAP SSL 服务器地址（端口 993）与客户端专用授权码。",
    }


def _decode_mime_header(raw: str | None) -> str:
    if not raw:
        return ""
    parts = []
    for chunk, enc in email.header.decode_header(raw):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(enc or "utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def _extract_email_body(msg: email.message.Message) -> tuple[str, list[str]]:
    text_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[str] = []
    for part in msg.walk():
        disp = (part.get("Content-Disposition") or "").lower()
        fname = _decode_mime_header(part.get_filename())
        if fname or "attachment" in disp:
            if fname:
                attachments.append(fname)
            continue
        ctype = (part.get_content_type() or "").lower()
        if ctype not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        charset = part.get_content_charset() or "utf-8"
        decoded = payload.decode(charset, errors="replace")
        if ctype == "text/plain":
            text_parts.append(decoded)
        else:
            html_parts.append(_TAG_STRIP_RE.sub(" ", decoded))
    body = "\n".join(text_parts).strip() if text_parts else "\n".join(html_parts).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body[:50000], attachments


def _open_imap_ssl(host: str, port: int, email_addr: str, app_password: str, timeout: int = 15) -> imaplib.IMAP4_SSL:
    clean_host = str(host or "").strip()
    if not clean_host or any(c.isspace() for c in clean_host):
        raise AppError("Valid IMAP host is required", 400, "invalid_imap_host")
    ctx = ssl.create_default_context()
    try:
        conn = imaplib.IMAP4_SSL(clean_host, int(port or 993), ssl_context=ctx, timeout=timeout)
        conn.login(email_addr, app_password)
        return conn
    except (imaplib.IMAP4.error, OSError, ssl.SSLError) as exc:
        raise AppError(f"IMAP SSL login failed: {str(exc)[:160]}", 400, "imap_login_failed")


def _parse_mailbox_list(raw_lines: list[Any]) -> list[str]:
    out: list[str] = []
    for entry in raw_lines or []:
        line = entry.decode("utf-8", errors="replace") if isinstance(entry, bytes) else str(entry)
        m = _IMAP_LIST_RE.search(line)
        if not m:
            continue
        flags = m.group("flags").lower()
        if "\\noselect" in flags:
            continue
        name = m.group("name").strip().strip('"')
        if name and name not in out:
            out.append(name)
    return out[:40]


def test_imap_connection(email_addr: str, app_password: str, *, host: str = "", port: int = 993) -> dict[str, Any]:
    """Verify IMAP-over-SSL login (read-only) and return selectable mailbox names."""
    addr = str(email_addr or "").strip()
    if "@" not in addr:
        raise AppError("Valid email address is required", 400, "invalid_email")
    preset = detect_imap_provider(addr)
    use_host = (host or preset["host"]).strip()
    use_port = int(port or preset["port"] or 993)
    conn = _open_imap_ssl(use_host, use_port, addr, app_password)
    try:
        typ, data = conn.list()
        folders = _parse_mailbox_list(data) if typ == "OK" else ["INBOX"]
        if "INBOX" not in folders:
            folders.insert(0, "INBOX")
        return {
            "ok": True,
            "email": addr,
            "host": use_host,
            "port": use_port,
            "provider": preset["provider"],
            "folders": folders,
        }
    finally:
        try:
            conn.logout()
        except (imaplib.IMAP4.error, OSError):
            _ = None


class ImapMailAdapter(BaseAdapter):
    name = "imap_mail"
    label = "IMAP Email (SSL · Read-Only)"
    description = "Read-only IMAP-over-SSL sync for Gmail, Outlook, QQ, 163, iCloud & enterprise mail using Keychain App Passwords."

    def test_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        cfg = payload.get("config") or {}
        addr = str(payload.get("source") or cfg.get("email") or "").strip()
        ref = str(cfg.get("credential_ref") or "").strip()
        secret = keychain.load_secret(ref) if ref else ""
        if not secret:
            raise AppError("Missing Keychain App Password for this IMAP account", 400, "missing_credential")
        return test_imap_connection(addr, secret, host=str(cfg.get("host") or ""), port=int(cfg.get("port") or 993))

    def collect(self, watcher: dict[str, Any], *, confirm_large: bool = False) -> tuple[str, dict[str, Any], str | None]:
        _ = confirm_large
        cfg = watcher.get("config") or {}
        addr = str(watcher.get("source") or cfg.get("email") or "").strip()
        ref = str(cfg.get("credential_ref") or "").strip()
        if not ref:
            raise AppError("IMAP watcher is missing Keychain credential_ref", 400, "missing_credential")
        secret = keychain.load_secret(ref)
        if not secret:
            raise AppError("Keychain credential not found; reconnect this email account", 401, "missing_credential")

        preset = detect_imap_provider(addr)
        host = str(cfg.get("host") or preset["host"]).strip()
        port = int(cfg.get("port") or preset["port"] or 993)
        folders = cfg.get("folders") or ["INBOX"]
        max_per_folder = max(1, min(200, int(cfg.get("max_messages") or 50)))

        conn = _open_imap_ssl(host, port, addr, secret)
        added = 0
        skipped = 0
        scanned = 0
        try:
            for folder in folders[:10]:
                typ, _ = conn.select(f'"{folder}"', readonly=True)
                if typ != "OK":
                    continue
                typ_s, uid_data = conn.uid("search", None, "ALL")
                if typ_s != "OK" or not uid_data or not uid_data[0]:
                    continue
                uids = uid_data[0].split()[-max_per_folder:]
                for uid_b in reversed(uids):
                    uid_s = uid_b.decode("ascii", errors="ignore")
                    typ_f, msg_data = conn.uid("fetch", uid_s, "(RFC822)")
                    if typ_f != "OK" or not msg_data:
                        continue
                    raw_bytes = None
                    for item in msg_data:
                        if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], (bytes, bytearray)):
                            raw_bytes = bytes(item[1])
                            break
                    if not raw_bytes:
                        continue
                    scanned += 1
                    msg = email.message_from_bytes(raw_bytes)
                    subject = _decode_mime_header(msg.get("Subject")) or "(No Subject)"
                    sender = _decode_mime_header(msg.get("From"))
                    date_raw = msg.get("Date") or ""
                    occurred_at = None
                    try:
                        parsed_dt = email.utils.parsedate_to_datetime(date_raw)
                        if parsed_dt:
                            occurred_at = parsed_dt.isoformat(timespec="seconds")
                    except (TypeError, ValueError):
                        occurred_at = None
                    body, attachments = _extract_email_body(msg)
                    if attachments:
                        body = f"{body}\n\n[Attachments: {', '.join(attachments)}]".strip()
                    summary = body[:240].replace("\n", " ").strip()
                    source_key = f"imap:{addr}:{folder}:{uid_s}"
                    tags = classify_tags(watcher, subject, sender, body, extra_tags=["email", "imap", folder])
                    rec = self.store.record_item(
                        watcher,
                        source_key=source_key,
                        title=subject[:180],
                        item_kind="email",
                        channel=f"{addr} · {folder}",
                        author=sender[:120],
                        summary=summary,
                        content_text=body,
                        size=len(raw_bytes),
                        occurred_at=occurred_at,
                        tags=tags,
                        extra={"mailbox": folder, "uid": uid_s, "attachments": attachments},
                    )
                    if rec["created"]:
                        added += 1
                    else:
                        skipped += 1
        finally:
            try:
                conn.logout()
            except Exception:  # noqa: BLE001
                pass

        return "success", {"scanned": scanned, "added": added, "skipped": skipped, "host": host}, None
