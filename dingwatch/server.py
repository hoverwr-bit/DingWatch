#!/usr/bin/env python3
"""Localhost-only HTTP API, static WebUI host, IM discovery bridge, and background scheduler."""

from __future__ import annotations

import argparse
import base64
import csv
import fcntl
import hmac
import io
import json
import logging
import mimetypes
import os
import secrets
import shutil
import signal
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import APP_NAME, DEFAULT_PORT, PORT_FALLBACK_SPAN, __version__, edition, keychain
from .adapters import CollectorEngine
from .adapters.base import classify_tags
from .adapters.feishu import test_feishu_connection
from .adapters.imap_mail import IMAP_PROVIDERS, detect_imap_provider, test_imap_connection
from .oauth_pkce import OAUTH_PROVIDERS, OAuthFlowManager
from .adapters.local_dir import OFFICE_EXTS, _decode_text_smart, extract_office_text
from .backup import BackupEngine
from .discover import (
    analyze_storage_insights,
    apply_quick_setup,
    configure_ai_client,
    discover_ai_clients,
    open_full_disk_access_settings,
    pick_local_folder,
    run_health_check,
    scan_local_sources,
    sniff_rss_feeds,
)
from .organizer import (
    apply_smart_filing,
    list_filing_history,
    plan_smart_filing,
    undo_filing_batch,
)
from .security_watch import (
    list_security_history,
    open_macos_setting,
    scan_intrusion_risks,
)
from . import updater as _updater
from .ocr import extract_image_text, extract_pdf_text, find_ocr_binary, is_image_filename, ocr_stored_item
from .router import Router
from .store import AppError, AppStore, atomic_json, disk_info, now_iso, path_within, resolve_path

MAX_BODY_BYTES = 1024 * 1024
MAX_UPLOAD_BODY_BYTES = 24 * 1024 * 1024
MAX_UPLOAD_RAW_BYTES = 16 * 1024 * 1024
MAX_BLOB_BYTES = 20 * 1024 * 1024
MAX_LOG_BYTES = 2 * 1024 * 1024
_LOG_LOCK = threading.Lock()
QUIET_LOG_PATHS = {"/api/health", "/api/overview", "/api/session"}
SAFE_ID_RE = __import__("re").compile(r"^[A-Za-z0-9_-]{1,80}$")
SAFE_BLOB_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".csv": "text/plain; charset=utf-8",
    ".pdf": "application/pdf",
}


logger = logging.getLogger("dingwatch.server")


