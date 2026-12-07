import tempfile
import unittest

from dingwatch.store import AppError, AppStore


class TestStoreAndFTS(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AppStore(self.tmp.name)
        self.col = self.store.create_collection(
            {
                "name": "Project Alpha",
                "category": "Work",
                "tags": ["alpha"],
                "rules": ".pdf=doc\n架构=architecture",
                "sensitivity": "internal",
            }
        )
        self.watcher = self.store.create_watcher(
            {
                "name": "Local Docs",
                "adapter": "local_dir",
                "source": self.tmp.name,
                "collection_id": self.col["id"],
                "schedule_type": "manual",
            }
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_secret_rejected_in_watcher_config(self):
        with self.assertRaises(AppError) as ctx:
            self.store.create_watcher(
                {
                    "name": "Bad Config",
                    "adapter": "http",
                    "source": "https://example.com",
                    "collection_id": self.col["id"],
                    "config": {"token": "dummy_secret_token_fixture"},
                }
            )
        self.assertEqual(ctx.exception.code, "secret_rejected")

    def test_record_dedupe_versioning_and_fts_curation(self):
        w = self.store.get_watcher(self.watcher["id"])
        r1 = self.store.record_item(
            w,
            "doc/spec.md",
            "Architecture Spec",
            item_kind="file",
            channel="specs",
            author="Alice",
            content_text="Local-first SQLite FTS5 indexing for 架构评审 and multi-source search.",
            size=64,
            tags=["alpha", "spec"],
        )
        self.assertTrue(r1["created"])
        self.assertEqual(r1["version"], 1)

        # Identical sha256 deduplicates
        r_dup = self.store.record_item(
            w,
            "doc/spec.md",
            "Architecture Spec",
            item_kind="file",
            channel="specs",
            author="Alice",
            content_text="Local-first SQLite FTS5 indexing for 架构评审 and multi-source search.",
            size=64,
            tags=["alpha", "spec"],
        )
        self.assertFalse(r_dup["created"])

        # Changed content increments version
        r2 = self.store.record_item(
            w,
            "doc/spec.md",
            "Architecture Spec v2",
            item_kind="file",
            channel="specs",
            author="Alice",
            content_text="Updated release notes for DingWatch.",
            size=40,
            tags=["alpha"],
        )
        self.assertTrue(r2["created"])
        self.assertEqual(r2["version"], 2)

        # Latest view shows only v2; history search (only_latest=False) still finds v1's Chinese term
        latest = self.store.list_items(watcher_id=w["id"])
        self.assertEqual(len(latest), 1)
        self.assertEqual(latest[0]["id"], r2["id"])

        hits_cn = self.store.list_items(query="架构评审", only_latest=False)
        self.assertEqual(len(hits_cn), 1)
        self.assertEqual(hits_cn[0]["id"], r1["id"])

        # Curate latest item: star, add note, update tags, then search by note
        updated = self.store.curate_item(
            r2["id"],
            {"starred": True, "tags": ["alpha", "important"], "user_note": "Follow up next Tuesday"},
        )
        self.assertTrue(updated["starred"])
        self.assertIn("important", updated["tags"])

        note_hits = self.store.list_items(query="Tuesday", starred=True)
        self.assertEqual(len(note_hits), 1)
        self.assertEqual(note_hits[0]["id"], r2["id"])

        # Archive hides from default active view
        self.store.curate_item(r2["id"], {"archived": True})
        self.assertEqual(len(self.store.list_items(query="Tuesday", archived=False)), 0)
        self.assertEqual(len(self.store.list_items(query="Tuesday", archived=True)), 1)


if __name__ == "__main__":
    unittest.main()
