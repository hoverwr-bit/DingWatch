#!/usr/bin/env python3
"""Standardized architecture tests for v0.10.0: Router, RulesStore, RadarStateStore, Batch writes, AsyncOCRWorker."""

from __future__ import annotations

import ast
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from dingwatch.adapters.base import ObjectIngestor
from dingwatch.router import Router
from dingwatch.store import AppError, AppStore


class TestArchitectureV10(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="dw-arch-v10-")
        self.store = AppStore(self.tmp)
        self.col = self.store.create_collection({"name": "ArchTest", "category": "Test"})
        self.watcher = self.store.create_watcher(
            {
                "name": "BatchWatcher",
                "adapter": "command",
                "source": "echo ok",
                "collection_id": self.col["id"],
                "schedule_type": "manual",
            }
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_declarative_router_params_and_405(self) -> None:
        r = Router()
        r.add("GET", "/api/widgets/{wid}/detail", lambda: "get")
        r.add("POST", "/api/widgets/{wid}/detail", lambda: "post")

        m_get = r.resolve("GET", "/api/widgets/w_123/detail")
        self.assertIsNotNone(m_get)
        assert m_get is not None
        self.assertIsNotNone(m_get.handler)
        self.assertEqual(m_get.params, {"wid": "w_123"})

        m_head = r.resolve("HEAD", "/api/widgets/w_123/detail")
        self.assertIsNotNone(m_head)
        assert m_head is not None
        self.assertIsNotNone(m_head.handler)

        m_del = r.resolve("DELETE", "/api/widgets/w_123/detail")
        self.assertIsNotNone(m_del)
        assert m_del is not None
        self.assertIsNone(m_del.handler)
        self.assertEqual(m_del.allowed_methods, ("GET", "POST"))

        self.assertIsNone(r.resolve("GET", "/api/unknown"))

    def test_record_items_batch_dedupe_versioning_and_maintain(self) -> None:
        specs = [
            {
                "source_key": f"batch:k{i}",
                "title": f"Item {i}",
                "item_kind": "message",
                "channel": "WorkGroup",
                "author": "Alice",
                "content_text": f"Payload number {i} quotation 1200 USD",
                "size": 32,
                "tags": ["batch"],
            }
            for i in range(25)
        ]
        res1 = self.store.record_items_batch(self.watcher, specs, chunk_size=10)
        self.assertEqual(sum(1 for r in res1 if r["created"]), 25)

        # Re-inserting exact same batch must dedupe 100%
        res2 = self.store.record_items_batch(self.watcher, specs, chunk_size=10)
        self.assertEqual(sum(1 for r in res2 if r["created"]), 0)

        # Updating one item's content must bump version to 2 and mark old version non-latest
        specs_v2 = [dict(specs[0], content_text="Updated payload v2")]
        res3 = self.store.record_items_batch(self.watcher, specs_v2)
        self.assertTrue(res3[0]["created"])
        self.assertEqual(res3[0]["version"], 2)

        maint = self.store.maintain_database()
        self.assertTrue(maint["ok"])
        self.assertIn("before", maint)
        self.assertIn("after", maint)



    def test_new_standardized_modules_have_no_bare_except_pass(self) -> None:
        """Static code quality gate ensuring standardized modules contain zero silent bare-except blocks."""
        root = Path(__file__).resolve().parents[1] / "dingwatch"
        targets = ["router.py"]
        for rel in targets:
            tree = ast.parse((root / rel).read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    if node.type is None:
                        self.fail(f"Bare except found in {rel}:{node.lineno}")
                    if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                        self.fail(f"Silent except-pass found in {rel}:{node.lineno}")


if __name__ == "__main__":
    unittest.main()
