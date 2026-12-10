#!/usr/bin/env python3
"""Unit & HTTP API tests for DingWatch Read-Only External Intrusion & Exposure Watch."""

from __future__ import annotations

import base64
import json
import os
import plistlib
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from dingwatch import edition, security_watch
from dingwatch.server import build_server
from dingwatch.store import AppError, AppStore


class TestSecurityWatchUnit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="dw-sec-")
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.store = AppStore(str(self.root / "data"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_ssh_authorized_keys_fingerprint_only_never_reads_private_keys(self) -> None:
        ssh_dir = self.home / ".ssh"
        ssh_dir.mkdir()
        (ssh_dir / "id_ed25519").write_text("dummy-fixture-private-never-read\n", encoding="utf-8")
        pub_b64 = base64.b64encode(b"synthetic-public-key-blob-v1").decode("ascii")
        (ssh_dir / "authorized_keys").write_text(
            f"# comment\nssh-ed25519 {pub_b64} alice@studio-mac\n",
            encoding="utf-8",
        )
        res = security_watch._scan_ssh_authorized_keys(home=self.home)
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["keys"][0]["comment"], "alice@studio-mac")
        self.assertTrue(res["keys"][0]["fingerprint"].startswith("SHA256:"))
        serialized = json.dumps(res)
        self.assertNotIn(pub_b64, serialized)
        self.assertNotIn("dummy-fixture-private-never-read", serialized)

    def test_launch_items_and_baseline_drift_alerts(self) -> None:
        la_dir = self.home / "Library" / "LaunchAgents"
        la_dir.mkdir(parents=True)
        fake_bin = self.home / "unsigned_helper.sh"
        fake_bin.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
        plist_path = la_dir / "com.example.demo.plist"
        with open(plist_path, "wb") as fh:
            plistlib.dump({"Label": "com.example.demo", "ProgramArguments": [str(fake_bin)]}, fh)

        # Scan 1 establishes baseline
        with mock.patch.object(
            security_watch,
            "_scan_external_tcp_listeners",
            return_value={"available": True, "external": [], "loopback_count": 2},
        ), mock.patch.object(
            security_watch, "_scan_remote_access", return_value={"ssh_enabled": False, "screen_sharing_enabled": False, "remote_management_enabled": False, "active_services": []}
        ), mock.patch.object(
            security_watch, "_scan_system_shields", return_value={"firewall": "on", "filevault": "on", "gatekeeper": "on"}
        ), mock.patch.object(
            security_watch, "_scan_recent_remote_logins", return_value={"available": True, "remote_count": 0, "sessions": []}
        ), mock.patch.object(
            security_watch, "_check_codesign_signed", return_value="signed"
        ):
            s1 = security_watch.scan_intrusion_risks(self.store, deep_checks=True, home=self.home)
        self.assertTrue(s1["ok"])
        self.assertTrue(s1["read_only"])
        self.assertEqual(s1["drift_alerts"], [])
        self.assertEqual(s1["score"], 100)

        # Now simulate a newly opened external port + new SSH authorized key + new unsigned agent
        ssh_dir = self.home / ".ssh"
        ssh_dir.mkdir()
        pub_b64 = base64.b64encode(b"synthetic-new-key-blob-v2").decode("ascii")
        (ssh_dir / "authorized_keys").write_text(f"ssh-ed25519 {pub_b64} intruder@box\n", encoding="utf-8")
        with open(la_dir / "com.unknown.backdoor.plist", "wb") as fh:
            plistlib.dump({"Label": "com.unknown.backdoor", "ProgramArguments": [str(fake_bin)]}, fh)

        with mock.patch.object(
            security_watch,
            "_scan_external_tcp_listeners",
            return_value={
                "available": True,
                "external": [{"process": "nc", "pid": 999, "port": 4444, "bind": "*", "proto": "IPv4"}],
                "loopback_count": 2,
            },
        ), mock.patch.object(
            security_watch, "_scan_remote_access", return_value={"ssh_enabled": False, "screen_sharing_enabled": False, "remote_management_enabled": False, "active_services": []}
        ), mock.patch.object(
            security_watch, "_scan_system_shields", return_value={"firewall": "on", "filevault": "on", "gatekeeper": "on"}
        ), mock.patch.object(
            security_watch, "_scan_recent_remote_logins", return_value={"available": True, "remote_count": 0, "sessions": []}
        ), mock.patch.object(
            security_watch, "_check_codesign_signed", return_value="unsigned"
        ):
            s2 = security_watch.scan_intrusion_risks(self.store, deep_checks=True, home=self.home)

        drift_kinds = {d["kind"] for d in s2["drift_alerts"]}
        self.assertIn("new_external_ports", drift_kinds)
        self.assertIn("new_launch_items", drift_kinds)
        self.assertIn("new_authorized_keys", drift_kinds)
        self.assertLess(s2["score"], 85)

        hist = security_watch.list_security_history(self.store)
        self.assertEqual(len(hist["snapshots"]), 2)
        self.assertEqual(hist["snapshots"][0]["drift_count"], 3)

    def test_invalid_setting_target_rejected(self) -> None:
        with self.assertRaises(AppError) as ctx:
            security_watch.open_macos_setting("evil_target")
        self.assertEqual(ctx.exception.status, 400)

    def test_friendly_process_label_sanitizes_paths(self) -> None:
        self.assertEqual(
            security_watch._friendly_process_label(
                "/Applications/Docker.app/Contents/MacOS/com.docker.backend services", "com.docke"
            ),
            "Docker.app",
        )
        lbl = security_watch._friendly_process_label(
            "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/Resources/Python.app/Contents/MacOS/Python /Users/example/Desktop/My App/start_lan_server.py --token secret123",
            "Python",
        )
        self.assertEqual(lbl, "Python (start_lan_server.py)")
        self.assertNotIn("example", lbl)
        self.assertNotIn("secret123", lbl)


class TestSecurityWatchHTTPAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._enforce_patch = mock.patch.object(edition, "ENFORCE_PRO_LICENSE", False)
        self._enforce_patch.start()
        self.tmp = tempfile.TemporaryDirectory(prefix="dw-sec-api-")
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
        with urllib.request.urlopen(self.base + path, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_security_scan_endpoint_and_starter_graceful_fallback(self) -> None:
        # Mock system calls so HTTP test is deterministic and fast across OS/hosts
        with mock.patch.object(
            security_watch,
            "_scan_external_tcp_listeners",
            return_value={"available": True, "external": [], "loopback_count": 1},
        ), mock.patch.object(
            security_watch, "_scan_remote_access", return_value={"ssh_enabled": False, "screen_sharing_enabled": False, "remote_management_enabled": False, "active_services": []}
        ), mock.patch.object(
            security_watch, "_scan_system_shields", return_value={"firewall": "on", "filevault": "on", "gatekeeper": "on"}
        ), mock.patch.object(
            security_watch, "_scan_launch_items", return_value={"total": 0, "unsigned_count": 0, "unsigned": [], "items": []}
        ), mock.patch.object(
            security_watch, "_scan_recent_remote_logins", return_value={"available": True, "remote_count": 0, "sessions": []}
        ):
            res = self._get("/api/security/scan")
            self.assertTrue(res["ok"])
            self.assertTrue(res["deep_checks"])
            self.assertEqual(len(res["checks"]), 6)

            # Under enforced Starter mode, graceful fallback runs 3 basic checks with deep_pro_locked=True
            with mock.patch.object(edition, "ENFORCE_PRO_LICENSE", True), mock.patch.object(
                edition, "detect", return_value=("community", {"reason": "none"})
            ):
                res_basic = self._get("/api/security/scan")
                self.assertTrue(res_basic["ok"])
                self.assertFalse(res_basic["deep_checks"])
                self.assertTrue(res_basic["deep_pro_locked"])
                self.assertEqual(len(res_basic["checks"]), 3)

                # Explicit require_deep=1 returns 402
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    self._get("/api/security/scan?require_deep=1")
                self.assertEqual(ctx.exception.code, 402)


if __name__ == "__main__":
    unittest.main()
