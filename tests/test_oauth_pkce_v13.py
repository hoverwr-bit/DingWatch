#!/usr/bin/env python3
"""Unit & HTTP API tests for DingWatch v1.3.0 OAuth 2.0 PKCE + Read-Only Gmail/Outlook Adapter."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from dingwatch import edition, keychain, oauth_pkce
from dingwatch.adapters import CollectorEngine, oauth_mail
from dingwatch.server import build_server
from dingwatch.store import AppError, AppStore


class TestOAuthPKCEUnit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="dw-oauth-")
        self.vault_path = Path(self.tmp.name) / "vault.json"
        self._env_patch = mock.patch.dict(os.environ, {"DINGWATCH_KEYCHAIN_FILE": str(self.vault_path)})
        self._env_patch.start()
        self.store = AppStore(str(Path(self.tmp.name) / "data"))

    def tearDown(self) -> None:
        self._env_patch.stop()
        self.tmp.cleanup()

    def test_pkce_s256_rfc7636_and_flow_csrf_state_guard(self) -> None:
        verifier, challenge = oauth_pkce.generate_pkce_pair()
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        self.assertEqual(challenge, expected)

        mgr = oauth_pkce.OAuthFlowManager()
        # Reject non-loopback redirect URI
        with self.assertRaises(AppError):
            mgr.start_flow("gmail", "client-123", "https://evil.example.com/cb")

        started = mgr.start_flow("gmail", "client-123", "http://127.0.0.1:18865/api/oauth/callback", account_label="dev@gmail.com")
        self.assertIn("code_challenge_method=S256", started["auth_url"])
        self.assertIn("gmail.readonly", started["auth_url"])

        # Wrong state fails CSRF check
        with self.assertRaises(AppError) as ctx:
            mgr.complete_flow("wrong-state", "auth-code-1")
        self.assertEqual(ctx.exception.code, "invalid_oauth_state")

        # Valid callback exchanges code + code_verifier and stores token in Keychain
        with mock.patch.object(
            oauth_pkce,
            "_post_token_form",
            return_value={"access_token": "ya29.demo-access", "refresh_token": "1//demo-refresh", "expires_in": 3600},
        ):
            done = mgr.complete_flow(started["state"], "auth-code-1")
        self.assertTrue(done["ok"])
        self.assertTrue(done["has_refresh_token"])
        stored = json.loads(keychain.load_secret(done["credential_ref"]) or "{}")
        self.assertEqual(stored["refresh_token"], "1//demo-refresh")

    def test_oauth_mail_gmail_and_outlook_readonly_sync_and_token_refresh(self) -> None:
        # Expired access_token triggers automatic refresh via refresh_token
        ref = keychain.make_ref("oauth", "gmail_test1")
        keychain.store_secret(
            ref,
            json.dumps({"provider_id": "gmail", "access_token": "old-expired", "refresh_token": "ref-tok-1", "expires_at": 1}),
        )
        col = self.store.ensure_default_collection()
        watcher = self.store.create_watcher(
            {
                "name": "Gmail OAuth",
                "adapter": "oauth_mail",
                "source": "dev@gmail.com",
                "collection_id": col["id"],
                "config": {"provider_id": "gmail", "client_id": "cid-1", "credential_ref": ref},
            }
        )
        # Zero plaintext tokens in SQLite watcher record
        self.assertNotIn("ref-tok-1", json.dumps(watcher))

        b64_body = base64.urlsafe_b64encode(b"Quarterly invoice confirmation for DingWatch Pro.").decode("ascii")

        def _fake_get(url: str, tok: str, timeout: int = 12):
            self.assertEqual(tok, "fresh-access-token")
            if "messages?maxResults=" in url:
                return {"messages": [{"id": "m_100"}]}
            if "/messages/m_100?" in url:
                return {
                    "id": "m_100",
                    "snippet": "Quarterly invoice confirmation",
                    "payload": {
                        "mimeType": "text/plain",
                        "headers": [{"name": "Subject", "value": "Q4 Invoice"}, {"name": "From", "value": "billing@example.com"}],
                        "body": {"data": b64_body},
                    },
                }
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch.object(
            oauth_pkce, "_post_token_form", return_value={"access_token": "fresh-access-token", "expires_in": 3600}
        ), mock.patch.object(oauth_mail, "_http_get_json", side_effect=_fake_get):
            eng = CollectorEngine(self.store)
            run = eng.run_watcher(watcher["id"])
            self.assertEqual(run["status"], "success")
            self.assertEqual(run["stats"]["added"], 1)

        found = self.store.list_items(query="Invoice")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["item_kind"], "email")


class TestOAuthPKCEHTTPAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._enforce_patch = mock.patch.object(edition, "ENFORCE_PRO_LICENSE", False)
        self._enforce_patch.start()
        self.tmp = tempfile.TemporaryDirectory(prefix="dw-oauth-api-")
        self.vault_path = Path(self.tmp.name) / "vault.json"
        self._env_patch = mock.patch.dict(os.environ, {"DINGWATCH_KEYCHAIN_FILE": str(self.vault_path)})
        self._env_patch.start()
        self.data_dir = os.path.join(self.tmp.name, "data")
        web_global = Path(__file__).resolve().parent.parent / "web-global"
        self.web_root = str(web_global if web_global.is_dir() else Path(__file__).resolve().parent.parent / "web")
        self.server = build_server(self.data_dir, self.web_root, 0)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.token = self._get("/api/session")["csrf_token"]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.server.single_instance.close()
        self._env_patch.stop()
        self.tmp.cleanup()
        self._enforce_patch.stop()

    def _get(self, path: str) -> dict:
        with urllib.request.urlopen(self.base + path, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _post(self, path: str, payload: dict) -> dict:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.base + path,
            data=data,
            headers={"Content-Type": "application/json", "X-DingWatch-Token": self.token},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_oauth_start_and_loopback_callback_roundtrip_and_402(self) -> None:
        provs = self._get("/api/oauth/providers")
        self.assertTrue(provs["ok"])
        self.assertIn(f"http://127.0.0.1:{self.port}/api/oauth/callback", provs["redirect_uri"])

        started = self._post(
            "/api/oauth/start",
            {"provider_id": "outlook", "client_id": "ms-cid-1", "account_label": "ops@outlook.com"},
        )
        self.assertTrue(started["ok"])
        state = started["state"]

        with mock.patch.object(
            oauth_pkce,
            "_post_token_form",
            return_value={"access_token": "ms-access-1", "refresh_token": "ms-refresh-1", "expires_in": 3600},
        ):
            cb = self._get(f"/api/oauth/callback?state={urllib.parse.quote(state)}&code=ms-code-99&format=json")
        self.assertTrue(cb["ok"])
        self.assertEqual(cb["watcher"]["adapter"], "oauth_mail")
        self.assertNotIn("ms-refresh-1", json.dumps(cb))

        # Starter mode enforced -> 402
        with mock.patch.object(edition, "ENFORCE_PRO_LICENSE", True), mock.patch.object(
            edition, "detect", return_value=("community", {"reason": "none"})
        ):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._post("/api/oauth/start", {"provider_id": "gmail", "client_id": "cid"})
            self.assertEqual(ctx.exception.code, 402)


if __name__ == "__main__":
    unittest.main()