class DingWatchApp:
    """In-process application coordinator."""

    def __init__(self, data_root: str, web_root: str, port: int) -> None:
        self.store = AppStore(data_root)
        self.ocr_worker: Any = None
        self.web_root = os.path.realpath(web_root)
        self.port = port
        self.collector = CollectorEngine(self.store)
        self.backup = BackupEngine(self.store)
        self.oauth = OAuthFlowManager()
        self.router = self._build_router()
        self.csrf_token = secrets.token_urlsafe(32)
        self.stop_event = threading.Event()
        self.scheduler_thread: threading.Thread | None = None

    def _build_router(self) -> Router:
        """Register standardized declarative API routes."""
        r = Router()



        @r.get("/api/capabilities")
        def _get_capabilities(h: Any, _params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            ed_info = edition.describe(self.store.root)
            im_enabled = False
            decisions_enabled = False
            pro_build = False
            h._json(
                200,
                {
                    "ok": True,
                    "version": __version__,
                    "edition": ed_info["edition"],
                    "features": ed_info["features"],
                    "tiers": ed_info["tiers"],
                    "pro_build": pro_build,
                    "im_enabled": im_enabled,
                    "decisions_enabled": decisions_enabled,
                    "adapters": [a["name"] for a in self.collector.list_adapters()],
                },
            )

        @r.post("/api/storage/maintain")
        def _post_maintain(h: Any, _params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            h._json(200, self.store.maintain_database())

        @r.get("/api/discover/sources")
        def _get_discover_sources(h: Any, _params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            h._json(200, scan_local_sources(self.store))

        @r.post("/api/discover/apply")
        def _post_discover_apply(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            sources = body.get("sources") or []
            if any(isinstance(s, dict) and s.get("pro_only") for s in sources):
                edition.require("cloud_drives", data_dir=self.store.root)
            h._json(200, apply_quick_setup(self.store, self.collector, sources, run_now=bool(body.get("run_now", True))))

        @r.post("/api/discover/pick-folder")
        def _post_pick_folder(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            h._json(200, pick_local_folder(str(body.get("prompt") or "Select a folder for DingWatch")))

        @r.post("/api/discover/rss")
        def _post_discover_rss(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            h._json(200, sniff_rss_feeds(str(body.get("url") or "")))

        @r.get("/api/discover/ai-clients")
        def _get_ai_clients(h: Any, _params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            h._json(200, discover_ai_clients(self.store.root))

        @r.post("/api/discover/ai-clients/apply")
        def _post_ai_clients_apply(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            h._json(
                200,
                configure_ai_client(
                    str(body.get("client_id") or ""),
                    str(body.get("action") or "install"),
                    self.store.root,
                ),
            )

        @r.get("/api/discover/health-check")
        def _get_health_check(h: Any, _params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            ocr_ok = bool(find_ocr_binary(self.store) or (sys.platform == "darwin" and shutil.which("swiftc")))
            h._json(200, run_health_check(self.store, ocr_available=ocr_ok))

        @r.post("/api/discover/open-fda")
        def _post_open_fda(h: Any, _params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            h._json(200, open_full_disk_access_settings())

        @r.get("/api/discover/storage-insights")
        def _get_storage_insights(h: Any, _params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            h._json(200, analyze_storage_insights(self.store))

        @r.post("/api/organize/plan")
        def _post_organize_plan(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            want_ocr = bool(body.get("use_ocr_hints", True))
            ocr_locked = False
            if want_ocr and edition.ENFORCE_PRO_LICENSE and not edition.enabled("smart_filing_ocr", data_dir=self.store.root):
                if body.get("require_ocr_hints"):
                    edition.require("smart_filing_ocr", data_dir=self.store.root)
                want_ocr = False
                ocr_locked = True
            res = plan_smart_filing(
                self.store,
                sources=body.get("sources") or None,
                dest_root=str(body.get("dest_root") or ""),
                min_age_minutes=int(body.get("min_age_minutes", 10)),
                use_ocr_hints=want_ocr,
                include_other=bool(body.get("include_other", False)),
            )
            res["ocr_hints_pro_locked"] = ocr_locked
            h._json(200, res)

        @r.post("/api/organize/apply")
        def _post_organize_apply(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            res = apply_smart_filing(
                self.store,
                body.get("moves") or [],
                dest_root=str(body.get("dest_root") or ""),
            )
            h._json(200, res)

        @r.get("/api/organize/history")
        def _get_organize_history(h: Any, _params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            h._json(200, list_filing_history(self.store))

        @r.post("/api/organize/undo/{batch_id}")
        def _post_organize_undo(h: Any, params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            h._json(200, undo_filing_batch(self.store, params["batch_id"]))

        @r.get("/api/security/scan")
        def _get_security_scan(h: Any, _params: dict[str, str], query: dict[str, list[str]], _b: dict[str, Any]) -> None:
            want_deep = (query.get("deep") or ["1"])[0] != "0"
            deep_locked = False
            if want_deep and edition.ENFORCE_PRO_LICENSE and not edition.enabled("security_watch_deep", data_dir=self.store.root):
                if (query.get("require_deep") or ["0"])[0] == "1":
                    edition.require("security_watch_deep", data_dir=self.store.root)
                want_deep = False
                deep_locked = True
            res = scan_intrusion_risks(self.store, deep_checks=want_deep, save_baseline=True)
            res["deep_pro_locked"] = deep_locked
            h._json(200, res)

        @r.get("/api/security/history")
        def _get_security_history(h: Any, _params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            h._json(200, list_security_history(self.store))

        @r.post("/api/security/open-setting")
        def _post_security_open_setting(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            h._json(200, open_macos_setting(str(body.get("target") or "")))

        @r.get("/api/connectors/imap/providers")
        def _get_imap_providers(h: Any, _params: dict[str, str], query: dict[str, list[str]], _b: dict[str, Any]) -> None:
            email_hint = (query.get("email") or [""])[0]
            h._json(
                200,
                {
                    "ok": True,
                    "providers": IMAP_PROVIDERS,
                    "detected": detect_imap_provider(email_hint) if email_hint else None,
                },
            )

        @r.post("/api/connectors/imap/test")
        def _post_imap_test(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            edition.require("imap_mail", data_dir=self.store.root)
            res = test_imap_connection(
                str(body.get("email") or ""),
                str(body.get("app_password") or ""),
                host=str(body.get("host") or ""),
                port=int(body.get("port") or 993),
            )
            h._json(200, res)

        @r.post("/api/connectors/imap/connect")
        def _post_imap_connect(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            edition.require("imap_mail", data_dir=self.store.root)
            email_addr = str(body.get("email") or "").strip()
            app_password = str(body.get("app_password") or "")
            if "@" not in email_addr or not app_password:
                raise AppError("Email address and App Password are required", 400, "invalid_imap_credentials")
            preset = detect_imap_provider(email_addr)
            host = str(body.get("host") or preset["host"]).strip()
            port = int(body.get("port") or preset["port"] or 993)
            folders = [str(f).strip() for f in (body.get("folders") or ["INBOX"]) if str(f).strip()] or ["INBOX"]
            if body.get("verify", True):
                test_imap_connection(email_addr, app_password, host=host, port=port)
            ref = keychain.make_ref("imap", email_addr)
            keychain.store_secret(ref, app_password)
            default_col = self.store.ensure_default_collection()
            watcher = self.store.create_watcher(
                {
                    "name": str(body.get("name") or f"IMAP · {email_addr}")[:80],
                    "adapter": "imap_mail",
                    "source": email_addr,
                    "collection_id": str(body.get("collection_id") or default_col["id"]),
                    "schedule_type": "interval",
                    "interval_minutes": 30,
                    "enabled": True,
                    "config": {
                        "email": email_addr,
                        "host": host,
                        "port": port,
                        "folders": folders[:10],
                        "credential_ref": ref,
                    },
                }
            )
            run_res = None
            if body.get("run_now", False):
                run_res = self.collector.run_watcher(watcher["id"])
            h._json(200, {"ok": True, "watcher": watcher, "credential_ref": ref, "run": run_res})

        @r.post("/api/connectors/feishu/test")
        def _post_feishu_test(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            edition.require("feishu_connector", data_dir=self.store.root)
            res = test_feishu_connection(
                str(body.get("region") or "feishu"),
                str(body.get("app_id") or ""),
                str(body.get("app_secret") or ""),
            )
            h._json(200, res)

        @r.post("/api/connectors/feishu/connect")
        def _post_feishu_connect(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            edition.require("feishu_connector", data_dir=self.store.root)
            region = str(body.get("region") or "feishu").strip().lower()
            app_id = str(body.get("app_id") or "").strip()
            app_secret = str(body.get("app_secret") or "")
            if not app_id or not app_secret:
                raise AppError("Feishu/Lark App ID and App Secret are required", 400, "invalid_feishu_credentials")
            if body.get("verify", True):
                test_feishu_connection(region, app_id, app_secret)
            ref = keychain.make_ref("feishu", f"{region}_{app_id}")
            keychain.store_secret(ref, app_secret)
            default_col = self.store.ensure_default_collection()
            space_ids = [str(s).strip() for s in (body.get("space_ids") or []) if str(s).strip()]
            watcher = self.store.create_watcher(
                {
                    "name": str(body.get("name") or f"{'Lark' if region == 'lark' else 'Feishu'} · {app_id[:12]}")[:80],
                    "adapter": "feishu",
                    "source": app_id,
                    "collection_id": str(body.get("collection_id") or default_col["id"]),
                    "schedule_type": "interval",
                    "interval_minutes": 60,
                    "enabled": True,
                    "config": {
                        "region": region,
                        "app_id": app_id,
                        "space_ids": space_ids[:10],
                        "credential_ref": ref,
                    },
                }
            )
            run_res = None
            if body.get("run_now", False):
                run_res = self.collector.run_watcher(watcher["id"])
            h._json(200, {"ok": True, "watcher": watcher, "credential_ref": ref, "run": run_res})

        @r.get("/api/oauth/providers")
        def _get_oauth_providers(h: Any, _params: dict[str, str], _q: dict[str, list[str]], _b: dict[str, Any]) -> None:
            bound_port = h.server.server_address[1]
            h._json(
                200,
                {
                    "ok": True,
                    "redirect_uri": f"http://127.0.0.1:{bound_port}/api/oauth/callback",
                    "providers": [
                        {
                            "id": p["id"],
                            "name": p["name"],
                            "name_zh": p["name_zh"],
                            "scope": p["scope"],
                            "adapter": p["adapter"],
                        }
                        for p in OAUTH_PROVIDERS.values()
                    ],
                },
            )

        @r.post("/api/oauth/start")
        def _post_oauth_start(h: Any, _params: dict[str, str], _q: dict[str, list[str]], body: dict[str, Any]) -> None:
            edition.require("oauth_mail", data_dir=self.store.root)
            bound_port = h.server.server_address[1]
            redirect_uri = f"http://127.0.0.1:{bound_port}/api/oauth/callback"
            res = self.oauth.start_flow(
                str(body.get("provider_id") or ""),
                str(body.get("client_id") or ""),
                redirect_uri,
                account_label=str(body.get("account_label") or ""),
                collection_id=str(body.get("collection_id") or ""),
            )
            h._json(200, res)

        @r.get("/api/oauth/callback")
        def _get_oauth_callback(h: Any, _params: dict[str, str], query: dict[str, list[str]], _b: dict[str, Any]) -> None:
            err = (query.get("error") or [""])[0]
            if err:
                h._json(400, {"ok": False, "error": f"OAuth authorization declined: {err}"})
                return
            state_val = (query.get("state") or [""])[0]
            code_val = (query.get("code") or [""])[0]
            done = self.oauth.complete_flow(state_val, code_val)
            default_col = self.store.ensure_default_collection()
            col_id = done.get("collection_id") or default_col["id"]
            if done["adapter"] == "oauth_mail":
                watcher = self.store.create_watcher(
                    {
                        "name": f"OAuth · {done['account_label']}"[:80],
                        "adapter": "oauth_mail",
                        "source": done["account_label"],
                        "collection_id": col_id,
                        "schedule_type": "interval",
                        "interval_minutes": 30,
                        "enabled": True,
                        "config": {
                            "provider_id": done["provider_id"],
                            "client_id": done["client_id"],
                            "credential_ref": done["credential_ref"],
                        },
                    }
                )
            else:
                region = "lark" if done["provider_id"].startswith("lark") else "feishu"
                watcher = self.store.create_watcher(
                    {
                        "name": f"OAuth · {done['account_label']}"[:80],
                        "adapter": "feishu",
                        "source": done["client_id"],
                        "collection_id": col_id,
                        "schedule_type": "interval",
                        "interval_minutes": 60,
                        "enabled": True,
                        "config": {
                            "region": region,
                            "app_id": done["client_id"],
                            "credential_ref": done["credential_ref"],
                        },
                    }
                )
            if (query.get("format") or [""])[0] == "json":
                h._json(200, {"ok": True, "watcher": watcher, "credential_ref": done["credential_ref"]})
                return
            html_body = (
                "<!doctype html><html><head><meta charset='utf-8'><title>DingWatch Connected</title></head>"
                "<body><h2>Connected Successfully</h2>"
                "<p>Your read-only OAuth token has been saved securely in macOS Keychain. You can close this tab and return to DingWatch.</p>"
                "<p><a href='/'>Return to DingWatch</a></p></body></html>"
            ).encode("utf-8")
            h.send_response(200)
            h._send_security_headers("text/html; charset=utf-8")
            h.send_header("Content-Length", str(len(html_body)))
            h.end_headers()
            h.wfile.write(html_body)


        return r

    def ensure_default_collection(self) -> None:
        self.store.ensure_default_collection()

    def run_due(self) -> None:
        for watcher_id in self.store.due_watchers():
            if self.stop_event.is_set():
                break
            try:
                self.collector.run_watcher(watcher_id)
            except AppError:
                continue
        for policy in self.store.due_backup_policies():
            if self.stop_event.is_set():
                break
            try:
                self.backup.run_backup(policy["collection_id"], policy["target"])
            except AppError:
                continue

    def _scheduler_loop(self) -> None:
        # Run first due check asynchronously inside background thread so startup never blocks HTTP health
        try:
            self.run_due()
        except Exception as exc:  # noqa: BLE001 — scheduler must survive unexpected adapter faults
            logger.warning("Initial scheduler tick failed: %s", exc)
        while not self.stop_event.wait(15):
            try:
                self.run_due()
            except Exception as exc:  # noqa: BLE001 — scheduler must survive unexpected adapter faults
                logger.warning("Scheduler tick failed: %s", exc)

    def start_scheduler(self) -> None:
        if self.ocr_worker is not None:
            self.ocr_worker.start()
        self.scheduler_thread = threading.Thread(target=self._scheduler_loop, name="dingwatch-scheduler", daemon=True)
        self.scheduler_thread.start()

    def stop_scheduler(self) -> None:
        self.stop_event.set()
        if self.ocr_worker is not None:
            self.ocr_worker.stop(timeout=3.0)
        if self.scheduler_thread:
            self.scheduler_thread.join(timeout=20)


class DingWatchHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc_type, _exc_val, _tb = sys.exc_info()
        if exc_type in (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError):
            return
        super().handle_error(request, client_address)


class SingleInstance:
    """Exclusive flock + runtime state file guard preventing duplicate server instances."""

    def __init__(self, root: str) -> None:
        self.root = root
        self.lock_path = os.path.join(root, ".server.lock")
        self.pid_path = os.path.join(root, "server.pid")
        self.state_path = os.path.join(root, "server.json")
        self.handle = open(self.lock_path, "a+")
        os.chmod(self.lock_path, 0o600)
        try:
            fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.handle.close()
            raise AppError(f"{APP_NAME} background service is already running", 409, "already_running")
        self.handle.seek(0)
        self.handle.truncate()
        self.handle.write(str(os.getpid()))
        self.handle.flush()
        atomic_json(self.pid_path, {"pid": os.getpid(), "started_at": now_iso()})

    def record_port(self, port: int) -> None:
        atomic_json(
            self.state_path,
            {
                "pid": os.getpid(),
                "port": int(port),
                "url": f"http://127.0.0.1:{int(port)}",
                "service": APP_NAME,
                "version": __version__,
                "started_at": now_iso(),
            },
        )

    def close(self) -> None:
        for path in (self.pid_path, self.state_path):
            try:
                with open(path, encoding="utf-8") as handle:
                    value = json.load(handle)
                if value.get("pid") == os.getpid():
                    os.unlink(path)
            except (OSError, ValueError):
                pass
        fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        self.handle.close()


def _export_items_markdown(items: list[dict[str, Any]]) -> bytes:
    lines = [f"# {APP_NAME} Export", f"> Exported at: {now_iso()} | Items: {len(items)}", ""]
    for item in items:
        star = " ★" if item.get("starred") else ""
        tags = ", ".join(item.get("tags") or [])
        lines.append(f"## {item.get('title', 'Untitled')}{star}")
        lines.append(
            f"- **Collection**: {item.get('collection_name', '')} | **Source**: {item.get('adapter', '')} / {item.get('channel', '')}"
        )
        lines.append(
            f"- **Time**: {item.get('occurred_at') or item.get('collected_at', '')} | **Author**: {item.get('author') or '-'} | **Tags**: {tags or '-'}"
        )
        if item.get("user_note"):
            lines.append(f"- **Note**: {item['user_note']}")
        body = (item.get("content_text") or item.get("summary") or "").strip()
        if body:
            lines.append("")
            lines.append(body)
        lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines).encode("utf-8")


def _csv_safe_cell(val: Any) -> str:
    s = str(val if val is not None else "")
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _export_items_csv(items: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["id", "occurred_at", "collection", "adapter", "kind", "channel", "author", "title", "tags", "starred", "note", "summary"]
    )
    for it in items:
        writer.writerow(
            [
                _csv_safe_cell(it.get("id", "")),
                _csv_safe_cell(it.get("occurred_at") or it.get("collected_at", "")),
                _csv_safe_cell(it.get("collection_name", "")),
                _csv_safe_cell(it.get("adapter", "")),
                _csv_safe_cell(it.get("item_kind", "")),
                _csv_safe_cell(it.get("channel", "")),
                _csv_safe_cell(it.get("author", "")),
                _csv_safe_cell(it.get("title", "")),
                _csv_safe_cell(",".join(it.get("tags") or [])),
                "1" if it.get("starred") else "0",
                _csv_safe_cell(it.get("user_note", "")),
                _csv_safe_cell(it.get("summary", "")),
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


def make_handler(app: DingWatchApp):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"{APP_NAME}/{__version__}"
        protocol_version = "HTTP/1.1"

        def log_message(self, format_string: str, *args: Any) -> None:
            path = urllib.parse.urlsplit(self.path).path
            if path in QUIET_LOG_PATHS and self.command == "GET":
                return
            line = f"{now_iso()} {self.command} {path}\n"
            log_file = os.path.join(app.store.logs_dir, "server.log")
            try:
                with _LOG_LOCK:
                    if os.path.isfile(log_file) and os.path.getsize(log_file) >= MAX_LOG_BYTES:
                        rotated = log_file + ".1"
                        os.replace(log_file, rotated)
                    with open(log_file, "a", encoding="utf-8") as handle:
                        handle.write(line)
                    os.chmod(log_file, 0o600)
            except OSError:
                pass

        def _send_bytes(
            self,
            status: int,
            data: bytes,
            content_type: str = "application/json; charset=utf-8",
            download: str | None = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            )
            if download:
                self.send_header("Content-Disposition", f'attachment; filename="{download}"')
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def _json(self, status: int, value: Any, download: str | None = None) -> None:
            self._send_bytes(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), download=download)

        def _error(self, exc: Exception) -> None:
            if isinstance(exc, edition.EditionError):
                self._json(
                    402,
                    {"ok": False, "error": exc.message, "code": "pro_license_required", "feature": exc.feature},
                )
            elif isinstance(exc, AppError):
                self._json(exc.status, {"ok": False, "error": exc.message, "code": exc.code})
            else:
                self._json(500, {"ok": False, "error": f"Internal error: {type(exc).__name__}", "code": "internal_error"})

        def _host_valid(self) -> bool:
            port = self.server.server_address[1]
            allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
            return (self.headers.get("Host") or "").lower() in allowed

        def _write_allowed(self) -> None:
            if not self._host_valid():
                raise AppError("Localhost access only", 403, "host_rejected")
            port = self.server.server_address[1]
            allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
            origin = self.headers.get("Origin")
            if origin and origin.rstrip("/") not in allowed_origins:
                raise AppError("Cross-origin write rejected", 403, "origin_rejected")
            fetch_site = self.headers.get("Sec-Fetch-Site")
            if fetch_site and fetch_site not in ("same-origin", "none"):
                raise AppError("Cross-site write rejected", 403, "origin_rejected")
            supplied = self.headers.get("X-DingWatch-Token", "")
            if not hmac.compare_digest(supplied, app.csrf_token):
                raise AppError("Session token mismatch; please refresh", 403, "csrf_rejected")
            if self.command != "DELETE":
                content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if content_type != "application/json":
                    raise AppError("Write endpoints require application/json", 415, "content_type_rejected")

        def _body(self, max_bytes: int = MAX_BODY_BYTES) -> dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise AppError("Invalid Content-Length")
            if length < 0 or length > max_bytes:
                raise AppError(f"Request body exceeds {max_bytes // (1024 * 1024)} MiB limit", 413, "body_too_large")
            raw = self.rfile.read(length)
            if not raw:
                return {}
            try:
                value = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeError):
                raise AppError("Invalid JSON request body")
            if not isinstance(value, dict):
                raise AppError("JSON request body must be an object")
            return value

        def _query(self) -> dict[str, list[str]]:
            return urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True)

        @staticmethod
        def _param(query: dict[str, list[str]], name: str, default: str = "") -> str:
            values = query.get(name)
            return values[0] if values else default

        @staticmethod
        def _int_param(query: dict[str, list[str]], name: str, default: int, minimum: int, maximum: int) -> int:
            raw = Handler._param(query, name, "")
            if not raw:
                return default
            try:
                val = int(raw)
            except ValueError:
                raise AppError(f"Invalid integer parameter: {name}", 400, "invalid_param")
            return max(minimum, min(val, maximum))

        def _static(self, path: str) -> None:
            names = {
                "/": "index.html",
                "/index.html": "index.html",
                "/app.js": "app.js",
                "/styles.css": "styles.css",
                "/icon.svg": "icon.svg",
            }
            name = names.get(path)
            if not name:
                raise AppError("Page not found", 404, "not_found")
            file_path = os.path.join(app.web_root, name)
            if not os.path.isfile(file_path) or os.path.islink(file_path):
                raise AppError("Static asset missing", 404, "not_found")
            with open(file_path, "rb") as handle:
                data = handle.read(4 * 1024 * 1024 + 1)
            if len(data) > 4 * 1024 * 1024:
                raise AppError("Static asset too large", 413, "not_found")
            content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type in ("application/javascript", "image/svg+xml"):
                content_type += "; charset=utf-8"
            self._send_bytes(200, data, content_type)

        def _dispatch_router(self, method: str, path: str, query: dict[str, list[str]], body: dict[str, Any]) -> bool:
            match = app.router.resolve(method, path)
            if match is None:
                return False
            if match.handler is None:
                self.send_response(405)
                self.send_header("Allow", ", ".join(match.allowed_methods))
                payload = json.dumps({"ok": False, "error": "Method not allowed", "code": "method_not_allowed"}).encode("utf-8")
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(payload)
                return True
            match.handler(self, match.params, query, body)
            return True

        def _route_get(self, path: str, query: dict[str, list[str]]) -> None:
            if self._dispatch_router("GET", path, query, {}):
                return
            if path == "/api/health":
                return self._json(
                    200,
                    {"ok": True, "service": APP_NAME, "version": __version__, "pid": os.getpid(), "time": now_iso()},
                )
            if path == "/api/session":
                return self._json(200, {"ok": True, "csrf_token": app.csrf_token})
            if path == "/api/overview":
                return self._json(200, dict(app.store.overview(), ok=True))
            if path == "/api/adapters":
                return self._json(200, {"ok": True, "items": app.collector.list_adapters()})
            if path == "/api/collections":
                return self._json(200, {"ok": True, "items": app.store.list_collections()})
            if path == "/api/watchers":
                return self._json(200, {"ok": True, "items": app.store.list_watchers(self._param(query, "adapter"))})
            if path == "/api/items":
                starred_raw = self._param(query, "starred")
                archived_raw = self._param(query, "archived", "0")
                limit_val = self._int_param(query, "limit", 100, 1, 2000)
                offset_val = self._int_param(query, "offset", 0, 0, 100000)
                filters = dict(
                    collection_id=self._param(query, "collection_id"),
                    watcher_id=self._param(query, "watcher_id"),
                    adapter=self._param(query, "adapter"),
                    item_kind=self._param(query, "item_kind"),
                    channel=self._param(query, "channel"),
                    tag=self._param(query, "tag"),
                    query=self._param(query, "query"),
                    starred=(starred_raw == "1") if starred_raw in ("0", "1") else None,
                    archived=(archived_raw == "1") if archived_raw in ("0", "1") else None,
                    since=self._param(query, "since"),
                )
                items = app.store.list_items(
                    **filters,
                    include_content=self._param(query, "include_content") == "1",
                    limit=limit_val,
                    offset=offset_val,
                )
                total_count = app.store.count_items(**filters)
                return self._json(
                    200,
                    {"ok": True, "items": items, "total_count": total_count, "offset": offset_val, "limit": limit_val},
                )
            if path == "/api/preferences":
                return self._json(200, {"ok": True, "preferences": app.store.get_preferences()})
            if path == "/api/items/export":
                fetch_site = self.headers.get("Sec-Fetch-Site")
                if fetch_site and fetch_site not in ("same-origin", "none"):
                    raise AppError("Cross-site export rejected", 403, "origin_rejected")
                fmt = self._param(query, "format", "json").lower()
                starred_raw = self._param(query, "starred")
                archived_raw = self._param(query, "archived", "")
                items = app.store.list_items(
                    collection_id=self._param(query, "collection_id"),
                    adapter=self._param(query, "adapter"),
                    item_kind=self._param(query, "item_kind"),
                    channel=self._param(query, "channel"),
                    tag=self._param(query, "tag"),
                    query=self._param(query, "query"),
                    since=self._param(query, "since"),
                    starred=(starred_raw == "1") if starred_raw in ("0", "1") else None,
                    archived=(archived_raw == "1") if archived_raw in ("0", "1") else False,
                    include_content=True,
                    limit=2000,
                )
                if fmt == "md":
                    return self._send_bytes(
                        200, _export_items_markdown(items), "text/markdown; charset=utf-8", "dingwatch-export.md"
                    )
                if fmt == "csv":
                    return self._send_bytes(
                        200, _export_items_csv(items), "text/csv; charset=utf-8", "dingwatch-export.csv"
                    )
                return self._json(200, {"exported_at": now_iso(), "items": items}, "dingwatch-export.json")
            if path == "/api/runs":
                return self._json(200, {"ok": True, "items": app.store.list_runs()})
            if path == "/api/backups":
                return self._json(200, {"ok": True, "items": app.store.list_backups()})
            if path == "/api/storage/gc-preview":
                return self._json(200, dict(app.store.preview_orphan_blobs(), ok=True))
            if path == "/api/settings":
                watchers = app.store.list_watchers()
                prefs = app.store.get_preferences()
                im_info: dict[str, Any] = {
                    "im_policies": [],
                    "direct_chats_enabled": False,
                    "native_zero_copy": False,
                    "privacy_principles": [],
                }
                db_bytes = 0
                for suffix in ("", "-wal", "-shm"):
                    p = app.store.db_path + suffix
                    if os.path.isfile(p):
                        try:
                            db_bytes += os.path.getsize(p)
                        except OSError:
                            pass
                def _dir_size(root_p: str) -> int:
                    total = 0
                    if not os.path.isdir(root_p):
                        return 0
                    for dp, _dn, fns in os.walk(root_p):
                        for fn in fns:
                            try:
                                total += os.path.getsize(os.path.join(dp, fn))
                            except OSError:
                                pass
                    return total
                dl_dir = os.path.join(app.store.root, "downloads")
                principles = [
                    "100% local-first: binds strictly to 127.0.0.1 with zero telemetry or cloud sync.",
                    *im_info["privacy_principles"],
                    "Protected credential directories (.ssh, .aws, .env, *.pem, *.key) are blocked from local_dir ingestion.",
                    "HTTP snapshots block private/link-local SSRF targets and URLs with embedded credentials.",
                ]
                return self._json(
                    200,
                    {
                        "ok": True,
                        "app": APP_NAME,
                        "version": __version__,
                        "edition": edition.describe(app.store.root),
                        "bind": f"127.0.0.1:{app.port}",
                        "data_root": app.store.root,
                        "objects_dir": app.store.objects_dir,
                        "backups_dir": app.store.backups_dir,
                        "downloads_dir": dl_dir,
                        "storage_breakdown": {
                            "db_bytes": db_bytes,
                            "objects_bytes": _dir_size(app.store.objects_dir),
                            "downloads_bytes": _dir_size(dl_dir),
                            "backups_bytes": _dir_size(app.store.backups_dir),
                        },
                        "watchers_summary": {
                            "total": len(watchers),
                            "enabled": sum(1 for w in watchers if w.get("enabled")),
                            "im_policies": im_info["im_policies"],
                            "direct_chats_enabled": im_info["direct_chats_enabled"],
                        },
                        "disk": disk_info(app.store.root),
                        "ocr_available": bool(find_ocr_binary(app.store) or (sys.platform == "darwin" and shutil.which("swiftc"))),
                        "ocr_queue": app.ocr_worker.stats() if app.ocr_worker is not None else {"enabled": False},
                        "native_zero_copy": im_info["native_zero_copy"],
                        "llm_configured": bool(prefs.get("llm_endpoint") and prefs.get("llm_model")),
                        "offload_configured": bool(prefs.get("offload_host") and prefs.get("offload_path")),
                        "thresholds": {"warning": 80, "limited": 90, "critical": 95},
                        "privacy_principles": principles,
                    },
                )
            parts = [part for part in path.split("/") if part]
            if len(parts) == 3 and parts[:2] == ["api", "items"]:
                item = app.store.get_item(parts[2])
                if not item:
                    raise AppError("Item not found", 404, "not_found")
                ext = os.path.splitext((item.get("relative_path") or item.get("title") or "").lower())[1]
                has_obj = bool(item.get("object_path"))
                extra_meta = item.get("extra") if isinstance(item.get("extra"), dict) else {}
                has_src_file = bool(extra_meta.get("index_only") and extra_meta.get("source_path") and os.path.isfile(str(extra_meta.get("source_path"))))
                has_dl = has_obj or has_src_file
                is_img_ext = is_image_filename(item.get("relative_path") or item.get("title") or "") and ext in SAFE_BLOB_MIME
                item["is_image"] = bool(has_dl and is_img_ext)
                item["ocr_supported"] = bool(has_obj and (is_image_filename(item.get("relative_path") or item.get("title") or "") or ext == ".pdf"))
                item["has_attachment"] = has_dl
                item["attachment_name"] = os.path.basename(item.get("relative_path") or item.get("title") or "") if has_dl else ""
                prefs = app.store.get_preferences()
                offload_ready = bool(prefs.get("offload_host") and prefs.get("offload_path"))
                if has_obj:
                    obj_full = os.path.realpath(os.path.join(app.store.root, item["object_path"]))
                    if path_within(obj_full, app.store.objects_dir) and os.path.isfile(obj_full):
                        item["media_status"] = {"state": "local", "label": "Cached locally — click to preview"}
                    elif offload_ready:
                        item["media_status"] = {"state": "remote_vault", "label": f"Archived in remote vault ({prefs.get('offload_host')}) — fetched on demand"}
                    else:
                        item["media_status"] = {"state": "missing", "label": "Local cache missing and no remote vault configured"}
                elif has_src_file:
                    item["media_status"] = {"state": "local", "label": "Linked directly to local source file"}
                else:
                    msg_kind = str(extra_meta.get("msg_kind") or "").lower()
                    is_image_msg = msg_kind == "image" or "[image]" in str(item.get("title") or "").lower()
                    if is_image_msg:
                        reason = "Attachment file was not archived locally."
                        item["media_status"] = {"state": "not_archived", "label": reason}
                    else:
                        item["media_status"] = {"state": "none", "label": ""}
                return self._json(200, {"ok": True, "item": item})
            if len(parts) == 4 and parts[:2] == ["api", "items"] and parts[3] == "download":
                fetch_site = self.headers.get("Sec-Fetch-Site")
                if fetch_site and fetch_site not in ("same-origin", "none"):
                    raise AppError("Cross-site download rejected", 403, "origin_rejected")
                item = app.store.get_item(parts[2])
                if not item:
                    raise AppError("Attachment not found", 404, "not_found")
                full = ""
                if item.get("object_path"):
                    full = os.path.realpath(os.path.join(app.store.root, item["object_path"]))
                    if not path_within(full, app.store.objects_dir):
                        raise AppError("Attachment missing", 404, "not_found")
                    if not os.path.isfile(full):
                        fetched = None
                        if not fetched or not os.path.isfile(fetched):
                            raise AppError("Attachment offloaded and remote vault is unreachable", 404, "not_found")
                        full = fetched
                else:
                    extra_meta = item.get("extra") if isinstance(item.get("extra"), dict) else {}
                    src_raw = str(extra_meta.get("source_path") or "").strip()
                    w = app.store.get_watcher(item["watcher_id"]) if src_raw else None
                    if (
                        src_raw
                        and w
                        and w.get("adapter") == "local_dir"
                        and not os.path.islink(src_raw)
                        and os.path.isfile(src_raw)
                    ):
                        real_root = os.path.realpath(os.path.expanduser(str(w.get("source") or "")))
                        real_src = os.path.realpath(src_raw)
                        if real_root and path_within(real_src, real_root):
                            full = real_src
                if not full or not os.path.isfile(full):
                    raise AppError("Attachment not found", 404, "not_found")
                max_dl = 50 * 1024 * 1024
                size = os.path.getsize(full)
                if size > max_dl:
                    raise AppError("Attachment exceeds 50 MiB web download limit", 413, "blob_too_large")
                raw_name = os.path.basename(item.get("relative_path") or item.get("title") or "attachment.bin")
                ascii_name = __import__("re").sub(r"[^A-Za-z0-9._-]", "_", raw_name)[:120] or "attachment.bin"
                utf8_name = urllib.parse.quote(raw_name[:180], safe="")
                with open(full, "rb") as fh:
                    blob = fh.read(max_dl + 1)
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(blob)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
                self.send_header("Content-Disposition", f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{utf8_name}')
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(blob)
                return
            if len(parts) == 4 and parts[:2] == ["api", "items"] and parts[3] == "related":
                lim = self._int_param(query, "limit", 6, 1, 20)
                return self._json(200, {"ok": True, "items": app.store.find_related_items(parts[2], limit=lim)})
            if len(parts) == 4 and parts[:2] == ["api", "items"] and parts[3] == "context":
                anchor = app.store.get_item(parts[2])
                if not anchor:
                    raise AppError("Item not found", 404, "not_found")
                before = self._int_param(query, "before", 12, 0, 80)
                after = self._int_param(query, "after", 12, 0, 80)
                max_min = self._int_param(query, "max_minutes", 0, 0, 10080)
                ctx_list = app.store.get_channel_context(
                    anchor["watcher_id"],
                    anchor.get("channel") or "",
                    anchor.get("occurred_at") or anchor.get("collected_at") or "",
                    before=before,
                    after=after,
                    max_minutes=max_min,
                )
                if not any(m["id"] == anchor["id"] for m in ctx_list):
                    ctx_list = [anchor]
                enriched = []
                for m in ctx_list:
                    ext = os.path.splitext((m.get("relative_path") or m.get("title") or "").lower())[1]
                    has_obj = bool(m.get("object_path"))
                    m_out = dict(m)
                    m_out["is_anchor"] = m["id"] == anchor["id"]
                    m_out["is_image"] = bool(has_obj and is_image_filename(m.get("relative_path") or m.get("title") or "") and ext in SAFE_BLOB_MIME)
                    m_out["has_attachment"] = has_obj
                    m_out["attachment_name"] = os.path.basename(m.get("relative_path") or m.get("title") or "") if has_obj else ""
                    enriched.append(m_out)
                anc_idx = next((i for i, m in enumerate(enriched) if m["is_anchor"]), 0)
                return self._json(
                    200,
                    {
                        "ok": True,
                        "anchor": enriched[anc_idx],
                        "channel": anchor.get("channel") or "",
                        "adapter": anchor.get("adapter") or "",
                        "before": before,
                        "after": after,
                        "has_more_before": anc_idx >= before and before > 0,
                        "has_more_after": (len(enriched) - 1 - anc_idx) >= after and after > 0,
                        "messages": enriched,
                    },
                )
            if len(parts) == 4 and parts[:2] == ["api", "items"] and parts[3] == "blob":
                item = app.store.get_item(parts[2])
                if not item:
                    raise AppError("Attachment not found", 404, "not_found")
                full = ""
                if item.get("object_path"):
                    full = os.path.realpath(os.path.join(app.store.root, item["object_path"]))
                    if not path_within(full, app.store.objects_dir):
                        raise AppError("Attachment missing", 404, "not_found")
                    if not os.path.isfile(full):
                        fetched = None
                        if not fetched or not os.path.isfile(fetched):
                            raise AppError("Attachment offloaded and remote vault is unreachable", 404, "not_found")
                        full = fetched
                else:
                    extra_meta = item.get("extra") if isinstance(item.get("extra"), dict) else {}
                    src_raw = str(extra_meta.get("source_path") or "").strip()
                    w = app.store.get_watcher(item["watcher_id"]) if src_raw else None
                    if src_raw and w and w.get("adapter") == "local_dir" and not os.path.islink(src_raw) and os.path.isfile(src_raw):
                        real_root = os.path.realpath(os.path.expanduser(str(w.get("source") or "")))
                        real_src = os.path.realpath(src_raw)
                        if real_root and path_within(real_src, real_root):
                            full = real_src
                if not full or not os.path.isfile(full):
                    raise AppError("Attachment not found", 404, "not_found")
                ext = os.path.splitext((item.get("relative_path") or item.get("title") or "").lower())[1]
                mime = SAFE_BLOB_MIME.get(ext)
                if not mime:
                    raise AppError("Preview not enabled for this file type", 415, "unsupported_preview")
                size = os.path.getsize(full)
                if size > MAX_BLOB_BYTES:
                    raise AppError("Attachment too large for inline preview", 413, "blob_too_large")
                with open(full, "rb") as fh:
                    blob = fh.read(MAX_BLOB_BYTES + 1)
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(blob)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'none'; img-src 'self'; sandbox")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(blob)
                return
            if path.startswith("/api/"):
                raise AppError("Endpoint not found", 404, "not_found")
            self._static(path)

        def _route_write(self, method: str, path: str) -> None:
            max_b = MAX_UPLOAD_BODY_BYTES if (method == "POST" and path == "/api/items/upload") else MAX_BODY_BYTES
            body = self._body(max_bytes=max_b) if method in ("POST", "PATCH", "PUT") else {}
            if self._dispatch_router(method, path, self._query(), body):
                return
            if method == "PUT":
                raise AppError("Method not allowed", 405, "method_not_allowed")
            if method == "POST" and path == "/api/collections":
                return self._json(201, {"ok": True, "item": app.store.create_collection(body)})
            if method == "POST" and path == "/api/watchers":
                return self._json(201, {"ok": True, "item": app.store.create_watcher(body)})
            if method == "POST" and path == "/api/watchers/test":
                return self._json(200, dict(app.collector.test_source(body), ok=True))
            if method == "POST" and path == "/api/watchers/run-all":
                enabled_ws = [w for w in app.store.list_watchers() if w["enabled"] and w["source"] != "manual:note"]
                runs = []
                for w in enabled_ws:
                    try:
                        runs.append(app.collector.run_watcher(w["id"]))
                    except AppError as exc:
                        runs.append({"watcher_id": w["id"], "status": "failed", "error": exc.message, "stats": {}})
                added = sum(int((r.get("stats") or {}).get("added") or 0) for r in runs)
                return self._json(200, {"ok": True, "ran": len(runs), "added": added, "runs": runs})
            if method == "POST" and path == "/api/backups":
                passphrase = body.get("passphrase")
                if passphrase:
                    raise AppError("Encrypted .dwbak archives require DingWatch Pro", 402, "pro_license_required")
                res = app.backup.run_backup(
                    body.get("collection_id", "all"),
                    body.get("target"),
                    bool(body.get("confirm_large")),
                    passphrase=passphrase,
                )
                return self._json(200, dict(res, ok=True))
            if method == "POST" and path == "/api/storage/gc":
                res = app.store.gc_orphan_blobs(confirm=bool(body.get("confirm")))
                return self._json(200, dict(res, ok=True))
            if method == "POST" and path == "/api/backup-policies":
                return self._json(200, {"ok": True, "item": app.store.save_backup_policy(body)})
            if method == "POST" and path == "/api/items/note":
                return self._json(201, {"ok": True, "item": app.store.create_note_item(body)})
            if method == "POST" and path == "/api/items/upload":
                fname = os.path.basename(str(body.get("filename") or "").strip())
                if not fname or fname in (".", "..") or "\x00" in fname:
                    raise AppError("Valid filename is required", 400, "invalid_filename")
                b64 = str(body.get("content_base64") or "")
                if not b64:
                    raise AppError("content_base64 is required", 400, "empty_upload")
                try:
                    raw = base64.b64decode(b64, validate=True)
                except (ValueError, TypeError):
                    raise AppError("Invalid base64 file payload", 400, "invalid_base64")
                if len(raw) > MAX_UPLOAD_RAW_BYTES:
                    raise AppError("Uploaded file exceeds 16 MiB limit", 413, "size_limit")
                col_id = str(body.get("collection_id") or "").strip()
                if not col_id:
                    cols = app.store.list_collections()
                    if not cols:
                        raise AppError("No collection available", 404, "collection_missing")
                    col_id = cols[0]["id"]
                elif not app.store.get_collection(col_id):
                    raise AppError("Target collection does not exist", 404, "collection_missing")
                watcher = app.store.ensure_manual_watcher(col_id)
                object_path, digest, size = app.collector.objects.ingest_bytes(raw)
                full_obj = os.path.join(app.store.root, object_path)
                ext = os.path.splitext(fname.lower())[1]
                extra_tags = ["upload", "file"]
                content_text = ""
                if ext in OFFICE_EXTS:
                    content_text = extract_office_text(full_obj, fname)
                    extra_tags.append("office")
                elif ext == ".pdf":
                    content_text = extract_pdf_text(full_obj, store=app.store)
                    extra_tags.append("pdf")
                elif is_image_filename(fname):
                    if body.get("enable_ocr", True):
                        try:
                            content_text = extract_image_text(full_obj, store=app.store)
                            if content_text:
                                extra_tags.append("ocr")
                        except AppError:
                            content_text = ""
                elif size <= 4 * 1024 * 1024:
                    content_text = _decode_text_smart(raw[:128 * 1024], fname)
                user_tags = body.get("tags") if isinstance(body.get("tags"), list) else []
                tags = classify_tags(watcher, fname, "Quick Upload", content_text[:500], extra_tags=[*extra_tags, *user_tags])
                rec = app.store.record_item(
                    watcher,
                    f"upload:{digest[:16]}:{fname}",
                    fname,
                    item_kind="file",
                    channel="Quick Upload",
                    author="Me",
                    relative_path=fname,
                    content_text=content_text,
                    size=size,
                    sha256=digest,
                    object_path=object_path,
                    tags=tags,
                    extra={"uploaded": True},
                )
                return self._json(201, {"ok": True, "item": app.store.get_item(rec["id"]), "created": rec["created"]})
            if method == "POST" and path == "/api/items/bulk":
                res = app.store.bulk_curate_items(
                    body.get("item_ids") or [], str(body.get("action") or ""), body.get("value")
                )
                return self._json(200, dict(res, ok=True))
            if method == "PATCH" and path == "/api/preferences":
                return self._json(200, {"ok": True, "preferences": app.store.save_preferences(body)})
            if method == "POST" and path in (
                "/api/open-app",
            ):
                platform_name = str(body.get("platform") or "").strip().lower()
                app_map = {"mail": "Mail", "mail_emlx": "Mail"}
                target_app = app_map.get(platform_name)
                if not target_app:
                    raise AppError("Unsupported desktop app platform", 400, "invalid_platform")
                if sys.platform != "darwin":
                    return self._json(200, {"ok": False, "opened": False, "error": "Desktop app launch is macOS only"})
                import subprocess as _sp
                proc = _sp.run(["/usr/bin/open", "-a", target_app], capture_output=True, text=True, timeout=6, check=False)
                if proc.returncode != 0:
                    raise AppError(f"Unable to open {target_app}: {(proc.stderr or '').strip()[:160]}", 404, "app_not_found")
                return self._json(200, {"ok": True, "opened": True, "app": target_app})

            if path == "/api/updates/check" and method == "POST":
                try:
                    return self._json(200, _updater.check_for_updates(__version__))
                except Exception as exc:
                    raise AppError(str(exc), 502, "update_check_failed") from exc

            parts = [part for part in path.split("/") if part]
            if len(parts) == 3 and parts[:2] == ["api", "collections"] and method == "PATCH":
                return self._json(200, {"ok": True, "item": app.store.update_collection(parts[2], body)})
            if len(parts) == 3 and parts[:2] == ["api", "watchers"] and method == "PATCH":
                return self._json(200, {"ok": True, "item": app.store.update_watcher(parts[2], body)})
            if len(parts) == 3 and parts[:2] == ["api", "watchers"] and method == "DELETE":
                app.store.delete_watcher(parts[2])
                return self._json(200, {"ok": True, "deleted": parts[2]})
            if len(parts) == 4 and parts[:2] == ["api", "watchers"] and parts[3] == "run" and method == "POST":
                res = app.collector.run_watcher(parts[2], confirm_large=bool(body.get("confirm_large")))
                return self._json(200, dict(res, ok=True))
            if len(parts) == 3 and parts[:2] == ["api", "items"] and method == "PATCH":
                return self._json(200, {"ok": True, "item": app.store.curate_item(parts[2], body)})
            if len(parts) == 4 and parts[:2] == ["api", "items"] and parts[3] == "reveal" and method == "POST":
                if sys.platform != "darwin":
                    raise AppError("Reveal in Finder is macOS only", 400, "unsupported_os")
                item = app.store.get_item(parts[2])
                if not item:
                    raise AppError("Item not found", 404, "not_found")
                target = ""
                extra_meta = item.get("extra") if isinstance(item.get("extra"), dict) else {}
                dl_local = str(extra_meta.get("local_attachment_path") or "").strip()
                if dl_local and not os.path.islink(dl_local) and os.path.isfile(dl_local):
                    dl_real = os.path.realpath(dl_local)
                    if path_within(dl_real, app.store.root):
                        target = dl_real
                if not target and item.get("object_path"):
                    obj_full = os.path.realpath(os.path.join(app.store.root, item["object_path"]))
                    if path_within(obj_full, app.store.objects_dir):
                        if not os.path.isfile(obj_full):
                            fetched = None
                            if fetched and os.path.isfile(fetched):
                                target = fetched
                        else:
                            target = obj_full
                if not target:
                    src_raw = str(extra_meta.get("source_path") or "").strip()
                    w = app.store.get_watcher(item["watcher_id"]) if src_raw else None
                    if src_raw and w and w.get("adapter") == "local_dir" and not os.path.islink(src_raw) and os.path.isfile(src_raw):
                        real_root = os.path.realpath(os.path.expanduser(str(w.get("source") or "")))
                        real_src = os.path.realpath(src_raw)
                        if real_root and path_within(real_src, real_root):
                            target = real_src
                if not target or not os.path.isfile(target):
                    raise AppError("No local or offloaded attachment file available to reveal", 404, "not_found")
                import subprocess as _sp
                _sp.Popen(["/usr/bin/open", "-R", "--", target], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
                return self._json(200, {"ok": True, "revealed": True, "path": target})
            if len(parts) == 4 and parts[:2] == ["api", "items"] and parts[3] == "ocr" and method == "POST":
                res = ocr_stored_item(app.store, parts[2])
                return self._json(200, {"ok": True, "item": res["item"], "chars": res["chars"]})
            if len(parts) == 4 and parts[:2] == ["api", "backups"] and parts[3] == "verify" and method == "POST":
                return self._json(200, dict(app.backup.verify_backup(parts[2]), ok=True))
            if len(parts) == 4 and parts[:2] == ["api", "backups"] and parts[3] == "restore" and method == "POST":
                return self._json(
                    200,
                    dict(
                        app.backup.restore_backup(
                            parts[2],
                            body.get("target") or "",
                            bool(body.get("confirm_large")),
                            passphrase=body.get("passphrase"),
                        ),
                        ok=True,
                    ),
                )
            raise AppError("Endpoint not found", 404, "not_found")

        def do_GET(self) -> None:
            try:
                if not self._host_valid():
                    raise AppError("Localhost access only", 403, "host_rejected")
                parsed = urllib.parse.urlsplit(self.path)
                self._route_get(parsed.path, self._query())
            except Exception as exc:
                self._error(exc)

        def do_HEAD(self) -> None:
            self.do_GET()

        def _write(self, method: str) -> None:
            try:
                self._write_allowed()
                self._route_write(method, urllib.parse.urlsplit(self.path).path)
            except Exception as exc:
                self._error(exc)

        def do_POST(self) -> None:
            self._write("POST")

        def do_PATCH(self) -> None:
            self._write("PATCH")

        def do_DELETE(self) -> None:
            self._write("DELETE")

        def do_PUT(self) -> None:
            self._write("PUT")

        def do_OPTIONS(self) -> None:
            self._json(405, {"ok": False, "error": "Method not allowed", "code": "method_not_allowed"})

    return Handler


def build_server(data_root: str, web_root: str, port: int, *, auto_port: bool = False) -> DingWatchHTTPServer:
    probe = DingWatchApp(data_root, web_root, port)
    probe.ensure_default_collection()
    instance = SingleInstance(probe.store.root)
    candidates = [port]
    if auto_port and port > 0:
        candidates = [p for p in range(port, min(65536, port + PORT_FALLBACK_SPAN + 1))]
    last_err: OSError | None = None
    server: DingWatchHTTPServer | None = None
    try:
        for cand in candidates:
            try:
                server = DingWatchHTTPServer(("127.0.0.1", cand), make_handler(probe))
                break
            except OSError as exc:
                last_err = exc
                if not auto_port:
                    raise
        if server is None:
            raise AppError(
                f"No free localhost port available near {port}: {last_err}",
                409,
                "port_unavailable",
            )
    except Exception:
        instance.close()
        raise
    actual_port = server.server_address[1]
    probe.port = actual_port
    instance.record_port(actual_port)
    server.dingwatch_app = probe  # type: ignore[attr-defined]
    server.single_instance = instance  # type: ignore[attr-defined]
    return server


def serve(server: DingWatchHTTPServer) -> None:
    app: DingWatchApp = server.dingwatch_app  # type: ignore[attr-defined]
    actual_port = server.server_address[1]
    app.port = actual_port

    def stop(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    app.start_scheduler()
    print(f"{APP_NAME} listening on http://127.0.0.1:{actual_port}", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        app.stop_scheduler()
        server.server_close()
        server.single_instance.close()  # type: ignore[attr-defined]


def default_data_dir() -> str:
    return os.environ.get("DINGWATCH_HOME") or os.path.expanduser("~/Library/Application Support/DingWatch")


def default_web_root() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    repo_web = os.path.join(here, "..", "web")
    if os.path.isdir(repo_web):
        return repo_web
    pkg_web = os.path.join(here, "web")
    if os.path.isdir(pkg_web):
        return pkg_web
    return repo_web


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} local-first information aggregator server")
    parser.add_argument("--data-dir", default=default_data_dir())
    parser.add_argument("--web-root", default=default_web_root())
    parser.add_argument("--port", type=int, default=int(os.environ.get("DINGWATCH_PORT", str(DEFAULT_PORT))))
    parser.add_argument("--auto-port", action="store_true")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("Invalid port")
    try:
        server = build_server(args.data_dir, args.web_root, args.port, auto_port=bool(args.auto_port))
    except AppError as exc:
        print(exc.message, file=sys.stderr)
        return 1
    serve(server)
    return 0


if __name__ == "__main__":
    sys.exit(main())
