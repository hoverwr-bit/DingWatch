#!/usr/bin/env python3
"""Official Feishu / Lark Open Platform Read-Only Adapter (Cloud Docs & Wiki Spaces).

100% Python 3.9+ stdlib (`urllib.request`, `json`).
- Strict HTTPS endpoint allowlist: ONLY `https://open.feishu.cn` (Feishu CN) or
  `https://open.larksuite.com` (Lark Global).
- NEVER stores `app_secret` in SQLite; loads it exclusively from `dingwatch.keychain`.
- Strictly read-only API calls (tenant_access_token -> wiki/v2/spaces, wiki nodes, docx raw_content).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .. import keychain
from ..store import AppError
from .base import BaseAdapter, classify_tags

FEISHU_REGIONS: dict[str, str] = {
    "feishu": "https://open.feishu.cn",
    "lark": "https://open.larksuite.com",
}


def resolve_region_base(region: str) -> str:
    key = str(region or "feishu").strip().lower()
    if key not in FEISHU_REGIONS:
        raise AppError("Region must be 'feishu' (CN) or 'lark' (Global)", 400, "invalid_feishu_region")
    return FEISHU_REGIONS[key]


def _api_json(url: str, *, method: str = "GET", headers: dict[str, str] | None = None, payload: dict[str, Any] | None = None, timeout: int = 12) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {"Accept": "application/json"}
    if payload is not None:
        req_headers["Content-Type"] = "application/json; charset=utf-8"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            obj = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise AppError(f"Feishu/Lark API HTTP {exc.code}", 502, "feishu_api_error")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise AppError(f"Feishu/Lark request failed: {str(exc)[:140]}", 502, "feishu_api_error")
    if not isinstance(obj, dict):
        raise AppError("Unexpected Feishu/Lark JSON response", 502, "feishu_api_error")
    if int(obj.get("code") or 0) != 0:
        msg = str(obj.get("msg") or "API returned non-zero code")[:160]
        raise AppError(f"Feishu/Lark API error ({obj.get('code')}): {msg}", 400, "feishu_api_rejected")
    return obj


def fetch_tenant_access_token(region: str, app_id: str, app_secret: str) -> str:
    """Exchange App ID + App Secret for a short-lived official tenant_access_token."""
    base = resolve_region_base(region)
    clean_id = str(app_id or "").strip()
    if not clean_id or not app_secret:
        raise AppError("Feishu/Lark App ID and App Secret are required", 400, "invalid_feishu_credentials")
    res = _api_json(
        f"{base}/open-apis/auth/v3/tenant_access_token/internal",
        method="POST",
        payload={"app_id": clean_id, "app_secret": app_secret},
    )
    tok = str(res.get("tenant_access_token") or "").strip()
    if not tok:
        raise AppError("Feishu/Lark did not return tenant_access_token", 502, "feishu_token_missing")
    return tok


def test_feishu_connection(region: str, app_id: str, app_secret: str) -> dict[str, Any]:
    """Verify official Feishu/Lark credentials and list accessible Wiki Spaces (read-only)."""
    base = resolve_region_base(region)
    tok = fetch_tenant_access_token(region, app_id, app_secret)
    auth = {"Authorization": f"Bearer {tok}"}

    spaces: list[dict[str, str]] = []
    try:
        sp_res = _api_json(f"{base}/open-apis/wiki/v2/spaces?page_size=30", headers=auth)
        for item in (sp_res.get("data") or {}).get("items") or []:
            spaces.append(
                {
                    "space_id": str(item.get("space_id") or ""),
                    "name": str(item.get("name") or "Wiki Space"),
                    "description": str(item.get("description") or "")[:120],
                }
            )
    except AppError:
        # App might only have Drive/Docx scopes without Wiki scopes; token exchange already succeeded
        spaces = []

    return {
        "ok": True,
        "region": region,
        "app_id": app_id,
        "spaces": spaces,
    }


class FeishuAdapter(BaseAdapter):
    name = "feishu"
    label = "Feishu / Lark (Official Read-Only API)"
    description = "Syncs accessible Feishu/Lark Wiki Spaces and Cloud Docs into local SQLite FTS5 via Keychain App Secret."

    def test_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        cfg = payload.get("config") or {}
        region = str(cfg.get("region") or "feishu")
        app_id = str(payload.get("source") or cfg.get("app_id") or "").strip()
        ref = str(cfg.get("credential_ref") or "").strip()
        secret = keychain.load_secret(ref) if ref else ""
        if not secret:
            raise AppError("Missing Keychain App Secret for this Feishu/Lark connector", 400, "missing_credential")
        return test_feishu_connection(region, app_id, secret)

    def collect(self, watcher: dict[str, Any], *, confirm_large: bool = False) -> tuple[str, dict[str, Any], str | None]:
        _ = confirm_large
        cfg = watcher.get("config") or {}
        region = str(cfg.get("region") or "feishu").strip().lower()
        base = resolve_region_base(region)
        app_id = str(watcher.get("source") or cfg.get("app_id") or "").strip()
        ref = str(cfg.get("credential_ref") or "").strip()
        if not ref:
            raise AppError("Feishu watcher is missing Keychain credential_ref", 400, "missing_credential")
        secret = keychain.load_secret(ref)
        if not secret:
            raise AppError("Keychain App Secret not found; reconnect Feishu/Lark", 401, "missing_credential")

        tok = fetch_tenant_access_token(region, app_id, secret)
        auth = {"Authorization": f"Bearer {tok}"}

        selected_spaces = [str(s).strip() for s in (cfg.get("space_ids") or []) if str(s).strip()]
        if not selected_spaces:
            sp_res = _api_json(f"{base}/open-apis/wiki/v2/spaces?page_size=20", headers=auth)
            selected_spaces = [str(i.get("space_id") or "") for i in (sp_res.get("data") or {}).get("items") or [] if i.get("space_id")]

        max_docs = max(1, min(150, int(cfg.get("max_docs") or 50)))
        scanned = 0
        added = 0
        skipped = 0

        for space_id in selected_spaces[:10]:
            if scanned >= max_docs:
                break
            nodes_url = f"{base}/open-apis/wiki/v2/spaces/{urllib.parse.quote(space_id, safe='')}/nodes?page_size=50"
            try:
                nodes_res = _api_json(nodes_url, headers=auth)
            except AppError:
                continue
            for node in (nodes_res.get("data") or {}).get("items") or []:
                if scanned >= max_docs:
                    break
                obj_type = str(node.get("obj_type") or "")
                obj_token = str(node.get("obj_token") or "")
                title = str(node.get("title") or obj_token or "Untitled Doc")[:180]
                if not obj_token:
                    continue
                scanned += 1

                content_text = ""
                if obj_type in ("docx", "doc"):
                    try:
                        raw_res = _api_json(
                            f"{base}/open-apis/docx/v1/documents/{urllib.parse.quote(obj_token, safe='')}/raw_content",
                            headers=auth,
                        )
                        content_text = str((raw_res.get("data") or {}).get("content") or "")[:50000]
                    except AppError:
                        content_text = f"[{obj_type}] {title}"
                else:
                    content_text = f"[{obj_type or 'wiki_node'}] {title}"

                summary = content_text[:240].replace("\n", " ").strip()
                source_key = f"feishu:{region}:{space_id}:{obj_token}"
                tags = classify_tags(watcher, title, content_text, extra_tags=["feishu", region, obj_type or "wiki"])
                rec = self.store.record_item(
                    watcher,
                    source_key=source_key,
                    title=title,
                    item_kind="file",
                    channel=f"Feishu ({region}) · {space_id[:8]}",
                    summary=summary,
                    content_text=content_text,
                    size=len(content_text.encode("utf-8")),
                    tags=tags,
                    extra={"region": region, "space_id": space_id, "obj_type": obj_type, "obj_token": obj_token},
                )
                if rec["created"]:
                    added += 1
                else:
                    skipped += 1

        return "success", {"scanned": scanned, "added": added, "skipped": skipped, "region": region}, None
