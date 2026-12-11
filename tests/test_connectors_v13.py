#!/usr/bin/env python3
"""Unit & HTTP API tests for DingWatch v1.3 Keychain Vault, Read-Only IMAP Mail & Feishu/Lark Connectors."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from dingwatch import edition, keychain
from dingwatch.adapters import feishu, imap_mail
from dingwatch.server import build_server
from dingwatch.store import AppError, AppStore


class _FakeIMAPSSL:
    def __init__(self) -> None:
        self.selected_readonly: list[bool] = []
        self.logged_out = False

    def login(self, user: str, pwd: str):
        if pwd != "good-app-pass":
            raise imap_mail.imaplib.IMAP4.error("auth failed")
        return ("OK", [b"Logged in"])

    def list(self):
        return ("OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\Sent) "/" "Sent"', b'(\\Noselect) "/" "[Gmail]"'])

    def select(self, mailbox: str = "INBOX", readonly: bool = False):
        self.selected_readonly.append(bool(readonly))
        return ("OK", [b"1"])

    def uid(self, cmd: str, *args):
        if cmd == "search":
            return ("OK", [b"101"])
        if cmd == "fetch":
            raw = (
                b"From: Billing <billing@example.com>\r\n"
                b"Subject: =?utf-8?b?MjAyNiBQTyBJbnZvaWNl?=\r\n"
                b"Date: Tue, 09 Dec 2026 10:00:00 +0000\r\n"
                b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
                b"Attached is your quarterly invoice summary.\r\n"
            )
            return ("OK", [(b"101 (RFC822 {180})", raw)])
        return ("NO", [])

    def logout(self):
        self.logged_out = True
        return ("BYE", [])


class TestKeychainAndConnectors(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="dw-conn-")
        self.vault_path = Path(self.tmp.name) / "vault.json"
        self._env_patch = mock.patch.dict(os.environ, {"DINGWATCH_KEYCHAIN_FILE": str(self.vault_path)})
        self._env_patch.start()
        self.store = AppStore(str(Path(self.tmp.name) / "data"))

    def tearDown(self) -> None:
        self._env_patch.stop()
        self.tmp.cleanup()

    def test_keychain_store_load_delete_and_mode_0600(self) -> None:
        ref = keychain.make_ref("imap", "alice@example.com")
        self.assertTrue(ref.startswith("keychain:imap:"))
        keychain.store_secret(ref, "my-app-pass-1234")
        self.assertEqual(keychain.load_secret(ref), "my-app-pass-1234")
        self.assertEqual(os.stat(self.vault_path).st_mode & 0o777, 0o600)
        self.assertTrue(keychain.delete_secret(ref))
        self.assertIsNone(keychain.load_secret(ref))

        with self.assertRaises(AppError):
            keychain.validate_ref("not-a-keychain-ref")

    def test_imap_provider_detection_readonly_sync_and_zero_plaintext_in_db(self) -> None:
        qq = imap_mail.detect_imap_provider("boss@qq.com")
        self.assertTrue(qq["matched"])
        self.assertEqual(qq["host"], "imap.qq.com")
        self.assertEqual(qq["port"], 993)

        gmail = imap_mail.detect_imap_provider("dev@gmail.com")
        self.assertEqual(gmail["host"], "imap.gmail.com")

        fake = _FakeIMAPSSL()
        with mock.patch.object(imap_mail, "_open_imap_ssl", return_value=fake):
            t_res = imap_mail.test_imap_connection("boss@qq.com", "good-app-pass")
            self.assertTrue(t_res["ok"])
            self.assertIn("INBOX", t_res["folders"])
            self.assertNotIn("[Gmail]", t_res["folders"])

            ref = keychain.make_ref("imap", "boss@qq.com")
            keychain.store_secret(ref, "good-app-pass")
            col = self.store.ensure_default_collection()
            watcher = self.store.create_watcher(
                {
                    "name": "QQ Mail",
                    "adapter": "imap_mail",
                    "source": "boss@qq.com",
                    "collection_id": col["id"],
                    "config": {"email": "boss@qq.com", "host": "imap.qq.com", "port": 993, "folders": ["INBOX"], "credential_ref": ref},
                }
            )
            # Assert plaintext password is NEVER stored in SQLite watcher config
            self.assertNotIn("good-app-pass", json.dumps(watcher))

            from dingwatch.adapters import CollectorEngine

            eng = CollectorEngine(self.store)
            run = eng.run_watcher(watcher["id"])
            self.assertEqual(run["status"], "success")
            self.assertEqual(run["stats"]["added"], 1)
            self.assertEqual(fake.selected_readonly, [True])

            found = self.store.list_items(query="Invoice")
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["item_kind"], "email")

    def test_feishu_region_allowlist_and_readonly_wiki_docx_sync(self) -> None:
        self.assertEqual(feishu.resolve_region_base("feishu"), "https://open.feishu.cn")
        self.assertEqual(feishu.resolve_region_base("lark"), "https://open.larksuite.com")
        with self.assertRaises(AppError):
            feishu.resolve_region_base("https://evil.example.com")

        def _fake_api(url: str, *, method: str = "GET", headers=None, payload=None, timeout: int = 12):
            if url.endswith("/tenant_access_token/internal"):
                return {"code": 0, "tenant_access_token": "t-demo-access"}
            if "/wiki/v2/spaces?" in url:
                return {"code": 0, "data": {"items": [{"space_id": "sp_001", "name": "Engineering Wiki"}]}}
            if "/wiki/v2/spaces/sp_001/nodes" in url:
                return {"code": 0, "data": {"items": [{"obj_type": "docx", "obj_token": "doc_99", "title": "Q4 Architecture Spec"}]}}
            if "/docx/v1/documents/doc_99/raw_content" in url:
                return {"code": 0, "data": {"content": "DingWatch official read-only Feishu sync specification."}}
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch.object(feishu, "_api_json", side_effect=_fake_api):
            t_res = feishu.test_feishu_connection("feishu", "cli_demo123", "sec_demo_never_in_db")
            self.assertTrue(t_res["ok"])
            self.assertEqual(len(t_res["spaces"]), 1)

            ref = keychain.make_ref("feishu", "feishu_cli_demo123")
            keychain.store_secret(ref, "sec_demo_never_in_db")
            col = self.store.ensure_default_collection()
            watcher = self.store.create_watcher(
                {
                    "name": "Feishu Wiki",
                    "adapter": "feishu",
                    "source": "cli_demo123",
                    "collection_id": col["id"],
                    "config": {"region": "feishu", "app_id": "cli_demo123", "credential_ref": ref},
                }
            )
            self.assertNotIn("sec_demo_never_in_db", json.dumps(watcher))

            from dingwatch.adapters import CollectorEngine

            eng = CollectorEngine(self.store)
            run = eng.run_watcher(watcher["id"])
            self.assertEqual(run["status"], "success")
            self.assertEqual(run["stats"]["added"], 1)
            found = self.store.list_items(query="Architecture")
            self.assertEqual(len(found), 1)


class TestConnectorsHTTPAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._enforce_patch = mock.patch.object(edition, "ENFORCE_PRO_LICENSE", False)
        self._enforce_patch.start()
        self.tmp = tempfile.TemporaryDirectory(prefix="dw-conn-api-")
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

    def test_imap_and_feishu_connect_api_and_pro_402_gating(self) -> None:
        prov = self._get("/api/connectors/imap/providers?email=ops@163.com")
        self.assertTrue(prov["ok"])
        self.assertEqual(prov["detected"]["host"], "imap.163.com")

        # Connect IMAP via API without live network using verify=False
        res = self._post(
            "/api/connectors/imap/connect",
            {"email": "ops@163.com", "app_password": "secret-app-code", "verify": False, "run_now": False},
        )
        self.assertTrue(res["ok"])
        self.assertNotIn("secret-app-code", json.dumps(res))
        self.assertEqual(keychain.load_secret(res["credential_ref"]), "secret-app-code")

        # Under enforced Starter mode, IMAP & Feishu connect return 402
        with mock.patch.object(edition, "ENFORCE_PRO_LICENSE", True), mock.patch.object(
            edition, "detect", return_value=("community", {"reason": "none"})
        ):
            with self.assertRaises(urllib.error.HTTPError) as ctx1:
                self._post("/api/connectors/imap/connect", {"email": "a@gmail.com", "app_password": "x", "verify": False})
            self.assertEqual(ctx1.exception.code, 402)
            with self.assertRaises(urllib.error.HTTPError) as ctx2:
                self._post("/api/connectors/feishu/connect", {"region": "feishu", "app_id": "cli_1", "app_secret": "s", "verify": False})
            self.assertEqual(ctx2.exception.code, 402)


if __name__ == "__main__":
    unittest.main()
