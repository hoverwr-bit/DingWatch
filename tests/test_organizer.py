#!/usr/bin/env python3
"""Unit & HTTP API tests for DingWatch v1.2 Dry-Run Smart Filing and 1-Click Undo Ledger."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from dingwatch import edition, organizer
from dingwatch.server import build_server
from dingwatch.store import AppError, AppStore


class TestSmartOrganizer(unittest.TestCase):
    def setUp(self) -> None:
        self._enforce_patch = mock.patch.object(edition, "ENFORCE_PRO_LICENSE", False)
        self._enforce_patch.start()
        self.tmp = tempfile.TemporaryDirectory(prefix="dw-org-")
        self.root = Path(self.tmp.name)
        self.data_dir = self.root / "data"
        self.desktop = self.root / "Desktop"
        self.downloads = self.root / "Downloads"
        self.dest = self.root / "Organized"
        self.desktop.mkdir()
        self.downloads.mkdir()
        self.store = AppStore(str(self.data_dir))

    def tearDown(self) -> None:
        self.tmp.cleanup()
        self._enforce_patch.stop()

    def _age_file(self, path: Path, days: float) -> None:
        ts = time.time() - days * 86400
        os.utime(path, (ts, ts))

    def test_dry_run_ocr_hints_collisions_exclusions_and_undo(self) -> None:
        # 1. Seed messy Desktop & Downloads files
        shot = self.desktop / "Screenshot 2026-06-01.png"
        shot.write_bytes(b"\x89PNG\r\n\x1a\nshot-bytes")
        self._age_file(shot, 2)

        # Unnamed image whose OCR text in DingWatch index mentions "Invoice"
        ocr_img = self.desktop / "scan_0099.png"
        ocr_img.write_bytes(b"\x89PNG\r\n\x1a\ninvoice-scan")
        self._age_file(ocr_img, 2)

        col = self.store.ensure_default_collection()
        watcher = self.store.create_watcher(
            {"name": "Desk", "adapter": "local_dir", "source": str(self.desktop), "collection_id": col["id"]}
        )
        self.store.record_item(
            watcher,
            source_key="scan_0099.png",
            title="scan_0099.png",
            item_kind="file",
            summary="Tax Invoice #2026-881 Total $420",
            content_text="Official Receipt & Invoice for equipment",
            size=len(ocr_img.read_bytes()),
        )

        # Old installer (>30 days)
        dmg = self.downloads / "ToolSetup.dmg"
        dmg.write_bytes(b"installer-binary-fixture")
        self._age_file(dmg, 45)

        # Active partial download (must be skipped)
        part = self.downloads / "bigfile.zip.crdownload"
        part.write_bytes(b"partial")
        self._age_file(part, 1)

        # Freshly modified file (must be skipped when min_age_minutes=10)
        fresh = self.downloads / "fresh_draft.pdf"
        fresh.write_bytes(b"%PDF-1.4 fresh")

        # Symlink (must be skipped)
        target = self.root / "outside.txt"
        target.write_text("outside", encoding="utf-8")
        os.symlink(target, self.desktop / "link.txt")

        # Collision tests: exact duplicate at destination vs differing content with same name
        year_str = time.strftime("%Y", time.localtime(time.time() - 2 * 86400))
        docs_dir = self.dest / "Documents" / year_str
        docs_dir.mkdir(parents=True)

        exact_dup = self.downloads / "same.pdf"
        exact_dup.write_bytes(b"%PDF-same-content")
        self._age_file(exact_dup, 2)
        (docs_dir / "same.pdf").write_bytes(b"%PDF-same-content")

        diff_collide = self.downloads / "report.pdf"
        diff_collide.write_bytes(b"%PDF-new-version")
        self._age_file(diff_collide, 2)
        (docs_dir / "report.pdf").write_bytes(b"%PDF-old-version")

        # Run strictly read-only dry-run plan
        plan = organizer.plan_smart_filing(
            self.store,
            sources=[str(self.desktop), str(self.downloads)],
            dest_root=str(self.dest),
            min_age_minutes=10,
            use_ocr_hints=True,
        )
        self.assertTrue(plan["ok"])
        self.assertTrue(plan["dry_run"])

        # Dry-run MUST NOT move any files
        self.assertTrue(shot.is_file() and ocr_img.is_file() and dmg.is_file() and diff_collide.is_file())

        by_name = {m["filename"]: m for m in plan["moves"]}
        self.assertIn("Screenshot 2026-06-01.png", by_name)
        self.assertEqual(by_name["Screenshot 2026-06-01.png"]["bucket"], "screenshots")

        # OCR-routed unnamed scan goes to Finance!
        self.assertIn("scan_0099.png", by_name)
        self.assertEqual(by_name["scan_0099.png"]["bucket"], "finance")
        self.assertTrue(by_name["scan_0099.png"]["ocr_matched"])

        # Stale installer flagged
        self.assertIn("ToolSetup.dmg", by_name)
        self.assertTrue(by_name["ToolSetup.dmg"]["stale_installer_hint"])

        # Different-content collision auto-suffixed to report (2).pdf
        self.assertIn("report.pdf", by_name)
        self.assertTrue(by_name["report.pdf"]["dst"].endswith("report (2).pdf"))

        # Exclusions respected
        self.assertNotIn("bigfile.zip.crdownload", by_name)
        self.assertNotIn("fresh_draft.pdf", by_name)
        self.assertNotIn("link.txt", by_name)
        self.assertNotIn("same.pdf", by_name)

        # Apply the planned moves
        applied = organizer.apply_smart_filing(self.store, plan["moves"], dest_root=str(self.dest))
        self.assertTrue(applied["ok"])
        self.assertEqual(applied["moved_count"], 4)
        self.assertEqual(applied["error_count"], 0)
        self.assertTrue(applied["can_undo"])
        batch_id = applied["batch_id"]

        # Original files moved, existing report.pdf untouched, new report (2).pdf created
        self.assertFalse(shot.exists())
        self.assertEqual((docs_dir / "report.pdf").read_bytes(), b"%PDF-old-version")
        self.assertEqual((docs_dir / "report (2).pdf").read_bytes(), b"%PDF-new-version")

        # Occupy one original path before Undo -> Undo must restore the other 3 and refuse to overwrite occupied path
        shot.write_bytes(b"new-unrelated-file")
        undone = organizer.undo_filing_batch(self.store, batch_id)
        self.assertEqual(undone["restored_count"], 3)
        self.assertEqual(undone["conflict_count"], 1)
        self.assertEqual(undone["status"], "partial_undone")
        self.assertEqual(shot.read_bytes(), b"new-unrelated-file")
        self.assertEqual(ocr_img.read_bytes(), b"\x89PNG\r\n\x1a\ninvoice-scan")
        self.assertEqual(diff_collide.read_bytes(), b"%PDF-new-version")

        # Clear occupied path and finish Undo cleanly
        shot.unlink()
        undone2 = organizer.undo_filing_batch(self.store, batch_id)
        self.assertEqual(undone2["restored_count"], 1)
        self.assertEqual(undone2["conflict_count"], 0)
        self.assertEqual(undone2["status"], "undone")
        self.assertEqual(shot.read_bytes(), b"\x89PNG\r\n\x1a\nshot-bytes")

    def test_protected_source_rejected(self) -> None:
        ssh_dir = self.root / ".ssh"
        ssh_dir.mkdir()
        with self.assertRaises(AppError) as ctx:
            organizer.plan_smart_filing(self.store, sources=[str(ssh_dir)], dest_root=str(self.dest))
        self.assertEqual(ctx.exception.status, 403)


class TestOrganizerHTTPAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._enforce_patch = mock.patch.object(edition, "ENFORCE_PRO_LICENSE", False)
        self._enforce_patch.start()
        self.tmp = tempfile.TemporaryDirectory(prefix="dw-org-api-")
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

    def test_http_plan_apply_history_undo_roundtrip(self) -> None:
        src = Path(self.tmp.name) / "messy"
        dst = Path(self.tmp.name) / "clean"
        src.mkdir()
        f = src / "Invoice_2026_05.pdf"
        f.write_bytes(b"%PDF-invoice-api-test")
        old_ts = time.time() - 3600
        os.utime(f, (old_ts, old_ts))

        plan = self._post("/api/organize/plan", {"sources": [str(src)], "dest_root": str(dst), "min_age_minutes": 5})
        self.assertEqual(plan["planned_count"], 1)
        self.assertEqual(plan["moves"][0]["bucket"], "finance")

        applied = self._post("/api/organize/apply", {"moves": plan["moves"], "dest_root": str(dst)})
        self.assertEqual(applied["moved_count"], 1)
        batch_id = applied["batch_id"]
        self.assertFalse(f.exists())

        hist = self._get("/api/organize/history")
        self.assertEqual(len(hist["batches"]), 1)
        self.assertTrue(hist["batches"][0]["can_undo"])

        undone = self._post(f"/api/organize/undo/{batch_id}", {})
        self.assertEqual(undone["restored_count"], 1)
        self.assertEqual(undone["status"], "undone")
        self.assertEqual(f.read_bytes(), b"%PDF-invoice-api-test")


if __name__ == "__main__":
    unittest.main()
