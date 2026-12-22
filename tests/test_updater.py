"""Unit & HTTP integration tests for manual opt-in DingWatch update checks."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

from dingwatch.server import build_server
from dingwatch.updater import check_for_updates, is_newer_version, safe_release_url, sanitize_notes


class UpdaterUnitTests(unittest.TestCase):
    def test_semver_comparison(self) -> None:
        self.assertTrue(is_newer_version("1.4.0", "1.3.2"))
        self.assertTrue(is_newer_version("v1.3.10", "1.3.2"))
        self.assertFalse(is_newer_version("1.3.2", "1.3.2"))
        self.assertFalse(is_newer_version("1.3.1", "1.3.2"))

    def test_safe_release_url_rejects_untrusted_hosts_and_schemes(self) -> None:
        self.assertEqual(
            safe_release_url("https://github.com/hoverwr-bit/DingWatch/releases/tag/v1.3.2"),
            "https://github.com/hoverwr-bit/DingWatch/releases/tag/v1.3.2",
        )
        self.assertEqual(
            safe_release_url("javascript:alert(1)"),
            "https://github.com/hoverwr-bit/DingWatch/releases/latest",
        )
        self.assertEqual(
            safe_release_url("https://evil.example/payload.dmg"),
            "https://github.com/hoverwr-bit/DingWatch/releases/latest",
        )

    def test_sanitize_notes_truncates_long_changelog(self) -> None:
        notes, truncated = sanitize_notes("Line\n" * 400, max_chars=200)
        self.assertTrue(truncated)
        self.assertLessEqual(len(notes), 205)

    def test_rejects_untrusted_scheme_and_redirect_ssrf(self) -> None:
        with self.assertRaises(ValueError):
            check_for_updates("1.3.2", endpoint="http://169.254.169.254/latest/meta-data/")

        class RedirectHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                self.end_headers()

            def log_message(self, *args) -> None:
                pass

        srv = HTTPServer(("127.0.0.1", 0), RedirectHandler)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            with self.assertRaises(RuntimeError):
                check_for_updates("1.3.2", endpoint=f"http://127.0.0.1:{srv.server_address[1]}/latest")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_check_for_updates_against_local_mock_endpoint(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                body = json.dumps(
                    {
                        "tag_name": "v1.4.0",
                        "name": "DingWatch v1.4.0",
                        "body": "### Security\n- Manual update check with release notes.",
                        "published_at": "2026-12-22T03:00:00Z",
                        "html_url": "https://github.com/hoverwr-bit/DingWatch/releases/tag/v1.4.0",
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:
                pass

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            res = check_for_updates(
                "1.3.2",
                endpoint=f"http://127.0.0.1:{srv.server_address[1]}/releases/latest",
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["update_available"])
            self.assertEqual(res["latest"], "1.4.0")
            self.assertIn("Manual update check", res["notes"])
            self.assertEqual(res["brew_cmd"], "brew upgrade --cask hoverwr-bit/tap/dingwatch")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_http_endpoint_requires_csrf_and_returns_release_notes(self) -> None:
        class MockGH(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                body = json.dumps(
                    {
                        "tag_name": "v9.9.9",
                        "body": "- Bug fixes",
                        "published_at": "2026-12-22T03:00:00Z",
                        "html_url": "https://github.com/hoverwr-bit/DingWatch/releases/tag/v9.9.9",
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:
                pass

        gh_srv = HTTPServer(("127.0.0.1", 0), MockGH)
        gh_th = threading.Thread(target=gh_srv.serve_forever, daemon=True)
        gh_th.start()

        with tempfile.TemporaryDirectory() as tmp:
            old_env = os.environ.get("DINGWATCH_UPDATE_URL")
            os.environ["DINGWATCH_UPDATE_URL"] = f"http://127.0.0.1:{gh_srv.server_address[1]}/releases/latest"
            srv = build_server(tmp, os.path.join(os.path.dirname(__file__), "..", "web"), 0)
            app_th = threading.Thread(target=srv.serve_forever, daemon=True)
            app_th.start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            try:
                # Without CSRF token -> 403
                req_no_csrf = urllib.request.Request(f"{base}/api/updates/check", data=b"{}", method="POST")
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req_no_csrf, timeout=5)
                self.assertEqual(ctx.exception.code, 403)

                # Fetch CSRF token then POST -> 200
                with urllib.request.urlopen(f"{base}/api/session", timeout=5) as sresp:
                    csrf = json.loads(sresp.read().decode("utf-8"))["csrf_token"]
                req_ok = urllib.request.Request(
                    f"{base}/api/updates/check",
                    data=b"{}",
                    method="POST",
                    headers={
                        "Content-Type": "application/json",
                        "X-DingWatch-Token": csrf,
                        "Origin": base,
                    },
                )
                with urllib.request.urlopen(req_ok, timeout=5) as uresp:
                    payload = json.loads(uresp.read().decode("utf-8"))
                self.assertTrue(payload["ok"])
                self.assertEqual(payload["latest"], "9.9.9")
                self.assertTrue(payload["update_available"])
                self.assertIn("Bug fixes", payload["notes"])
            finally:
                srv.shutdown()
                srv.server_close()
                gh_srv.shutdown()
                gh_srv.server_close()
                if old_env is None:
                    os.environ.pop("DINGWATCH_UPDATE_URL", None)
                else:
                    os.environ["DINGWATCH_UPDATE_URL"] = old_env


if __name__ == "__main__":
    unittest.main()
