#!/usr/bin/env python3
"""Official Read-Only OAuth 2.0 Mail Adapter for Gmail API & Microsoft Graph (Outlook/365).

100% Python 3.9+ standard library.
- Uses Keychain-backed OAuth 2.0 PKCE tokens via `dingwatch.oauth_pkce.refresh_oauth_access_token`.
- Strictly read-only (`gmail.readonly` / `Mail.Read`); never marks read, modifies, or deletes mail.
- Strict HTTPS endpoint allowlist (`gmail.googleapis.com` and `graph.microsoft.com`).
"""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from ..oauth_pkce import refresh_oauth_access_token
from ..store import AppError
from .base import BaseAdapter, classify_tags

_TAG_STRIP_RE = re.compile(r"<[^>]+>")


def _http_get_json(url: str, access_token: str, timeout: int = 12) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            obj = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise AppError(f"OAuth Mail API HTTP {exc.code}", 502, "oauth_mail_api_error")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise AppError(f"OAuth Mail request failed: {str(exc)[:140]}", 502, "oauth_mail_api_error")
    if not isinstance(obj, dict):
        raise AppError("Unexpected OAuth Mail API response", 502, "oauth_mail_api_error")
    return obj


def _extract_gmail_text(payload: dict[str, Any]) -> str:
    body_data = (payload.get("body") or {}).get("data")
    if body_data and (payload.get("mimeType") or "").lower() in ("text/plain", "text/html"):
        raw = base64.urlsafe_b64decode(body_data + "===")
        text = raw.decode("utf-8", errors="replace")
        return _TAG_STRIP_RE.sub(" ", text).strip() if "html" in (payload.get("mimeType") or "").lower() else text.strip()
    for part in payload.get("parts") or []:
        found = _extract_gmail_text(part)
        if found:
            return found
    return ""


class OAuthMailAdapter(BaseAdapter):
    name = "oauth_mail"
    label = "Gmail / Outlook (OAuth 2.0 · Read-Only)"
    description = "Read-only sync from Gmail API or Microsoft Graph using macOS Keychain OAuth 2.0 PKCE tokens."

    def test_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        cfg = payload.get("config") or {}
        provider = str(cfg.get("provider_id") or "gmail").strip().lower()
        client_id = str(cfg.get("client_id") or "").strip()
        ref = str(cfg.get("credential_ref") or "").strip()
        tok = refresh_oauth_access_token(provider, client_id, ref)
        if provider == "gmail":
            prof = _http_get_json("https://gmail.googleapis.com/gmail/v1/users/me/profile", tok)
            return {"ok": True, "provider": "gmail", "email": prof.get("emailAddress", ""), "messages_total": prof.get("messagesTotal", 0)}
        if provider == "outlook":
            me = _http_get_json("https://graph.microsoft.com/v1.0/me?$select=displayName,mail,userPrincipalName", tok)
            return {"ok": True, "provider": "outlook", "email": me.get("mail") or me.get("userPrincipalName") or ""}
        raise AppError(f"Unsupported OAuth mail provider: {provider}", 400, "invalid_oauth_provider")

    def collect(self, watcher: dict[str, Any], *, confirm_large: bool = False) -> tuple[str, dict[str, Any], str | None]:
        _ = confirm_large
        cfg = watcher.get("config") or {}
        provider = str(cfg.get("provider_id") or "gmail").strip().lower()
        client_id = str(cfg.get("client_id") or "").strip()
        ref = str(cfg.get("credential_ref") or "").strip()
        max_msgs = max(1, min(100, int(cfg.get("max_messages") or 30)))

        tok = refresh_oauth_access_token(provider, client_id, ref)
        scanned = 0
        added = 0
        skipped = 0

        if provider == "gmail":
            lst = _http_get_json(f"https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults={max_msgs}", tok)
            for item in lst.get("messages") or []:
                mid = str(item.get("id") or "")
                if not mid:
                    continue
                msg = _http_get_json(
                    f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{urllib.parse.quote(mid, safe='')}?format=full",
                    tok,
                )
                scanned += 1
                hdrs = {h.get("name", "").lower(): h.get("value", "") for h in (msg.get("payload") or {}).get("headers") or []}
                subject = hdrs.get("subject") or "(No Subject)"
                sender = hdrs.get("from") or ""
                body = _extract_gmail_text(msg.get("payload") or {}) or str(msg.get("snippet") or "")
                summary = (str(msg.get("snippet") or body))[:240].replace("\n", " ").strip()
                tags = classify_tags(watcher, subject, sender, body, extra_tags=["email", "gmail", "oauth"])
                rec = self.store.record_item(
                    watcher,
                    source_key=f"gmail:{mid}",
                    title=subject[:180],
                    item_kind="email",
                    channel=f"Gmail · {watcher.get('source') or 'me'}",
                    author=sender[:120],
                    summary=summary,
                    content_text=body[:50000],
                    size=len(body.encode("utf-8")),
                    tags=tags,
                    extra={"provider": "gmail", "message_id": mid},
                )
                if rec["created"]:
                    added += 1
                else:
                    skipped += 1
        elif provider == "outlook":
            url = (
                f"https://graph.microsoft.com/v1.0/me/messages?$top={max_msgs}"
                "&$select=id,subject,from,receivedDateTime,bodyPreview,body"
            )
            lst = _http_get_json(url, tok)
            for msg in lst.get("value") or []:
                mid = str(msg.get("id") or "")
                if not mid:
                    continue
                scanned += 1
                subject = str(msg.get("subject") or "(No Subject)")
                sender = str(((msg.get("from") or {}).get("emailAddress") or {}).get("address") or "")
                raw_body = str((msg.get("body") or {}).get("content") or msg.get("bodyPreview") or "")
                if str((msg.get("body") or {}).get("contentType") or "").lower() == "html":
                    raw_body = _TAG_STRIP_RE.sub(" ", raw_body).strip()
                summary = str(msg.get("bodyPreview") or raw_body)[:240].replace("\n", " ").strip()
                occurred_at = str(msg.get("receivedDateTime") or "")[:19] or None
                tags = classify_tags(watcher, subject, sender, raw_body, extra_tags=["email", "outlook", "oauth"])
                rec = self.store.record_item(
                    watcher,
                    source_key=f"outlook:{mid}",
                    title=subject[:180],
                    item_kind="email",
                    channel=f"Outlook · {watcher.get('source') or 'me'}",
                    author=sender[:120],
                    summary=summary,
                    content_text=raw_body[:50000],
                    size=len(raw_body.encode("utf-8")),
                    occurred_at=occurred_at,
                    tags=tags,
                    extra={"provider": "outlook", "message_id": mid},
                )
                if rec["created"]:
                    added += 1
                else:
                    skipped += 1
        else:
            raise AppError(f"Unsupported OAuth mail provider: {provider}", 400, "invalid_oauth_provider")

        return "success", {"scanned": scanned, "added": added, "skipped": skipped, "provider": provider}, None
