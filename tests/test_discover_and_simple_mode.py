#!/usr/bin/env python3
"""Unit & HTTP API tests for v1.1.0 discovery, RSS sniffer, 1-click AI MCP, health check, and Storage Doctor."""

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

from dingwatch import discover, edition
from dingwatch.server import build_server
from dingwatch.store import AppError, AppStore


class TestDiscoverUnit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="dw-disc-")
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir()
        self.data_dir = Path(self.tmp.name) / "data"
        self.store = AppStore(str(self.data_dir))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_scan_local_sources_and_ssh_aliases_no_secrets(self) -> None:
        (self.home / "Documents").mkdir()
        (self.home / "Documents" / "roadmap.md").write_text("# Q3 Roadmap\n", encoding="utf-8")
        (self.home / "Desktop").mkdir()
        (self.home / "Desktop" / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)

        cloud_dir = self.home / "Library" / "CloudStorage" / "GoogleDrive-demo"
        cloud_dir.mkdir(parents=True)
        (cloud_dir / "spec.txt").write_text("cloud note", encoding="utf-8")

        mail_v10 = self.home / "Library" / "Mail" / "V10" / "INBOX.mbox"
        mail_v10.mkdir(parents=True)
        (mail_v10 / "101.emlx").write_text("10\nFrom: a@example.com\nSubject: Hi\n\nBody", encoding="utf-8")

        ssh_dir = self.home / ".ssh"
        ssh_dir.mkdir()
        (ssh_dir / "id_ed25519").write_text("dummy-fixture-not-a-real-key\n", encoding="utf-8")
        (ssh_dir / "config").write_text(
            "Host app-staging\n"
            "  HostName staging.example.com\n"
            "  User deploy\n"
            "  IdentityFile ~/.ssh/id_ed25519\n"
            "Host *\n"
            "  AddKeysToAgent yes\n",
            encoding="utf-8",
        )

        with mock.patch.object(discover.Path, "home", return_value=self.home):
            res = discover.scan_local_sources(self.store)

        self.assertTrue(res["ok"])
        folder_ids = {f["id"] for f in res["folders"]}
        self.assertIn("folder:documents", folder_ids)
        self.assertIn("folder:desktop", folder_ids)
        self.assertTrue(all(not f["pro_only"] for f in res["folders"]))

        self.assertEqual(len(res["cloud_drives"]), 1)
        self.assertTrue(res["cloud_drives"][0]["pro_only"])
        self.assertEqual(res["cloud_drives"][0]["label"], "GoogleDrive-demo")

        self.assertTrue(res["mail"]["available"])
        self.assertEqual(res["mail"]["sample_files"], 1)
        self.assertFalse(res["mail"]["pro_only"])

        self.assertEqual(len(res["ssh_hosts"]), 1)
        ssh_entry = res["ssh_hosts"][0]
        self.assertEqual(ssh_entry["alias"], "app-staging")
        self.assertEqual(ssh_entry["user"], "deploy")
        self.assertTrue(ssh_entry["pro_only"])
        self.assertNotIn("id_ed25519", json.dumps(ssh_entry))

    def test_sniff_rss_direct_html_and_ssrf_guard(self) -> None:
        rss_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b"<rss version=\"2.0\"><channel><title>Engineering Blog</title>"
            b"<item><title>Release v1.1</title><link>https://example.com/v1-1</link></item>"
            b"</channel></rss>"
        )
        with mock.patch.object(
            discover,
            "fetch_http_snapshot",
            return_value={"data": rss_xml, "source_key": "https://example.com/feed.xml", "content_type": "application/rss+xml"},
        ):
            res = discover.sniff_rss_feeds("https://example.com/feed.xml")
        self.assertTrue(res["is_direct_feed"])
        self.assertEqual(len(res["feeds"]), 1)
        self.assertEqual(res["feeds"][0]["entries_preview"], 1)

        html_page = (
            b"<!doctype html><html><head>"
            b'<link rel="alternate" type="application/atom+xml" title="Updates" href="/atom.xml">'
            b"</head><body>Hello</body></html>"
        )
        with mock.patch.object(
            discover,
            "fetch_http_snapshot",
            return_value={"data": html_page, "source_key": "https://example.com/blog/", "content_type": "text/html"},
        ):
            res2 = discover.sniff_rss_feeds("https://example.com/blog/")
        self.assertFalse(res2["is_direct_feed"])
        self.assertEqual(len(res2["feeds"]), 1)
        self.assertEqual(res2["feeds"][0]["url"], "https://example.com/atom.xml")
        self.assertEqual(res2["feeds"][0]["title"], "Updates")

        # SSRF guard blocks loopback URLs
        with self.assertRaises(AppError):
            discover.sniff_rss_feeds("http://127.0.0.1:8787/api/overview")

    def test_ai_client_discover_install_backup_remove_and_symlink_reject(self) -> None:
        cfg_dir = self.home / "Library" / "Application Support" / "Claude"
        cfg_dir.mkdir(parents=True)
        cfg_file = cfg_dir / "claude_desktop_config.json"
        cfg_file.write_text(json.dumps({"mcpServers": {"other_tool": {"command": "echo"}}}), encoding="utf-8")

        before = discover.discover_ai_clients(str(self.data_dir), home=self.home)
        claude = next(c for c in before["clients"] if c["id"] == "claude_desktop")
        self.assertTrue(claude["installed"])
        self.assertFalse(claude["configured"])

        inst = discover.configure_ai_client("claude_desktop", "install", str(self.data_dir), home=self.home)
        self.assertTrue(inst["configured"])
        bak = Path(str(cfg_file) + ".dingwatch.bak")
        self.assertTrue(bak.is_file())
        updated = json.loads(cfg_file.read_text(encoding="utf-8"))
        self.assertIn("other_tool", updated["mcpServers"])
        self.assertIn("dingwatch", updated["mcpServers"])

        rem = discover.configure_ai_client("claude_desktop", "remove", str(self.data_dir), home=self.home)
        self.assertFalse(rem["configured"])
        after_rem = json.loads(cfg_file.read_text(encoding="utf-8"))
        self.assertIn("other_tool", after_rem["mcpServers"])
        self.assertNotIn("dingwatch", after_rem["mcpServers"])

        # Symlinked config must be rejected
        cursor_dir = self.home / ".cursor"
        cursor_dir.mkdir()
        target = self.home / "real.json"
        target.write_text("{}", encoding="utf-8")
        os.symlink(target, cursor_dir / "mcp.json")
        with self.assertRaises(AppError) as ctx:
            discover.configure_ai_client("cursor", "install", str(self.data_dir), home=self.home)
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(ctx.exception.code, "symlink_rejected")


class TestDiscoverHTTPAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._enforce_patch = mock.patch.object(edition, "ENFORCE_PRO_LICENSE", False)
        self._enforce_patch.start()
        self.tmp = tempfile.TemporaryDirectory(prefix="dw-disc-api-")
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
        self.tmp.cleanup()
        self._enforce_patch.stop()

    def _get(self, path: str) -> dict:
        with urllib.request.urlopen(self.base + path, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _post(self, path: str, payload: dict, token: str | None = None) -> dict:
        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["X-DingWatch-Token"] = token
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_quick_setup_idempotency_storage_doctor_and_health_check(self) -> None:
        src = Path(self.tmp.name) / "docs_src"
        src.mkdir()
        dup_payload = ("DingWatch duplicate detection sample line.\n" * 60).encode("utf-8")
        unique_payload = ("Unique large quarterly report payload.\n" * 180).encode("utf-8")
        f1 = src / "invoice_a.txt"
        f2 = src / "invoice_copy.txt"
        f3 = src / "report_large.txt"
        f1.write_bytes(dup_payload)
        f2.write_bytes(dup_payload)
        f3.write_bytes(unique_payload)

        # First quick setup creates watcher and indexes 3 files
        res1 = self._post(
            "/api/discover/apply",
            {"sources": [{"label": "Docs Src", "adapter": "local_dir", "source": str(src), "pro_only": False}], "run_now": True},
            token=self.token,
        )
        self.assertTrue(res1["ok"])
        self.assertEqual(res1["created_count"], 1)
        self.assertEqual(res1["reused_count"], 0)
        self.assertEqual(res1["added_items"], 3)

        # Second apply with same folder is idempotent (reuses watcher)
        res2 = self._post(
            "/api/discover/apply",
            {"sources": [{"label": "Docs Src", "adapter": "local_dir", "source": str(src), "pro_only": False}], "run_now": False},
            token=self.token,
        )
        self.assertEqual(res2["created_count"], 0)
        self.assertEqual(res2["reused_count"], 1)

        # Read-only Storage Doctor detects the exact duplicate pair and largest file
        insights = self._get("/api/discover/storage-insights")
        self.assertTrue(insights["ok"])
        self.assertTrue(insights["read_only"])
        self.assertEqual(len(insights["duplicate_groups"]), 1)
        self.assertEqual(insights["duplicate_groups"][0]["count"], 2)
        self.assertEqual(insights["duplicate_reclaimable_bytes"], len(dup_payload))
        self.assertEqual(insights["largest_files"][0]["title"], "report_large.txt")
        # All original files strictly untouched
        self.assertTrue(f1.is_file() and f2.is_file() and f3.is_file())

        # Health check & AI clients endpoints respond cleanly
        hc = self._get("/api/discover/health-check")
        self.assertTrue(hc["ok"])
        check_ids = {c["id"] for c in hc["checks"]}
        self.assertTrue({"privacy", "disk", "ocr", "sources", "ai_mcp"}.issubset(check_ids))

        ai = self._get("/api/discover/ai-clients")
        self.assertTrue(ai["ok"])
        self.assertGreaterEqual(len(ai["clients"]), 4)

    def test_pro_only_cloud_source_returns_402_when_enforced(self) -> None:
        src = Path(self.tmp.name) / "cloud_src"
        src.mkdir()
        with mock.patch.object(edition, "ENFORCE_PRO_LICENSE", True), mock.patch.object(
            edition, "detect", return_value=("community", {"reason": "none"})
        ):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._post(
                    "/api/discover/apply",
                    {"sources": [{"label": "Dropbox", "adapter": "local_dir", "source": str(src), "pro_only": True}]},
                    token=self.token,
                )
            self.assertEqual(ctx.exception.code, 402)


if __name__ == "__main__":
    unittest.main()
