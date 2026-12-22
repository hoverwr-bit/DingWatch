#!/usr/bin/env python3
"""Universal RFC 7636 OAuth 2.0 PKCE + 127.0.0.1 loopback callback engine for DingWatch.

100% Python 3.9+ standard library (`hashlib`, `base64`, `secrets`, `urllib`, `json`).
- Strict HTTPS provider allowlist (Google Gmail, Microsoft Outlook/365, Feishu, Lark).
- Strict Read-Only scopes only (never requests send/delete/modify permissions).
- Stores obtained `refresh_token` / `access_token` exclusively in `dingwatch.keychain`
  (NEVER writes tokens into SQLite or `watchers.config_json`).
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import keychain
from .store import AppError

OAUTH_PROVIDERS: dict[str, dict[str, Any]] = {
    "gmail": {
        "id": "gmail",
        "name": "Gmail (Google OAuth 2.0 · Read-Only)",
        "name_zh": "Gmail（Google OAuth 2.0 · 只读）",
        "auth_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/gmail.readonly email",
        "extra_auth_params": {"access_type": "offline", "prompt": "consent"},
        "adapter": "oauth_mail",
    },
    "outlook": {
        "id": "outlook",
        "name": "Outlook / Microsoft 365 (OAuth 2.0 · Read-Only)",
        "name_zh": "Outlook / Microsoft 365（OAuth 2.0 · 只读）",
        "auth_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token_url": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "scope": "offline_access https://graph.microsoft.com/Mail.Read https://graph.microsoft.com/User.Read",
        "extra_auth_params": {"prompt": "select_account"},
        "adapter": "oauth_mail",
    },
    "feishu_oauth": {
        "id": "feishu_oauth",
        "name": "Feishu Personal OAuth (Read-Only)",
        "name_zh": "飞书个人 OAuth 授权（只读）",
        "auth_url": "https://open.feishu.cn/open-apis/authen/v1/authorize",
        "token_url": "https://open.feishu.cn/open-apis/authen/v2/oauth/token",
        "scope": "docx:document:readonly wiki:wiki:readonly offline_access",
        "extra_auth_params": {},
        "adapter": "feishu",
    },
    "lark_oauth": {
        "id": "lark_oauth",
        "name": "Lark Global OAuth (Read-Only)",
        "name_zh": "Lark 国际版 OAuth 授权（只读）",
        "auth_url": "https://open.larksuite.com/open-apis/authen/v1/authorize",
        "token_url": "https://open.larksuite.com/open-apis/authen/v2/oauth/token",
        "scope": "docx:document:readonly wiki:wiki:readonly offline_access",
        "extra_auth_params": {},
        "adapter": "feishu",
    },
}

_PENDING_TTL_SEC = 600


def generate_pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 (code_verifier, S256 code_challenge)."""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def _post_token_form(token_url: str, form: dict[str, str], timeout: int = 12) -> dict[str, Any]:
    encoded = urllib.parse.urlencode(form).encode("utf-8")
    req = urllib.request.Request(
        token_url,
        data=encoded,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            obj = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise AppError(f"OAuth token exchange failed (HTTP {exc.code})", 502, "oauth_exchange_failed")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise AppError(f"OAuth token request failed: {str(exc)[:140]}", 502, "oauth_exchange_failed")
    if not isinstance(obj, dict) or obj.get("error"):
        err_msg = str(obj.get("error_description") or obj.get("error") or "invalid token response")[:160]
        raise AppError(f"OAuth rejected: {err_msg}", 400, "oauth_rejected")
    return obj


def refresh_oauth_access_token(provider_id: str, client_id: str, credential_ref: str) -> str:
    """Use the Keychain-stored refresh_token (or still-valid access_token) to obtain a fresh access_token."""
    spec = OAUTH_PROVIDERS.get(provider_id)
    if not spec:
        raise AppError(f"Unsupported OAuth provider: {provider_id}", 400, "invalid_oauth_provider")
    raw = keychain.load_secret(credential_ref)
    if not raw:
        raise AppError("OAuth Keychain credential not found; reconnect this account", 401, "missing_credential")
    try:
        bundle = json.loads(raw)
    except ValueError:
        raise AppError("Corrupted OAuth credential bundle; please reconnect", 400, "corrupted_credential")

    now = int(time.time())
    try:
        expires_at = int(bundle.get("expires_at") or 0)
    except (TypeError, ValueError, OverflowError):
        raise AppError("Corrupted OAuth credential bundle; please reconnect", 400, "corrupted_credential")
    if bundle.get("access_token") and expires_at > now + 60:
        return str(bundle["access_token"])

    refresh_tok = str(bundle.get("refresh_token") or "").strip()
    if not refresh_tok:
        raise AppError("OAuth token expired and no refresh_token available; reconnect account", 401, "oauth_expired")

    form = {
        "grant_type": "refresh_token",
        "client_id": client_id,
        "refresh_token": refresh_tok,
    }
    tok_res = _post_token_form(spec["token_url"], form)
    new_access = str(tok_res.get("access_token") or "").strip()
    if not new_access:
        raise AppError("OAuth refresh response missing access_token", 502, "oauth_exchange_failed")

    bundle["access_token"] = new_access
    bundle["expires_at"] = now + int(tok_res.get("expires_in") or 3600)
    if tok_res.get("refresh_token"):
        bundle["refresh_token"] = str(tok_res["refresh_token"])
    keychain.store_secret(credential_ref, json.dumps(bundle, ensure_ascii=False))
    return new_access


class OAuthFlowManager:
    """In-memory ephemeral PKCE state store bound strictly to one local server lifetime."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: dict[str, dict[str, Any]] = {}

    def _prune_locked(self) -> None:
        cutoff = time.time() - _PENDING_TTL_SEC
        stale = [k for k, v in self._pending.items() if v["created_at"] < cutoff]
        for k in stale:
            self._pending.pop(k, None)

    def start_flow(
        self,
        provider_id: str,
        client_id: str,
        redirect_uri: str,
        *,
        account_label: str = "",
        collection_id: str = "",
    ) -> dict[str, Any]:
        spec = OAUTH_PROVIDERS.get(provider_id)
        if not spec:
            raise AppError(f"Unsupported OAuth provider: {provider_id}", 400, "invalid_oauth_provider")
        cid = str(client_id or "").strip()
        if not cid:
            raise AppError("OAuth Client ID is required", 400, "missing_client_id")
        if not redirect_uri.startswith("http://127.0.0.1:"):
            raise AppError("OAuth callback must target local 127.0.0.1 loopback only", 400, "invalid_redirect_uri")

        state = secrets.token_urlsafe(24)
        verifier, challenge = generate_pkce_pair()
        params: dict[str, str] = {
            "client_id": cid,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": spec["scope"],
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        params.update(spec.get("extra_auth_params") or {})
        auth_url = f"{spec['auth_url']}?{urllib.parse.urlencode(params)}"

        with self._lock:
            self._prune_locked()
            self._pending[state] = {
                "provider_id": provider_id,
                "client_id": cid,
                "redirect_uri": redirect_uri,
                "code_verifier": verifier,
                "account_label": account_label.strip() or provider_id,
                "collection_id": collection_id,
                "created_at": time.time(),
            }
        return {
            "ok": True,
            "provider_id": provider_id,
            "state": state,
            "auth_url": auth_url,
            "redirect_uri": redirect_uri,
            "scope": spec["scope"],
        }

    def complete_flow(self, state: str, code: str) -> dict[str, Any]:
        if not state or not code:
            raise AppError("Missing OAuth state or authorization code", 400, "invalid_oauth_callback")
        with self._lock:
            self._prune_locked()
            ctx = self._pending.pop(state, None)
        if not ctx:
            raise AppError("OAuth state expired or invalid (CSRF check failed)", 400, "invalid_oauth_state")

        spec = OAUTH_PROVIDERS[ctx["provider_id"]]
        form = {
            "grant_type": "authorization_code",
            "client_id": ctx["client_id"],
            "code": code,
            "redirect_uri": ctx["redirect_uri"],
            "code_verifier": ctx["code_verifier"],
        }
        tok_res = _post_token_form(spec["token_url"], form)
        access_tok = str(tok_res.get("access_token") or "").strip()
        if not access_tok:
            raise AppError("OAuth provider did not return an access_token", 502, "oauth_exchange_failed")

        now = int(time.time())
        bundle = {
            "provider_id": ctx["provider_id"],
            "access_token": access_tok,
            "refresh_token": str(tok_res.get("refresh_token") or ""),
            "expires_at": now + int(tok_res.get("expires_in") or 3600),
            "scope": str(tok_res.get("scope") or spec["scope"]),
        }
        ref = keychain.make_ref("oauth", f"{ctx['provider_id']}_{secrets.token_hex(6)}")
        keychain.store_secret(ref, json.dumps(bundle, ensure_ascii=False))
        return {
            "ok": True,
            "provider_id": ctx["provider_id"],
            "adapter": spec["adapter"],
            "client_id": ctx["client_id"],
            "account_label": ctx["account_label"],
            "collection_id": ctx["collection_id"],
            "credential_ref": ref,
            "has_refresh_token": bool(bundle["refresh_token"]),
        }
