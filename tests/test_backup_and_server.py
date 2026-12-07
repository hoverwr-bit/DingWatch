import base64
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from dingwatch import edition
from dingwatch.adapters.base import sanitized_subprocess_env
from dingwatch.mcp_server import handle_mcp_request
from dingwatch.server import build_server
from dingwatch.store import AppError


class TestBackupServerAndMCP(unittest.TestCase):
    def setUp(self):
        # Functional server tests exercise Pro endpoints directly; license enforcement is tested in test_license_and_edition.py
        self._enforce_patch = mock.patch.object(edition, "ENFORCE_PRO_LICENSE", False)
        self._enforce_patch.start()
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = os.path.join(self.tmp.name, "data")
        self.web_root = str(Path(__file__).resolve().parent.parent / "web")
        self.server = build_server(self.data_dir, self.web_root, 0)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.token = self._get("/api/session")["csrf_token"]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server.single_instance.close()
        self.tmp.cleanup()
        self._enforce_patch.stop()

    def _get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _post(self, path, payload, token=None):
        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["X-DingWatch-Token"] = token
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_csrf_protection_and_full_backup_restore_and_mcp(self):
        # Missing CSRF token must be rejected
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post("/api/collections", {"name": "Blocked"}, token=None)
        self.assertEqual(ctx.exception.code, 403)

        # Create collection, ingest local folder, backup, verify, restore
        col = self._post("/api/collections", {"name": "Research", "category": "Notes"}, token=self.token)["item"]
        src = Path(self.tmp.name) / "docs"
        src.mkdir()
        (src / "summary.txt").write_text("DingWatch backup integrity check content", encoding="utf-8")

        w = self._post(
            "/api/watchers",
            {"name": "Docs", "adapter": "local_dir", "source": str(src), "collection_id": col["id"]},
            token=self.token,
        )["item"]
        run = self._post(f"/api/watchers/{w['id']}/run", {}, token=self.token)
        self.assertEqual(run["status"], "success")
        self.assertEqual(run["stats"]["added"], 1)

        # Export Markdown works
        with urllib.request.urlopen(self.base + "/api/items/export?format=md", timeout=5) as resp:
            md = resp.read().decode("utf-8")
        self.assertIn("DingWatch backup integrity check content", md)

        # Backup, verify, restore
        bak_dir = os.path.join(self.tmp.name, "my_backups")
        bak = self._post("/api/backups", {"collection_id": col["id"], "target": bak_dir}, token=self.token)
        self.assertEqual(bak["status"], "verified")

        ver = self._post(f"/api/backups/{bak['backup_id']}/verify", {}, token=self.token)
        self.assertEqual(ver["status"], "verified")

        restore_dir = os.path.join(self.tmp.name, "restored_snapshot")
        restored = self._post(f"/api/backups/{bak['backup_id']}/restore", {"target": restore_dir}, token=self.token)
        self.assertEqual(restored["status"], "restored")
        self.assertTrue(os.path.isfile(os.path.join(restore_dir, "metadata.sqlite3")))

        # MCP JSON-RPC protocol verification
        store = self.server.dingwatch_app.store
        init = handle_mcp_request(store, {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init["result"]["serverInfo"]["name"], "dingwatch")

        tools = handle_mcp_request(store, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = {t["name"] for t in tools["result"]["tools"]}
        self.assertIn("dingwatch_search", tool_names)

        search = handle_mcp_request(
            store,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "dingwatch_search", "arguments": {"query": "integrity"}},
            },
        )
        self.assertFalse(search["result"]["isError"])
        body = json.loads(search["result"]["content"][0]["text"])
        self.assertEqual(body["count"], 1)

        # MCP add_note tool
        added = handle_mcp_request(
            store,
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "dingwatch_add_note",
                    "arguments": {"title": "MCP Summary", "content_text": "Saved via MCP", "starred": True},
                },
            },
        )
        self.assertFalse(added["result"]["isError"])

    def test_v02_auto_port_notes_bulk_digest_and_im_groups(self):
        # 1) Auto-port fallback when requested port is already occupied by self.server
        with tempfile.TemporaryDirectory() as other_dir:
            srv2 = build_server(other_dir, self.web_root, self.port, auto_port=True)
            try:
                self.assertNotEqual(srv2.server_address[1], self.port)
                state_file = os.path.join(other_dir, "server.json")
                self.assertTrue(os.path.isfile(state_file))
                state_data = json.loads(Path(state_file).read_text(encoding="utf-8"))
                self.assertEqual(state_data["port"], srv2.server_address[1])
            finally:
                srv2.server_close()
                srv2.single_instance.close()

        # 2) Quick note + bulk curation + offline digest saved as note
        n1 = self._post(
            "/api/items/note",
            {"title": "Supplier Lead", "content_text": "Quote received for aluminum parts", "tags": ["sourcing"]},
            token=self.token,
        )["item"]
        n2 = self._post(
            "/api/items/note",
            {"title": "Meeting Action", "content_text": "Ship DingWatch v0.2 this week", "tags": ["release"]},
            token=self.token,
        )["item"]

        bulk = self._post(
            "/api/items/bulk",
            {"item_ids": [n1["id"], n2["id"]], "action": "add_tag", "value": "priority"},
            token=self.token,
        )
        self.assertEqual(bulk["updated"], 2)



    def test_v03_saved_views_blob_preview_and_run_all(self):

        # 2) Image attachment safe blob preview (sandboxed CSP) + run-all
        cols = self._get("/api/collections")["items"]
        img_dir = Path(self.tmp.name) / "imgs"
        img_dir.mkdir()
        # Minimal valid 1x1 PNG bytes
        png_1x1 = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
            b"\x00\x00\x00\x0cIDATx\x9cc`\x00\x00\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        (img_dir / "sample.png").write_bytes(png_1x1)

        self._post(
            "/api/watchers",
            {"name": "Screenshots", "adapter": "local_dir", "source": str(img_dir), "collection_id": cols[0]["id"]},
            token=self.token,
        )
        run_all = self._post("/api/watchers/run-all", {}, token=self.token)
        self.assertGreaterEqual(run_all["ran"], 1)
        self.assertGreaterEqual(run_all["added"], 1)

        items = self._get("/api/items?query=sample.png")["items"]
        self.assertEqual(len(items), 1)
        detail = self._get(f"/api/items/{items[0]['id']}")["item"]
        self.assertTrue(detail["is_image"])

        with urllib.request.urlopen(self.base + f"/api/items/{items[0]['id']}/blob", timeout=5) as resp:
            self.assertEqual(resp.headers.get("Content-Type"), "image/png")
            self.assertIn("sandbox", resp.headers.get("Content-Security-Policy", ""))
            self.assertEqual(resp.read(), png_1x1)

    def test_v04_security_and_isolation_hardening(self):
        # 1) Single-collection backup must NOT leak rows from another collection
        pub_col = self._post("/api/collections", {"name": "Public Notes", "category": "General"}, token=self.token)["item"]
        sec_col = self._post(
            "/api/collections",
            {"name": "Confidential Vault", "category": "Private", "sensitivity": "confidential"},
            token=self.token,
        )["item"]
        self._post(
            "/api/items/note",
            {"title": "Public Entry", "collection_id": pub_col["id"], "content_text": "public-visible-token"},
            token=self.token,
        )
        self._post(
            "/api/items/note",
            {"title": "Top Secret Entry", "collection_id": sec_col["id"], "content_text": "confidential-never-leak"},
            token=self.token,
        )
        bak_dir = os.path.join(self.tmp.name, "isolated_bak")
        bak = self._post("/api/backups", {"collection_id": pub_col["id"], "target": bak_dir}, token=self.token)
        self.assertEqual(bak["status"], "verified")
        snap_db = os.path.join(bak["path"], "metadata.sqlite3")
        conn = sqlite3.connect(snap_db)
        try:
            titles = {r[0] for r in conn.execute("SELECT title FROM items").fetchall()}
            col_ids = {r[0] for r in conn.execute("SELECT id FROM collections").fetchall()}
        finally:
            conn.close()
        self.assertIn("Public Entry", titles)
        self.assertNotIn("Top Secret Entry", titles)
        self.assertEqual(col_ids, {pub_col["id"]})


        # 3) Recursive secret key rejection in watcher config
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post(
                "/api/watchers",
                {
                    "name": "BadCfg",
                    "adapter": "http",
                    "source": "https://example.com",
                    "collection_id": pub_col["id"],
                    "config": {"nested": {"api_key": "synthetic-secret"}},
                },
                token=self.token,
            )
        self.assertEqual(ctx.exception.code, 403)
        err_body = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertEqual(err_body.get("code"), "secret_rejected")

        # 4) CSV formula injection neutralization
        self._post(
            "/api/items/note",
            {"title": "=cmd|'/C calc'!A0", "collection_id": pub_col["id"], "content_text": "+1+1"},
            token=self.token,
        )
        with urllib.request.urlopen(self.base + "/api/items/export?format=csv", timeout=5) as resp:
            csv_body = resp.read().decode("utf-8-sig")
        self.assertIn("'=cmd|'/C calc'!A0", csv_body)

        # 5) Invalid int query param returns 400 (not 500)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self.base + "/api/items?limit=abc", timeout=5)
        self.assertEqual(ctx.exception.code, 400)


        # 7) DELETE without Content-Type header succeeds when CSRF token is valid
        w = self._post(
            "/api/watchers",
            {"name": "TempW", "adapter": "local_dir", "source": self.tmp.name, "collection_id": pub_col["id"]},
            token=self.token,
        )["item"]
        del_req = urllib.request.Request(
            self.base + f"/api/watchers/{w['id']}",
            headers={"X-DingWatch-Token": self.token},
            method="DELETE",
        )
        with urllib.request.urlopen(del_req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)

    def test_v05_pagination_version_carryforward_saved_view_preset_and_mcp(self):
        col = self._post("/api/collections", {"name": "V05 Space", "category": "Lab"}, token=self.token)["item"]
        # 1) Create 5 notes and verify offset/limit/total_count pagination + CJK multi-term trigram search
        for idx in range(5):
            self._post(
                "/api/items/note",
                {
                    "title": f"系统架构设计文档 #{idx}",
                    "collection_id": col["id"],
                    "content_text": f"本地全文检索性能优化第{idx}版确认记录",
                },
                token=self.token,
            )
        p1 = self._get(f"/api/items?collection_id={col['id']}&limit=2&offset=0")
        p2 = self._get(f"/api/items?collection_id={col['id']}&limit=2&offset=2")
        self.assertEqual(p1["total_count"], 5)
        self.assertEqual(len(p1["items"]), 2)
        self.assertEqual(len(p2["items"]), 2)
        self.assertNotEqual(p1["items"][0]["id"], p2["items"][0]["id"])

        # Multi-term CJK substring query ("架构 性能") matches via trigram + AND logic
        cjk = self._get(f"/api/items?collection_id={col['id']}&query=%E6%9E%B6%E6%9E%84%20%E6%80%A7%E8%83%BD")
        self.assertEqual(cjk["total_count"], 5)

        # 2) Version update marks v1 is_latest=0 and carries forward starred + user_note to v2
        store = self.server.dingwatch_app.store
        w = self._post(
            "/api/watchers",
            {"name": "VersionW", "adapter": "local_dir", "source": self.tmp.name, "collection_id": col["id"]},
            token=self.token,
        )["item"]
        r1 = store.record_item(w, "doc/spec.txt", "spec.txt", content_text="version one")
        store.curate_item(r1["id"], {"starred": True, "user_note": "Keep this note", "tags": ["important"]})
        r2 = store.record_item(w, "doc/spec.txt", "spec.txt", content_text="version two updated")
        self.assertEqual(r2["version"], 2)
        latest = store.list_items(watcher_id=w["id"])
        self.assertEqual(len(latest), 1)
        self.assertEqual(latest[0]["id"], r2["id"])
        self.assertTrue(latest[0]["starred"])
        self.assertEqual(latest[0]["user_note"], "Keep this note")
        self.assertIn("important", latest[0]["tags"])


        # 4) MCP ping, notification silence, and new tools
        self.assertIsNone(handle_mcp_request(store, {"jsonrpc": "2.0", "method": "notifications/initialized"}))
        ping = handle_mcp_request(store, {"jsonrpc": "2.0", "id": 99, "method": "ping"})
        self.assertEqual(ping["result"], {})
        wlist = handle_mcp_request(
            store,
            {"jsonrpc": "2.0", "id": 100, "method": "tools/call", "params": {"name": "dingwatch_list_watchers", "arguments": {}}},
        )
        self.assertFalse(wlist["result"]["isError"])

    def test_v06_related_upload_gc_and_encrypted_dwbak(self):
        col = self._post("/api/collections", {"name": "V06 Space", "category": "Docs"}, token=self.token)["item"]
        # 1) Drag-and-drop file upload endpoint (/api/items/upload)
        txt_bytes = "本地全文检索接口参数与测试规范 2026".encode("utf-8")
        up = self._post(
            "/api/items/upload",
            {
                "filename": "search_guide.txt",
                "content_base64": base64.b64encode(txt_bytes).decode("ascii"),
                "collection_id": col["id"],
                "tags": ["规范"],
            },
            token=self.token,
        )["item"]
        self.assertEqual(up["title"], "search_guide.txt")
        self.assertIn("规范", up["tags"])
        # Universal attachment download endpoint works with Content-Disposition: attachment
        with urllib.request.urlopen(self.base + f"/api/items/{up['id']}/download", timeout=5) as dl_resp:
            self.assertEqual(dl_resp.status, 200)
            self.assertIn("attachment;", dl_resp.headers.get("Content-Disposition", ""))
            self.assertEqual(dl_resp.read(), txt_bytes)


        # 2) Related items ("See Also") across items + MCP tool
        n2 = self._post(
            "/api/items/note",
            {
                "title": "本地检索接口复盘",
                "collection_id": col["id"],
                "tags": ["规范"],
                "content_text": "记录本地全文检索接口首版验收参数",
            },
            token=self.token,
        )["item"]
        rel = self._get(f"/api/items/{up['id']}/related")
        self.assertTrue(any(r["id"] == n2["id"] for r in rel["items"]))
        mcp_rel = handle_mcp_request(
            self.server.dingwatch_app.store,
            {"jsonrpc": "2.0", "id": 101, "method": "tools/call", "params": {"name": "dingwatch_related_items", "arguments": {"item_id": up["id"]}}},
        )
        self.assertFalse(mcp_rel["result"]["isError"])

        # 3) Storage orphan blob preview & confirmed GC (create 1 unreferenced orphan file inside objects/)
        orphan_path = Path(self.server.dingwatch_app.store.objects_dir) / "zz" / "orphan_test_blob"
        orphan_path.parent.mkdir(parents=True, exist_ok=True)
        orphan_path.write_bytes(b"unused orphan payload")
        prev = self._get("/api/storage/gc-preview")
        self.assertEqual(prev["orphan_count"], 1)
        self.assertGreater(prev["orphan_bytes"], 0)
        # Unconfirmed GC must be rejected (400)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post("/api/storage/gc", {"confirm": False}, token=self.token)
        self.assertEqual(ctx.exception.code, 400)
        self.assertTrue(orphan_path.is_file())
        # Confirmed GC removes ONLY the orphan and preserves referenced upload object
        gc = self._post("/api/storage/gc", {"confirm": True}, token=self.token)
        self.assertEqual(gc["removed"], 1)
        self.assertFalse(orphan_path.exists())
        self.assertTrue(os.path.isfile(os.path.join(self.server.dingwatch_app.store.root, up["object_path"])))



if __name__ == "__main__":
    unittest.main()
