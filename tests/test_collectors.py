import http.server
import json
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

from dingwatch.adapters import CollectorEngine
from dingwatch.adapters.http_source import validate_http_url
from dingwatch.store import AppError, AppStore


class _TinyHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"status": "ok", "summary": "Synthetic feed update"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class TestCollectors(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = os.path.join(self.tmp.name, "data")
        self.store = AppStore(self.data_dir)
        self.engine = CollectorEngine(self.store)
        self.col = self.store.create_collection(
            {"name": "All Sources", "category": "General", "rules": ".md=markdown\ninvoice=finance"}
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_local_dir_adapter_and_protected_skip(self):
        src = Path(self.tmp.name) / "src_files"
        src.mkdir()
        (src / "notes.md").write_text("# Quarterly Plan\nReview invoice #42.", encoding="utf-8")
        # Synthetic .docx file (zero-dependency Office XML extraction test)
        with zipfile.ZipFile(src / "spec.docx", "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>本地索引验收标准V5</w:t></w:r></w:p></w:body></w:document>",
            )
        (src / ".env").write_text("SECRET=should_be_skipped", encoding="utf-8")
        ssh_dir = src / ".ssh"
        ssh_dir.mkdir()
        (ssh_dir / "id_ed25519").write_text("PRIVATE", encoding="utf-8")

        w = self.store.create_watcher(
            {"name": "Local Folder", "adapter": "local_dir", "source": str(src), "collection_id": self.col["id"]}
        )
        res = self.engine.run_watcher(w["id"])
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["stats"]["added"], 2)
        self.assertGreaterEqual(res["stats"]["skipped"], 2)

        # Second run hits (mtime, size) manifest without re-hashing unchanged files
        res2 = self.engine.run_watcher(w["id"])
        self.assertEqual(res2["stats"]["added"], 0)
        self.assertEqual(res2["stats"]["unchanged"], 2)

        items = self.store.list_items(query="Quarterly", include_content=True)
        self.assertEqual(len(items), 1)
        self.assertIn("markdown", items[0]["tags"])
        self.assertIn("finance", items[0]["tags"])

        # CJK substring search matches inside .docx extracted content
        cn_hits = self.store.list_items(query="索引验收", include_content=True)
        self.assertEqual(len(cn_hits), 1)
        self.assertEqual(cn_hits[0]["title"], "spec.docx")

    def test_http_adapter_and_credential_guard(self):
        with self.assertRaises(AppError):
            validate_http_url("https://user:pass@example.com/feed")
        with self.assertRaises(AppError):
            validate_http_url("https://example.com/data?api_key=123")
        # Default SSRF guard blocks loopback and cloud metadata IPs
        with self.assertRaises(AppError):
            validate_http_url("http://127.0.0.1:9229/json")
        with self.assertRaises(AppError):
            validate_http_url("http://169.254.169.254/latest/meta-data")

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _TinyHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            w = self.store.create_watcher(
                {
                    "name": "Local Feed",
                    "adapter": "http",
                    "source": f"http://127.0.0.1:{port}/status.json",
                    "collection_id": self.col["id"],
                    "config": {"allow_private_network": True},
                }
            )
            res = self.engine.run_watcher(w["id"])
            self.assertEqual(res["status"], "success")
            self.assertEqual(res["stats"]["added"], 1)
            hits = self.store.list_items(query="Synthetic feed")
            self.assertEqual(len(hits), 1)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_mail_emlx_adapter(self):
        mail_dir = Path(self.tmp.name) / "mail"
        mail_dir.mkdir()
        rfc822 = (
            b"From: Alice <alice@example.com>\r\n"
            b"To: Bob <bob@example.com>\r\n"
            b"Subject: Invoice Confirmation\r\n"
            b"Message-ID: <msg-001@example.com>\r\n"
            b"Date: Mon, 30 Nov 2026 10:00:00 +0700\r\n"
            b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
            b"Please review the attached invoice summary.\r\n"
        )
        emlx_bytes = f"{len(rfc822)}\n".encode("ascii") + rfc822 + b"<?xml version='1.0'?><plist/>"
        (mail_dir / "1001.emlx").write_bytes(emlx_bytes)

        w = self.store.create_watcher(
            {"name": "Local Mail", "adapter": "mail_emlx", "source": str(mail_dir), "collection_id": self.col["id"]}
        )
        res = self.engine.run_watcher(w["id"])
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["stats"]["added"], 1)
        hits = self.store.list_items(query="Invoice Confirmation", item_kind="email")
        self.assertEqual(len(hits), 1)
        self.assertIn("finance", hits[0]["tags"])

    def test_command_probe_adapter(self):
        script = Path(self.tmp.name) / "probe.py"
        script.write_text(
            'import json; print(json.dumps([{"id":"evt-1","title":"Build Green","content":"All 42 checks passed","tags":["ci"]}]))\n',
            encoding="utf-8",
        )
        w = self.store.create_watcher(
            {
                "name": "CI Probe",
                "adapter": "command",
                "source": f"{sys.executable} {script}",
                "collection_id": self.col["id"],
            }
        )
        res = self.engine.run_watcher(w["id"])
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["stats"]["added"], 1)
        hits = self.store.list_items(query="Build Green", adapter="command")
        self.assertEqual(len(hits), 1)
        self.assertIn("ci", hits[0]["tags"])


if __name__ == "__main__":
    unittest.main()
