#!/usr/bin/env python3
"""Core local-first storage, FTS5 full-text search, curation, and disk safety engine."""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import uuid
from typing import Any

GIB = 1024 ** 3
DEFAULT_MAX_BYTES = 64 * 1024 ** 2
MAX_TASK_BYTES = GIB
SCHEMA_VERSION = 3

_CORE_ADAPTERS: tuple[str, ...] = ("local_dir", "http", "mail_emlx", "command", "imap_mail", "feishu", "oauth_mail")
_EXTRA_ADAPTERS: tuple[str, ...] = ()
VALID_ADAPTERS: tuple[str, ...] = _CORE_ADAPTERS + _EXTRA_ADAPTERS
VALID_SENSITIVITIES = ("general", "internal", "confidential")
VALID_SCHEDULES = ("manual", "interval", "daily")
VALID_ITEM_KINDS = ("file", "http", "message", "email", "event", "note")


class AppError(Exception):
    """Structured application error with HTTP status and machine-readable code."""

    def __init__(self, message: str, status: int = 400, code: str = "bad_request"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def local_tz() -> dt.tzinfo:
    return dt.datetime.now().astimezone().tzinfo or dt.timezone.utc


def now_dt() -> dt.datetime:
    return dt.datetime.now(local_tz())


def now_iso() -> str:
    return now_dt().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def parse_time(value: Any) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    tz = local_tz()
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def next_run(
    schedule_type: str,
    interval_minutes: int | None = None,
    daily_time: str = "",
    after: dt.datetime | None = None,
) -> str | None:
    current = after or now_dt()
    if schedule_type == "interval":
        return (current + dt.timedelta(minutes=int(interval_minutes or 60))).isoformat(timespec="seconds")
    if schedule_type == "daily":
        raw_daily = str(daily_time or "").strip()
        parts = raw_daily.split(":", 1)
        if len(parts) != 2:
            raise AppError("Invalid daily_time (expected HH:MM)", 400, "invalid_schedule")
        try:
            hour, minute = int(parts[0]), int(parts[1])
        except ValueError:
            raise AppError("Invalid daily_time (expected HH:MM)", 400, "invalid_schedule")
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise AppError("Invalid daily_time (expected HH:MM)", 400, "invalid_schedule")
        candidate = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= current:
            candidate += dt.timedelta(days=1)
        return candidate.isoformat(timespec="seconds")
    return None


def clean_text(value: Any, label: str, maximum: int = 200, required: bool = False) -> str:
    text = str(value if value is not None else "").strip()
    if required and not text:
        raise AppError(f"{label} cannot be empty")
    if len(text) > maximum:
        raise AppError(f"{label} exceeds {maximum} characters")
    return text


def clean_tags(value: Any) -> list[str]:
    if isinstance(value, str):
        values = value.replace("，", ",").split(",")
    elif isinstance(value, list):
        values = value
    elif value is None:
        values = []
    else:
        raise AppError("Invalid tag list format")
    result: list[str] = []
    for item in values:
        tag = clean_text(item, "Tag", 40)
        if tag and tag not in result:
            result.append(tag)
    if len(result) > 30:
        raise AppError("At most 30 tags are allowed")
    return result


def clean_rules(value: Any) -> list[dict[str, str]]:
    if isinstance(value, str):
        rows: list[dict[str, str]] = []
        for line in value.splitlines():
            line = line.strip()
            if not line:
                continue
            if "=" not in line:
                raise AppError("Rules must use 'pattern=tag' format")
            match, tag = line.split("=", 1)
            rows.append({"match": match.strip(), "tag": tag.strip()})
        value = rows
    if value is None:
        value = []
    if not isinstance(value, list):
        raise AppError("Invalid classification rules format")
    result: list[dict[str, str]] = []
    for row in value:
        if not isinstance(row, dict):
            raise AppError("Invalid classification rule item")
        match = clean_text(row.get("match"), "Rule pattern", 100, True)
        tag = clean_text(row.get("tag"), "Rule tag", 40, True)
        result.append({"match": match, "tag": tag})
    if len(result) > 100:
        raise AppError("At most 100 classification rules are allowed")
    return result


def resolve_path(raw: Any, label: str = "Path", must_exist: bool = False) -> str:
    text = clean_text(raw, label, 4096, True)
    if "\x00" in text:
        raise AppError(f"{label} contains null byte")
    path = os.path.abspath(os.path.expanduser(text))
    if os.path.islink(path):
        raise AppError(f"{label} must not be a symlink", 403, "symlink_rejected")
    existing = path
    while not os.path.exists(existing):
        parent = os.path.dirname(existing)
        if parent == existing:
            break
        existing = parent
    if os.path.islink(existing):
        raise AppError(f"Parent of {label} must not be a symlink", 403, "symlink_rejected")
    if must_exist and not os.path.exists(path):
        raise AppError(f"{label} does not exist", 404, "path_missing")
    return path


def path_within(path: str, root: str) -> bool:
    try:
        real_path = os.path.realpath(os.path.abspath(path))
        real_root = os.path.realpath(os.path.abspath(root))
        return os.path.commonpath([real_path, real_root]) == real_root
    except ValueError:
        return False


def atomic_write(path: str, data: bytes, mode: int = 0o600) -> None:
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    temp = f"{path}.tmp-{os.getpid()}-{uuid.uuid4().hex}"
    try:
        with open(temp, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp, mode)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def atomic_json(path: str, value: Any, mode: int = 0o600) -> None:
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
    atomic_write(path, payload, mode)


def sha256_file(path: str, maximum: int | None = None) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if maximum is not None and total > maximum:
                raise AppError("File exceeds task size limit", 413, "size_limit")
            digest.update(chunk)
    return digest.hexdigest(), total


def disk_info(path: str) -> dict[str, Any]:
    target = path
    while not os.path.exists(target):
        parent = os.path.dirname(target)
        if parent == target:
            break
        target = parent
    usage = shutil.disk_usage(target)
    percent = round(usage.used * 100.0 / usage.total, 2) if usage.total else 100.0
    if percent >= 95:
        level = "critical"
    elif percent >= 90:
        level = "limited"
    elif percent >= 80:
        level = "warning"
    else:
        level = "normal"
    return {
        "total": usage.total,
        "used": usage.used,
        "free": usage.free,
        "percent": percent,
        "level": level,
        "thresholds": {"warning": 80, "limited": 90, "critical": 95},
        "large_write_gib": 1,
    }


def assert_write_allowed(path: str, estimated_bytes: int, confirmed: bool = False) -> dict[str, Any]:
    info = disk_info(path)
    estimated = max(0, int(estimated_bytes or 0))
    if info["level"] == "critical":
        raise AppError("Disk usage >= 95%; new writes are paused for safety", 507, "disk_critical")
    if estimated >= GIB:
        if info["level"] == "limited":
            raise AppError("Disk usage >= 90%; large writes (>= 1 GiB) are blocked", 507, "disk_limited")
        if not confirmed:
            raise AppError(
                "Estimated write >= 1 GiB; confirm explicitly to proceed",
                409,
                "large_write_confirmation",
            )
    if estimated > info["free"]:
        raise AppError("Insufficient free space on target volume", 507, "disk_full")
    info["estimated_write"] = estimated
    info["large_write_confirmed"] = bool(confirmed)
    return info


class JobCoordinator:
    """Prevents concurrent runs on the same task/target without blocking unrelated watchers."""

    def __init__(self) -> None:
        self.target_locks: dict[str, threading.Lock] = {}
        self.guard = threading.Lock()

    @contextlib.contextmanager
    def run(self, target_key: str):
        with self.guard:
            lock = self.target_locks.setdefault(target_key, threading.Lock())
        if not lock.acquire(False):
            raise AppError("The same task is already running", 409, "task_running")
        try:
            yield
        finally:
            lock.release()


def _escape_fts_query(query: str) -> str:
    """Safely convert user query text into an FTS5 MATCH expression."""
    tokens = [tok for tok in re.findall(r"[\w\u4e00-\u9fff\u00c0-\u024f\u1e00-\u1eff]+", query) if tok]
    if not tokens:
        return ""
    return " AND ".join(f'"{tok}"' for tok in tokens[:12])


class AppStore:
    """Local-first SQLite + content-addressed object store with FTS5 full-text search."""

    def __init__(self, root: str) -> None:
        self.root = resolve_path(root, "Data directory")
        if os.path.exists(self.root) and not os.path.isdir(self.root):
            raise AppError("Data directory path is not a directory")
        os.makedirs(self.root, mode=0o700, exist_ok=True)
        os.chmod(self.root, 0o700)
        self.objects_dir = os.path.join(self.root, "objects")
        self.backups_dir = os.path.join(self.root, "backups")
        self.logs_dir = os.path.join(self.root, "logs")
        self.state_dir = os.path.join(self.root, "state")
        for directory in (self.objects_dir, self.backups_dir, self.logs_dir, self.state_dir):
            os.makedirs(directory, mode=0o700, exist_ok=True)
            os.chmod(directory, 0o700)
        self.db_path = os.path.join(self.root, "dingwatch.sqlite3")
        self.coordinator = JobCoordinator()
        self._write_lock = threading.RLock()
        self._fts_enabled = False
        self._trigram_enabled = False
        self._init_db()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=15000")
        return conn

    def _init_db(self) -> None:
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS metadata (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS collections (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL UNIQUE,
                        category TEXT NOT NULL,
                        description TEXT NOT NULL DEFAULT '',
                        tags_json TEXT NOT NULL,
                        rules_json TEXT NOT NULL,
                        sensitivity TEXT NOT NULL,
                        retention_days INTEGER,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS watchers (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        adapter TEXT NOT NULL,
                        source TEXT NOT NULL,
                        config_json TEXT NOT NULL DEFAULT '{}',
                        collection_id TEXT NOT NULL REFERENCES collections(id),
                        schedule_type TEXT NOT NULL,
                        interval_minutes INTEGER,
                        daily_time TEXT,
                        stale_minutes INTEGER,
                        enabled INTEGER NOT NULL DEFAULT 1,
                        max_bytes INTEGER NOT NULL,
                        next_run_at TEXT,
                        last_run_at TEXT,
                        last_status TEXT,
                        last_error TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS items (
                        id TEXT PRIMARY KEY,
                        collection_id TEXT NOT NULL REFERENCES collections(id),
                        watcher_id TEXT NOT NULL REFERENCES watchers(id),
                        item_kind TEXT NOT NULL DEFAULT 'file',
                        source_key TEXT NOT NULL,
                        title TEXT NOT NULL,
                        channel TEXT NOT NULL DEFAULT '',
                        author TEXT NOT NULL DEFAULT '',
                        relative_path TEXT NOT NULL DEFAULT '',
                        summary TEXT NOT NULL DEFAULT '',
                        content_text TEXT NOT NULL DEFAULT '',
                        size INTEGER NOT NULL DEFAULT 0,
                        occurred_at TEXT,
                        sha256 TEXT NOT NULL,
                        object_path TEXT NOT NULL DEFAULT '',
                        version INTEGER NOT NULL DEFAULT 1,
                        tags_json TEXT NOT NULL,
                        extra_json TEXT NOT NULL DEFAULT '{}',
                        starred INTEGER NOT NULL DEFAULT 0,
                        archived INTEGER NOT NULL DEFAULT 0,
                        is_latest INTEGER NOT NULL DEFAULT 1,
                        user_note TEXT NOT NULL DEFAULT '',
                        collected_at TEXT NOT NULL,
                        UNIQUE(collection_id, watcher_id, source_key, sha256)
                    );
                    CREATE TABLE IF NOT EXISTS runs (
                        id TEXT PRIMARY KEY,
                        kind TEXT NOT NULL,
                        target_id TEXT,
                        backup_id TEXT,
                        status TEXT NOT NULL,
                        started_at TEXT NOT NULL,
                        finished_at TEXT,
                        stats_json TEXT NOT NULL,
                        error TEXT
                    );
                    CREATE TABLE IF NOT EXISTS backups (
                        id TEXT PRIMARY KEY,
                        collection_id TEXT NOT NULL,
                        path TEXT NOT NULL UNIQUE,
                        manifest_path TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        status TEXT NOT NULL,
                        file_count INTEGER NOT NULL DEFAULT 0,
                        total_bytes INTEGER NOT NULL DEFAULT 0,
                        manifest_sha256 TEXT,
                        error TEXT
                    );
                    CREATE TABLE IF NOT EXISTS backup_policies (
                        collection_id TEXT PRIMARY KEY REFERENCES collections(id),
                        target TEXT NOT NULL,
                        interval_minutes INTEGER NOT NULL,
                        enabled INTEGER NOT NULL DEFAULT 1,
                        next_run_at TEXT,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS saved_views (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL UNIQUE,
                        filters_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS filing_batches (
                        id TEXT PRIMARY KEY,
                        dest_root TEXT NOT NULL,
                        status TEXT NOT NULL,
                        moved_count INTEGER NOT NULL DEFAULT 0,
                        total_bytes INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        undone_at TEXT
                    );
                    CREATE TABLE IF NOT EXISTS filing_moves (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        batch_id TEXT NOT NULL REFERENCES filing_batches(id),
                        src_path TEXT NOT NULL,
                        dst_path TEXT NOT NULL,
                        bucket TEXT NOT NULL,
                        sha256 TEXT NOT NULL,
                        size INTEGER NOT NULL DEFAULT 0,
                        status TEXT NOT NULL DEFAULT 'moved'
                    );
                    CREATE TABLE IF NOT EXISTS security_snapshots (
                        id TEXT PRIMARY KEY,
                        score INTEGER NOT NULL,
                        status TEXT NOT NULL,
                        deep_mode INTEGER NOT NULL DEFAULT 0,
                        drift_count INTEGER NOT NULL DEFAULT 0,
                        summary_json TEXT NOT NULL,
                        baseline_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_items_collection ON items(collection_id, collected_at DESC);
                    CREATE INDEX IF NOT EXISTS idx_filing_moves_batch ON filing_moves(batch_id);
                    CREATE INDEX IF NOT EXISTS idx_security_snapshots_created ON security_snapshots(created_at DESC);
                    CREATE INDEX IF NOT EXISTS idx_items_occurred ON items(occurred_at DESC);
                    CREATE INDEX IF NOT EXISTS idx_items_kind ON items(item_kind, archived, starred);
                    CREATE INDEX IF NOT EXISTS idx_runs_started ON runs(started_at DESC);
                    CREATE INDEX IF NOT EXISTS idx_watchers_due ON watchers(enabled, next_run_at);
                    CREATE INDEX IF NOT EXISTS idx_policies_due ON backup_policies(enabled, next_run_at);
                    """
                )
                # Lightweight additive migration for pre-v0.5.0 databases
                item_cols = {r[1] for r in conn.execute("PRAGMA table_info(items)").fetchall()}
                if "is_latest" not in item_cols:
                    conn.execute("ALTER TABLE items ADD COLUMN is_latest INTEGER NOT NULL DEFAULT 1")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_items_latest ON items(is_latest, archived, occurred_at DESC)")
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_items_channel_time ON items(watcher_id, channel, occurred_at DESC)"
                )

                # Recover any orphaned 'running' records left behind by an abrupt previous shutdown
                ts_now = now_iso()
                conn.execute(
                    "UPDATE runs SET status='failed', finished_at=?, error=COALESCE(error, 'Interrupted by previous shutdown') WHERE status='running'",
                    (ts_now,),
                )
                conn.execute(
                    "UPDATE backups SET status='failed', error=COALESCE(error, 'Interrupted by previous shutdown') WHERE status='running'"
                )

                try:
                    conn.execute(
                        """
                        CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
                            item_id UNINDEXED,
                            title,
                            channel,
                            author,
                            content_text,
                            tags_text,
                            user_note
                        )
                        """
                    )
                    self._fts_enabled = True
                except sqlite3.OperationalError:
                    self._fts_enabled = False
                try:
                    conn.execute(
                        """
                        CREATE VIRTUAL TABLE IF NOT EXISTS items_fts_trigram USING fts5(
                            item_id UNINDEXED,
                            title,
                            channel,
                            author,
                            content_text,
                            tags_text,
                            user_note,
                            tokenize='trigram'
                        )
                        """
                    )
                    self._trigram_enabled = True
                    # One-time backfill if upgrading an existing DB with items
                    tri_cnt = conn.execute("SELECT COUNT(*) FROM items_fts_trigram").fetchone()[0]
                    item_cnt = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
                    if tri_cnt == 0 and item_cnt > 0:
                        for r in conn.execute(
                            "SELECT id, title, channel, author, content_text, tags_json, user_note FROM items"
                        ).fetchall():
                            try:
                                tags_txt = " ".join(json.loads(r["tags_json"] or "[]"))
                            except ValueError:
                                tags_txt = ""
                            conn.execute(
                                """
                                INSERT INTO items_fts_trigram(item_id, title, channel, author, content_text, tags_text, user_note)
                                VALUES (?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    r["id"],
                                    r["title"] or "",
                                    r["channel"] or "",
                                    r["author"] or "",
                                    (r["content_text"] or "")[:64000],
                                    tags_txt,
                                    r["user_note"] or "",
                                ),
                            )
                except sqlite3.OperationalError:
                    self._trigram_enabled = False
                conn.execute(
                    "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)",
                    ("schema_version", str(SCHEMA_VERSION)),
                )
                conn.commit()
                os.chmod(self.db_path, 0o600)
            finally:
                conn.close()

    def _row(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def _collection_row(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        result = dict(row)
        result["tags"] = json.loads(result.pop("tags_json"))
        result["rules"] = json.loads(result.pop("rules_json"))
        for key in ("item_count", "total_bytes"):
            if key in result:
                result[key] = result[key] or 0
        return result

    def _watcher_row(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        result = dict(row)
        result["enabled"] = bool(result["enabled"])
        result["config"] = json.loads(result.pop("config_json") or "{}")
        # Compute staleness state dynamically without guessing
        stale_min = result.get("stale_minutes")
        last_run = parse_time(result.get("last_run_at"))
        if not result["enabled"]:
            result["health"] = "paused"
        elif result.get("last_status") == "failed":
            result["health"] = "error"
        elif stale_min and last_run:
            age_min = (now_dt() - last_run).total_seconds() / 60.0
            result["health"] = "stale" if age_min > stale_min else "healthy"
        elif result.get("last_status") in ("success", "partial"):
            result["health"] = "healthy" if result.get("last_status") == "success" else "warning"
        else:
            result["health"] = "idle"
        return result

    def _run_row(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        result = dict(row)
        result["stats"] = json.loads(result.pop("stats_json"))
        return result

    def _item_row(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        result = dict(row)
        result["tags"] = json.loads(result.pop("tags_json") or "[]")
        result["extra"] = json.loads(result.pop("extra_json") or "{}")
        if "collection_tags_json" in result:
            result["collection_tags"] = json.loads(result.pop("collection_tags_json") or "[]")
        result["starred"] = bool(result.get("starred"))
        result["archived"] = bool(result.get("archived"))
        return result

    # ---------------- Collections (Spaces / Datasets) ----------------

    def _normalize_collection(self, payload: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
        base = current or {}
        name = clean_text(payload.get("name", base.get("name")), "Collection name", 100, True)
        category = clean_text(payload.get("category", base.get("category", "General")), "Category", 60, True)
        description = clean_text(payload.get("description", base.get("description", "")), "Description", 500)
        tags = clean_tags(payload.get("tags", base.get("tags", [])))
        rules = clean_rules(payload.get("rules", base.get("rules", [])))
        sensitivity = clean_text(
            payload.get("sensitivity", base.get("sensitivity", "internal")), "Sensitivity", 30, True
        )
        if sensitivity not in VALID_SENSITIVITIES:
            raise AppError("Invalid sensitivity level")
        retention = payload.get("retention_days", base.get("retention_days"))
        if retention in ("", None):
            retention = None
        else:
            try:
                retention = int(retention)
            except (TypeError, ValueError):
                raise AppError("Retention days must be an integer")
            if not 1 <= retention <= 36500:
                raise AppError("Retention days must be between 1 and 36500")
        return {
            "name": name,
            "category": category,
            "description": description,
            "tags": tags,
            "rules": rules,
            "sensitivity": sensitivity,
            "retention_days": retention,
        }

    def create_collection(self, payload: dict[str, Any]) -> dict[str, Any]:
        data = self._normalize_collection(payload)
        collection_id = new_id("col")
        timestamp = now_iso()
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    """
                    INSERT INTO collections
                        (id, name, category, description, tags_json, rules_json,
                         sensitivity, retention_days, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        collection_id,
                        data["name"],
                        data["category"],
                        data["description"],
                        json.dumps(data["tags"], ensure_ascii=False),
                        json.dumps(data["rules"], ensure_ascii=False),
                        data["sensitivity"],
                        data["retention_days"],
                        timestamp,
                        timestamp,
                    ),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                raise AppError("Collection name already exists", 409, "duplicate_name")
            finally:
                conn.close()
        return self.get_collection(collection_id)  # type: ignore[return-value]

    def update_collection(self, collection_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        current = self.get_collection(collection_id)
        if not current:
            raise AppError("Collection not found", 404, "not_found")
        data = self._normalize_collection(payload, current)
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    """
                    UPDATE collections
                    SET name=?, category=?, description=?, tags_json=?, rules_json=?,
                        sensitivity=?, retention_days=?, updated_at=?
                    WHERE id=?
                    """,
                    (
                        data["name"],
                        data["category"],
                        data["description"],
                        json.dumps(data["tags"], ensure_ascii=False),
                        json.dumps(data["rules"], ensure_ascii=False),
                        data["sensitivity"],
                        data["retention_days"],
                        now_iso(),
                        collection_id,
                    ),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                raise AppError("Collection name already exists", 409, "duplicate_name")
            finally:
                conn.close()
        return self.get_collection(collection_id)  # type: ignore[return-value]

    def get_collection(self, collection_id: str) -> dict[str, Any] | None:
        conn = self.connect()
        try:
            row = conn.execute("SELECT * FROM collections WHERE id=?", (collection_id,)).fetchone()
            return self._collection_row(row)
        finally:
            conn.close()

    def list_collections(self) -> list[dict[str, Any]]:
        conn = self.connect()
        try:
            rows = conn.execute(
                """
                SELECT c.*,
                    (SELECT COUNT(*) FROM items i WHERE i.collection_id=c.id) AS item_count,
                    (SELECT COALESCE(SUM(i.size), 0) FROM items i WHERE i.collection_id=c.id) AS total_bytes,
                    p.target AS backup_target,
                    p.interval_minutes AS backup_interval,
                    p.enabled AS backup_enabled,
                    p.next_run_at AS next_backup_at
                FROM collections c
                LEFT JOIN backup_policies p ON p.collection_id=c.id
                ORDER BY c.category, c.name
                """
            ).fetchall()
            result = []
            for row in rows:
                item = self._collection_row(row)
                assert item is not None
                if item.get("backup_enabled") is not None:
                    item["backup_enabled"] = bool(item["backup_enabled"])
                result.append(item)
            return result
        finally:
            conn.close()

    # ---------------- Watchers (Tasks) ----------------

    def _normalize_watcher(self, payload: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
        base = current or {}
        name = clean_text(payload.get("name", base.get("name")), "Watcher name", 120, True)
        adapter = clean_text(payload.get("adapter", base.get("adapter", "local_dir")), "Adapter", 30, True)
        if adapter not in VALID_ADAPTERS:
            raise AppError(f"Unsupported adapter '{adapter}'. Valid: {', '.join(VALID_ADAPTERS)}")
        source = clean_text(payload.get("source", base.get("source", "")), "Source", 4096, required=adapter in ("local_dir", "http", "mail_emlx", "command"))
        config = payload.get("config", base.get("config", {}))
        if config is None:
            config = {}
        if not isinstance(config, dict):
            raise AppError("Watcher config must be a JSON object")
        # Recursively block persisted secrets in config_json
        def _check_secret_keys(obj: Any) -> None:
            if isinstance(obj, dict):
                for k, v in obj.items():
                    kl = str(k).lower()
                    if any(
                        tok in kl
                        for tok in ("password", "passwd", "secret", "token", "api_key", "apikey", "raw_key", "decrypt_key")
                    ) or kl in ("key", "uin"):
                        raise AppError(
                            f"Secret field '{k}' must not be persisted in watcher config; use Keychain or runtime memory",
                            403,
                            "secret_rejected",
                        )
                    _check_secret_keys(v)
            elif isinstance(obj, list):
                for entry in obj:
                    _check_secret_keys(entry)

        _check_secret_keys(config)
        collection_id = clean_text(
            payload.get("collection_id", base.get("collection_id")), "Collection", 100, True
        )
        if not self.get_collection(collection_id):
            raise AppError("Target collection does not exist", 404, "collection_missing")
        schedule = clean_text(
            payload.get("schedule_type", base.get("schedule_type", "manual")), "Schedule type", 20, True
        )
        if schedule not in VALID_SCHEDULES:
            raise AppError("Invalid schedule type")
        interval = payload.get("interval_minutes", base.get("interval_minutes", 60))
        try:
            interval = int(interval)
        except (TypeError, ValueError):
            raise AppError("Interval must be integer minutes")
        if schedule == "interval" and not 1 <= interval <= 10080:
            raise AppError("Interval must be between 1 and 10080 minutes")
        daily = clean_text(payload.get("daily_time", base.get("daily_time", "08:00")), "Daily time", 5)
        if schedule == "daily" and not re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", daily):
            raise AppError("Daily time must use HH:MM")
        stale = payload.get("stale_minutes", base.get("stale_minutes"))
        if stale in ("", None):
            stale = None
        else:
            try:
                stale = int(stale)
            except (TypeError, ValueError):
                raise AppError("Stale threshold must be integer minutes")
            if not 5 <= stale <= 43200:
                raise AppError("Stale threshold must be between 5 and 43200 minutes")
        enabled = bool(payload.get("enabled", base.get("enabled", True)))
        max_bytes = payload.get("max_bytes", base.get("max_bytes", DEFAULT_MAX_BYTES))
        try:
            max_bytes = int(max_bytes)
        except (TypeError, ValueError):
            raise AppError("Invalid max_bytes limit")
        if not 1 <= max_bytes <= MAX_TASK_BYTES:
            raise AppError("max_bytes must be between 1 byte and 1 GiB")
        return {
            "name": name,
            "adapter": adapter,
            "source": source,
            "config": config,
            "collection_id": collection_id,
            "schedule_type": schedule,
            "interval_minutes": interval,
            "daily_time": daily,
            "stale_minutes": stale,
            "enabled": enabled,
            "max_bytes": max_bytes,
        }

    def create_watcher(self, payload: dict[str, Any]) -> dict[str, Any]:
        data = self._normalize_watcher(payload)
        watcher_id = new_id("w")
        timestamp = now_iso()
        following = (
            next_run(data["schedule_type"], data["interval_minutes"], data["daily_time"])
            if data["enabled"]
            else None
        )
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    """
                    INSERT INTO watchers
                        (id, name, adapter, source, config_json, collection_id, schedule_type,
                         interval_minutes, daily_time, stale_minutes, enabled, max_bytes,
                         next_run_at, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        watcher_id,
                        data["name"],
                        data["adapter"],
                        data["source"],
                        json.dumps(data["config"], ensure_ascii=False),
                        data["collection_id"],
                        data["schedule_type"],
                        data["interval_minutes"],
                        data["daily_time"],
                        data["stale_minutes"],
                        int(data["enabled"]),
                        data["max_bytes"],
                        following,
                        timestamp,
                        timestamp,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_watcher(watcher_id)  # type: ignore[return-value]

    def update_watcher(self, watcher_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        current = self.get_watcher(watcher_id)
        if not current:
            raise AppError("Watcher not found", 404, "not_found")
        data = self._normalize_watcher(payload, current)
        schedule_changed = any(
            data[key] != current[key] for key in ("schedule_type", "interval_minutes", "daily_time", "enabled")
        )
        following = current.get("next_run_at")
        if schedule_changed:
            following = (
                next_run(data["schedule_type"], data["interval_minutes"], data["daily_time"])
                if data["enabled"]
                else None
            )
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    """
                    UPDATE watchers
                    SET name=?, adapter=?, source=?, config_json=?, collection_id=?,
                        schedule_type=?, interval_minutes=?, daily_time=?, stale_minutes=?,
                        enabled=?, max_bytes=?, next_run_at=?, updated_at=?
                    WHERE id=?
                    """,
                    (
                        data["name"],
                        data["adapter"],
                        data["source"],
                        json.dumps(data["config"], ensure_ascii=False),
                        data["collection_id"],
                        data["schedule_type"],
                        data["interval_minutes"],
                        data["daily_time"],
                        data["stale_minutes"],
                        int(data["enabled"]),
                        data["max_bytes"],
                        following,
                        now_iso(),
                        watcher_id,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_watcher(watcher_id)  # type: ignore[return-value]

    def delete_watcher(self, watcher_id: str) -> None:
        current = self.get_watcher(watcher_id)
        if not current:
            raise AppError("Watcher not found", 404, "not_found")
        with self._write_lock:
            conn = self.connect()
            try:
                item_count = conn.execute(
                    "SELECT COUNT(*) FROM items WHERE watcher_id=?", (watcher_id,)
                ).fetchone()[0]
                if item_count > 0:
                    raise AppError(
                        "Watcher has collected items; disable it instead of deleting to protect data",
                        409,
                        "watcher_has_items",
                    )
                conn.execute("DELETE FROM watchers WHERE id=?", (watcher_id,))
                conn.commit()
            finally:
                conn.close()

    def get_watcher(self, watcher_id: str) -> dict[str, Any] | None:
        conn = self.connect()
        try:
            row = conn.execute(
                """
                SELECT w.*, c.name AS collection_name, c.category,
                       c.tags_json AS collection_tags_json,
                       c.rules_json AS collection_rules_json,
                       c.sensitivity
                FROM watchers w
                JOIN collections c ON c.id=w.collection_id
                WHERE w.id=?
                """,
                (watcher_id,),
            ).fetchone()
            if row is None:
                return None
            result = self._watcher_row(row)
            assert result is not None
            result["collection_tags"] = json.loads(result.pop("collection_tags_json"))
            result["collection_rules"] = json.loads(result.pop("collection_rules_json"))
            return result
        finally:
            conn.close()

    def list_watchers(self, adapter: str = "") -> list[dict[str, Any]]:
        sql = """
            SELECT w.*, c.name AS collection_name, c.category
            FROM watchers w
            JOIN collections c ON c.id=w.collection_id
            WHERE 1=1
        """
        args: list[Any] = []
        if adapter:
            sql += " AND w.adapter=?"
            args.append(adapter)
        sql += " ORDER BY w.created_at DESC"
        conn = self.connect()
        try:
            rows = conn.execute(sql, args).fetchall()
            return [self._watcher_row(row) for row in rows if row is not None]  # type: ignore[misc]
        finally:
            conn.close()

    def due_watchers(self, moment: dt.datetime | None = None) -> list[str]:
        timestamp = (moment or now_dt()).isoformat(timespec="seconds")
        conn = self.connect()
        try:
            rows = conn.execute(
                """
                SELECT id FROM watchers
                WHERE enabled=1 AND next_run_at IS NOT NULL AND next_run_at<=?
                ORDER BY next_run_at
                """,
                (timestamp,),
            ).fetchall()
            return [row["id"] for row in rows]
        finally:
            conn.close()

    def mark_watcher_run(self, watcher_id: str, status: str, error: str | None = None) -> None:
        watcher = self.get_watcher(watcher_id)
        if not watcher:
            return
        following = (
            next_run(watcher["schedule_type"], watcher["interval_minutes"], watcher["daily_time"])
            if watcher["enabled"]
            else None
        )
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    """
                    UPDATE watchers
                    SET last_run_at=?, last_status=?, last_error=?, next_run_at=?, updated_at=?
                    WHERE id=?
                    """,
                    (now_iso(), status, error, following, now_iso(), watcher_id),
                )
                conn.commit()
            finally:
                conn.close()

    # ---------------- Runs ----------------

    def start_run(self, kind: str, target_id: str | None = None, backup_id: str | None = None) -> str:
        run_id = new_id("run")
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    """
                    INSERT INTO runs(id, kind, target_id, backup_id, status, started_at, stats_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (run_id, kind, target_id, backup_id, "running", now_iso(), "{}"),
                )
                conn.commit()
            finally:
                conn.close()
        return run_id

    def finish_run(
        self, run_id: str, status: str, stats: dict[str, Any] | None = None, error: str | None = None
    ) -> None:
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    "UPDATE runs SET status=?, finished_at=?, stats_json=?, error=? WHERE id=?",
                    (status, now_iso(), json.dumps(stats or {}, ensure_ascii=False), error, run_id),
                )
                conn.commit()
            finally:
                conn.close()

    def list_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        conn = self.connect()
        try:
            rows = conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
            return [self._run_row(row) for row in rows if row is not None]  # type: ignore[misc]
        finally:
            conn.close()

    # ---------------- Items, Full-Text Search & Curation ----------------

    def _upsert_fts(
        self,
        conn: sqlite3.Connection,
        item_id: str,
        title: str,
        channel: str,
        author: str,
        content_text: str,
        tags: list[str],
        user_note: str,
    ) -> None:
        tags_str = " ".join(tags)
        body = content_text[:64000]
        if self._fts_enabled:
            conn.execute("DELETE FROM items_fts WHERE item_id=?", (item_id,))
            conn.execute(
                """
                INSERT INTO items_fts(item_id, title, channel, author, content_text, tags_text, user_note)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (item_id, title, channel, author, body, tags_str, user_note),
            )
        if self._trigram_enabled:
            conn.execute("DELETE FROM items_fts_trigram WHERE item_id=?", (item_id,))
            conn.execute(
                """
                INSERT INTO items_fts_trigram(item_id, title, channel, author, content_text, tags_text, user_note)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (item_id, title, channel, author, body, tags_str, user_note),
            )

    def _record_item_in_tx(
        self,
        conn: sqlite3.Connection,
        watcher: dict[str, Any],
        spec: dict[str, Any],
    ) -> dict[str, Any]:
        """Insert or dedupe one normalized item inside an active SQLite transaction."""
        source_key = str(spec["source_key"])
        title = str(spec["title"])
        item_kind = str(spec.get("item_kind") or "file")
        if item_kind not in VALID_ITEM_KINDS:
            item_kind = "event"
        channel = str(spec.get("channel") or "")
        author = str(spec.get("author") or "")
        relative_path = str(spec.get("relative_path") or "")
        summary = str(spec.get("summary") or "")
        content_text = str(spec.get("content_text") or "")
        size = int(spec.get("size") or 0)
        occurred_at = spec.get("occurred_at")
        sha256 = str(spec.get("sha256") or "")
        object_path = str(spec.get("object_path") or "")
        final_tags = clean_tags(spec.get("tags") or [])
        extra = spec.get("extra") or {}

        content_snippet = content_text[:128000]
        final_summary = (summary or content_snippet.replace("\n", " ").strip())[:320]
        digest = sha256 or hashlib.sha256(
            f"{source_key}|{title}|{occurred_at or ''}|{content_snippet}".encode("utf-8")
        ).hexdigest()

        existing = conn.execute(
            """
            SELECT id, version FROM items
            WHERE collection_id=? AND watcher_id=? AND source_key=? AND sha256=?
            """,
            (watcher["collection_id"], watcher["id"], source_key, digest),
        ).fetchone()
        if existing:
            return {"created": False, "id": existing["id"], "version": existing["version"]}

        prev_latest = conn.execute(
            """
            SELECT id, version, starred, archived, tags_json, user_note FROM items
            WHERE collection_id=? AND watcher_id=? AND source_key=?
            ORDER BY version DESC LIMIT 1
            """,
            (watcher["collection_id"], watcher["id"], source_key),
        ).fetchone()

        version = (int(prev_latest["version"]) + 1) if prev_latest else 1
        carried_starred = int(prev_latest["starred"]) if prev_latest else 0
        carried_archived = int(prev_latest["archived"]) if prev_latest else 0
        carried_note = str(prev_latest["user_note"] or "") if prev_latest else ""
        if prev_latest:
            try:
                prev_tags = json.loads(prev_latest["tags_json"] or "[]")
            except ValueError:
                prev_tags = []
            for pt in prev_tags:
                if pt not in final_tags:
                    final_tags.append(pt)
            conn.execute(
                "UPDATE items SET is_latest=0 WHERE collection_id=? AND watcher_id=? AND source_key=?",
                (watcher["collection_id"], watcher["id"], source_key),
            )

        item_id = new_id("item")
        collected = now_iso()
        conn.execute(
            """
            INSERT INTO items
                (id, collection_id, watcher_id, item_kind, source_key, title, channel,
                 author, relative_path, summary, content_text, size, occurred_at, sha256,
                 object_path, version, tags_json, extra_json, starred, archived, is_latest, user_note, collected_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                item_id,
                watcher["collection_id"],
                watcher["id"],
                item_kind,
                source_key,
                title[:400],
                channel[:200],
                author[:200],
                relative_path[:1000],
                final_summary,
                content_snippet,
                size,
                occurred_at or collected,
                digest,
                object_path,
                version,
                json.dumps(final_tags, ensure_ascii=False),
                json.dumps(extra, ensure_ascii=False),
                carried_starred,
                carried_archived,
                carried_note,
                collected,
            ),
        )
        self._upsert_fts(
            conn, item_id, title[:400], channel[:200], author[:200], content_snippet, final_tags, carried_note
        )
        return {"created": True, "id": item_id, "version": version}

    def record_item(
        self,
        watcher: dict[str, Any],
        source_key: str,
        title: str,
        *,
        item_kind: str = "file",
        channel: str = "",
        author: str = "",
        relative_path: str = "",
        summary: str = "",
        content_text: str = "",
        size: int = 0,
        occurred_at: str | None = None,
        sha256: str = "",
        object_path: str = "",
        tags: list[str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        spec = {
            "source_key": source_key,
            "title": title,
            "item_kind": item_kind,
            "channel": channel,
            "author": author,
            "relative_path": relative_path,
            "summary": summary,
            "content_text": content_text,
            "size": size,
            "occurred_at": occurred_at,
            "sha256": sha256,
            "object_path": object_path,
            "tags": tags or [],
            "extra": extra or {},
        }
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                res = self._record_item_in_tx(conn, watcher, spec)
                if res["created"]:
                    conn.commit()
                else:
                    conn.rollback()
                return res
            except sqlite3.IntegrityError:
                conn.rollback()
                digest = sha256 or hashlib.sha256(
                    f"{source_key}|{title}|{occurred_at or ''}|{(content_text or '')[:128000]}".encode("utf-8")
                ).hexdigest()
                row = conn.execute(
                    "SELECT id, version FROM items WHERE collection_id=? AND watcher_id=? AND source_key=? AND sha256=?",
                    (watcher["collection_id"], watcher["id"], source_key, digest),
                ).fetchone()
                if row:
                    return {"created": False, "id": row["id"], "version": row["version"]}
                raise
            finally:
                conn.close()

    def record_items_batch(
        self,
        watcher: dict[str, Any],
        specs: list[dict[str, Any]],
        *,
        chunk_size: int = 200,
    ) -> list[dict[str, Any]]:
        """Atomically record many items in chunked transactions (20-50x faster than per-item commits)."""
        if not specs:
            return []
        step = max(1, min(int(chunk_size or 200), 1000))
        results: list[dict[str, Any]] = []
        for idx in range(0, len(specs), step):
            chunk = specs[idx : idx + step]
            with self._write_lock:
                conn = self.connect()
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    chunk_res: list[dict[str, Any]] = []
                    for spec in chunk:
                        chunk_res.append(self._record_item_in_tx(conn, watcher, spec))
                    conn.commit()
                    results.extend(chunk_res)
                except sqlite3.IntegrityError:
                    conn.rollback()
                    # Fallback per-item within conflicting chunk to preserve partial idempotency
                    for spec in chunk:
                        conn.execute("BEGIN IMMEDIATE")
                        try:
                            r = self._record_item_in_tx(conn, watcher, spec)
                            if r["created"]:
                                conn.commit()
                            else:
                                conn.rollback()
                            results.append(r)
                        except sqlite3.IntegrityError:
                            conn.rollback()
                            results.append({"created": False, "id": "", "version": 1})
                finally:
                    conn.close()
        return results

    def append_item_ocr_text(self, item_id: str, ocr_text: str) -> dict[str, Any] | None:
        """Append asynchronous OCR text to an existing item and refresh its FTS5 index atomically."""
        clean = (ocr_text or "").strip()
        if not clean:
            return self.get_item(item_id)
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT id, title, channel, author, content_text, tags_json, user_note FROM items WHERE id=?",
                    (item_id,),
                ).fetchone()
                if not row:
                    conn.rollback()
                    return None
                prev_content = str(row["content_text"] or "")
                if "[OCR]" in prev_content and clean[:60] in prev_content:
                    conn.rollback()
                    return self.get_item(item_id)
                new_content = f"{prev_content}\n\n[OCR]\n{clean}".strip()[:128000]
                new_summary = new_content.replace("\n", " ").strip()[:320]
                try:
                    tags = json.loads(row["tags_json"] or "[]")
                except ValueError:
                    tags = []
                if "ocr" not in tags:
                    tags.append("ocr")
                conn.execute(
                    "UPDATE items SET content_text=?, summary=?, tags_json=? WHERE id=?",
                    (new_content, new_summary, json.dumps(tags, ensure_ascii=False), item_id),
                )
                self._upsert_fts(
                    conn,
                    item_id,
                    str(row["title"] or ""),
                    str(row["channel"] or ""),
                    str(row["author"] or ""),
                    new_content,
                    tags,
                    str(row["user_note"] or ""),
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_item(item_id)

    def maintain_database(self) -> dict[str, Any]:
        """Run safe online WAL checkpoint (TRUNCATE) and SQLite query-planner PRAGMA optimize."""
        def _db_sizes() -> dict[str, int]:
            return {
                "db_bytes": os.path.getsize(self.db_path) if os.path.isfile(self.db_path) else 0,
                "wal_bytes": os.path.getsize(self.db_path + "-wal") if os.path.isfile(self.db_path + "-wal") else 0,
                "shm_bytes": os.path.getsize(self.db_path + "-shm") if os.path.isfile(self.db_path + "-shm") else 0,
            }

        before = _db_sizes()
        with self._write_lock:
            conn = self.connect()
            try:
                chk = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                conn.execute("PRAGMA optimize")
            finally:
                conn.close()
        after = _db_sizes()
        return {
            "ok": True,
            "checkpoint": list(chk) if chk else [],
            "before": before,
            "after": after,
            "wal_reclaimed_bytes": max(0, before["wal_bytes"] - after["wal_bytes"]),
        }

    def get_item(self, item_id: str) -> dict[str, Any] | None:
        conn = self.connect()
        try:
            row = conn.execute(
                """
                SELECT i.*, c.name AS collection_name, c.category,
                       c.tags_json AS collection_tags_json,
                       w.name AS watcher_name, w.adapter
                FROM items i
                JOIN collections c ON c.id=i.collection_id
                JOIN watchers w ON w.id=i.watcher_id
                WHERE i.id=?
                """,
                (item_id,),
            ).fetchone()
            return self._item_row(row)
        finally:
            conn.close()

    def curate_item(self, item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Update user-facing organization metadata (starred, archived, tags, note, collection)."""
        current = self.get_item(item_id)
        if not current:
            raise AppError("Item not found", 404, "not_found")
        starred = bool(payload.get("starred", current["starred"]))
        archived = bool(payload.get("archived", current["archived"]))
        tags = clean_tags(payload.get("tags", current["tags"]))
        user_note = clean_text(payload.get("user_note", current.get("user_note", "")), "Note", 4000)
        collection_id = current["collection_id"]
        if "collection_id" in payload and payload["collection_id"] != collection_id:
            target_col = clean_text(payload["collection_id"], "Collection", 100, True)
            if not self.get_collection(target_col):
                raise AppError("Target collection does not exist", 404, "collection_missing")
            collection_id = target_col
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    """
                    UPDATE items
                    SET collection_id=?, starred=?, archived=?, tags_json=?, user_note=?
                    WHERE id=?
                    """,
                    (collection_id, int(starred), int(archived), json.dumps(tags, ensure_ascii=False), user_note, item_id),
                )
                self._upsert_fts(
                    conn,
                    item_id,
                    current["title"],
                    current.get("channel", ""),
                    current.get("author", ""),
                    current.get("content_text", ""),
                    tags,
                    user_note,
                )
                conn.commit()
            except sqlite3.IntegrityError:
                conn.rollback()
                raise AppError("Target collection already contains an identical item", 409, "duplicate_item")
            finally:
                conn.close()
        return self.get_item(item_id)  # type: ignore[return-value]

    def ensure_manual_watcher(self, collection_id: str) -> dict[str, Any]:
        """Return or create the hidden manual note watcher for a collection."""
        conn = self.connect()
        try:
            row = conn.execute(
                "SELECT id FROM watchers WHERE collection_id=? AND adapter='command' AND source='manual:note' LIMIT 1",
                (collection_id,),
            ).fetchone()
        finally:
            conn.close()
        if row:
            return self.get_watcher(row["id"])  # type: ignore[return-value]
        return self.create_watcher(
            {
                "name": "Quick Notes",
                "adapter": "command",
                "source": "manual:note",
                "collection_id": collection_id,
                "schedule_type": "manual",
                "enabled": False,
            }
        )

    def ensure_default_collection(self) -> dict[str, Any]:
        """Return the first collection or create the default Inbox collection on a fresh store."""
        cols = self.list_collections()
        if cols:
            return cols[0]
        return self.create_collection(
            {
                "name": "Inbox",
                "category": "General",
                "description": "Default inbox collection for newly gathered information.",
                "tags": ["inbox"],
                "sensitivity": "internal",
            }
        )

    def create_note_item(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Create a manual quick-capture note or saved digest directly inside a collection."""
        title = clean_text(payload.get("title"), "Title", 300, True)
        content = clean_text(payload.get("content_text", payload.get("content", "")), "Content", 128000, True)
        collection_id = clean_text(payload.get("collection_id"), "Collection", 100, False)
        if not collection_id:
            collection_id = self.ensure_default_collection()["id"]
        elif not self.get_collection(collection_id):
            raise AppError("Target collection does not exist", 404, "collection_missing")
        watcher = self.ensure_manual_watcher(collection_id)
        tags = clean_tags(payload.get("tags", ["note"]))
        if "note" not in tags:
            tags.append("note")
        channel = clean_text(payload.get("channel", "Quick Capture"), "Channel", 120)
        author = clean_text(payload.get("author", "Me"), "Author", 120)
        res = self.record_item(
            watcher,
            f"note:{uuid.uuid4().hex}",
            title,
            item_kind="note",
            channel=channel,
            author=author,
            content_text=content,
            size=len(content.encode("utf-8")),
            tags=tags,
            extra={"manual": True},
        )
        if payload.get("starred"):
            return self.curate_item(res["id"], {"starred": True})
        return self.get_item(res["id"])  # type: ignore[return-value]

    def bulk_curate_items(self, item_ids: list[str], action: str, value: Any = None) -> dict[str, Any]:
        """Apply a curation action across multiple items safely."""
        if not isinstance(item_ids, list) or not item_ids:
            raise AppError("Select at least one item")
        if len(item_ids) > 200:
            raise AppError("Bulk operation is limited to 200 items at once")
        updated = 0
        for raw_id in item_ids:
            item = self.get_item(str(raw_id))
            if not item:
                continue
            if action == "star":
                self.curate_item(item["id"], {"starred": True})
            elif action == "unstar":
                self.curate_item(item["id"], {"starred": False})
            elif action == "archive":
                self.curate_item(item["id"], {"archived": True})
            elif action == "unarchive":
                self.curate_item(item["id"], {"archived": False})
            elif action == "add_tag":
                new_tags = clean_tags(value)
                merged = list(item["tags"])
                for t in new_tags:
                    if t not in merged:
                        merged.append(t)
                self.curate_item(item["id"], {"tags": merged})
            elif action == "move":
                self.curate_item(item["id"], {"collection_id": str(value or "")})
            else:
                raise AppError(f"Unsupported bulk action: {action}")
            updated += 1
        return {"updated": updated, "action": action}

    def update_item_content(
        self, item_id: str, content_text: str, *, extra_tags: list[str] | None = None
    ) -> dict[str, Any]:
        """Update extracted text (e.g. from local OCR) and refresh FTS5 index."""
        current = self.get_item(item_id)
        if not current:
            raise AppError("Item not found", 404, "not_found")
        snippet = (content_text or "")[:128000]
        summary = snippet.replace("\n", " ").strip()[:320] or current.get("summary", "")
        merged_tags = list(current["tags"])
        for t in extra_tags or []:
            tag = clean_text(t, "Tag", 40)
            if tag and tag not in merged_tags:
                merged_tags.append(tag)
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    "UPDATE items SET content_text=?, summary=?, tags_json=? WHERE id=?",
                    (snippet, summary, json.dumps(merged_tags, ensure_ascii=False), item_id),
                )
                self._upsert_fts(
                    conn,
                    item_id,
                    current["title"],
                    current.get("channel", ""),
                    current.get("author", ""),
                    snippet,
                    merged_tags,
                    current.get("user_note", ""),
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_item(item_id)  # type: ignore[return-value]

    # ---------------- Saved Smart Views ----------------

    def list_saved_views(self) -> list[dict[str, Any]]:
        conn = self.connect()
        try:
            rows = conn.execute("SELECT * FROM saved_views ORDER BY created_at DESC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["filters"] = json.loads(d.pop("filters_json") or "{}")
                out.append(d)
            return out
        finally:
            conn.close()

    def create_saved_view(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = clean_text(payload.get("name"), "View name", 80, True)
        filters = payload.get("filters")
        if not isinstance(filters, dict):
            raise AppError("filters must be a JSON object")
        allowed_keys = ("preset", "query", "collection_id", "adapter", "item_kind", "tag", "since", "starred", "archived")
        clean_filters = {k: filters[k] for k in allowed_keys if k in filters and filters[k] not in ("", None)}
        view_id = new_id("view")
        ts = now_iso()
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    "INSERT INTO saved_views(id, name, filters_json, created_at) VALUES (?, ?, ?, ?)",
                    (view_id, name, json.dumps(clean_filters, ensure_ascii=False), ts),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                raise AppError("Saved view name already exists", 409, "duplicate_name")
            finally:
                conn.close()
        return {"id": view_id, "name": name, "filters": clean_filters, "created_at": ts}

    def delete_saved_view(self, view_id: str) -> None:
        with self._write_lock:
            conn = self.connect()
            try:
                cur = conn.execute("DELETE FROM saved_views WHERE id=?", (view_id,))
                conn.commit()
                if cur.rowcount == 0:
                    raise AppError("Saved view not found", 404, "not_found")
            finally:
                conn.close()

    def get_preferences(self) -> dict[str, Any]:
        conn = self.connect()
        try:
            row = conn.execute("SELECT value FROM metadata WHERE key='preferences'").fetchone()
            base = {
                "llm_endpoint": "",
                "llm_model": "",
                "default_digest_language": "zh",
                "default_decision_days": 90,
                "default_decision_mode": "offline",
                "offload_host": "",
                "offload_path": "",
            }
            if not row:
                return base
            loaded = json.loads(row["value"])
            if isinstance(loaded, dict):
                base.update(loaded)
            return base
        finally:
            conn.close()

    def save_preferences(self, payload: dict[str, Any]) -> dict[str, Any]:
        for forbidden in ("api_key", "key", "token", "secret", "password"):
            if any(k.lower() == forbidden for k in payload.keys()):
                raise AppError("Credentials must not be saved in preferences", 403, "secret_rejected")
        cur = self.get_preferences()
        endpoint = clean_text(payload.get("llm_endpoint", cur.get("llm_endpoint", "")), "LLM endpoint", 500)
        if endpoint and not (endpoint.startswith("http://") or endpoint.startswith("https://")):
            raise AppError("LLM endpoint must start with http:// or https://")
        model = clean_text(payload.get("llm_model", cur.get("llm_model", "")), "LLM model", 120)
        lang = clean_text(payload.get("default_digest_language", cur.get("default_digest_language", "zh")), "Language", 16)
        try:
            dec_days = int(payload.get("default_decision_days", cur.get("default_decision_days", 90)))
        except (TypeError, ValueError):
            dec_days = 90
        if dec_days not in (0, 7, 30, 90, 180):
            dec_days = 90
        dec_mode = str(payload.get("default_decision_mode", cur.get("default_decision_mode", "offline"))).strip().lower()
        if dec_mode not in ("offline", "llm"):
            dec_mode = "offline"
        offload_host = clean_text(payload.get("offload_host", cur.get("offload_host", "")), "Offload host", 160)
        offload_path = clean_text(payload.get("offload_path", cur.get("offload_path", "")), "Offload path", 320)
        prefs = {
            "llm_endpoint": endpoint.rstrip("/"),
            "llm_model": model,
            "default_digest_language": lang or "zh",
            "default_decision_days": dec_days,
            "default_decision_mode": dec_mode,
            "offload_host": offload_host,
            "offload_path": offload_path.rstrip("/"),
        }
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO metadata(key, value) VALUES ('preferences', ?)",
                    (json.dumps(prefs, ensure_ascii=False),),
                )
                conn.commit()
            finally:
                conn.close()
        return prefs

    def _build_item_where(
        self,
        *,
        collection_id: str = "",
        watcher_id: str = "",
        adapter: str = "",
        item_kind: str = "",
        channel: str = "",
        tag: str = "",
        query: str = "",
        starred: bool | None = None,
        archived: bool | None = False,
        since: str = "",
        only_latest: bool = True,
    ) -> tuple[str, list[Any]]:
        where = "WHERE 1=1"
        args: list[Any] = []
        if only_latest:
            where += " AND i.is_latest=1"
        if collection_id:
            where += " AND i.collection_id=?"
            args.append(collection_id)
        if watcher_id:
            where += " AND i.watcher_id=?"
            args.append(watcher_id)
        if adapter:
            where += " AND w.adapter=?"
            args.append(adapter)
        if item_kind:
            where += " AND i.item_kind=?"
            args.append(item_kind)
        if channel:
            where += " AND i.channel=?"
            args.append(channel)
        if tag:
            esc_tag = tag.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where += " AND i.tags_json LIKE ? ESCAPE '\\'"
            args.append(f'%"{esc_tag}"%')
        if starred is not None:
            where += " AND i.starred=?"
            args.append(int(starred))
        if archived is not None:
            where += " AND i.archived=?"
            args.append(int(archived))
        if since:
            since_val = now_dt().strftime("%Y-%m-%d") if since == "today" else since
            where += " AND COALESCE(i.occurred_at, i.collected_at) >= ?"
            args.append(since_val)
        if query:
            terms = [t for t in re.split(r"\s+", query.strip()) if t][:8]
            for term in terms:
                esc_term = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                like = f"%{esc_term}%"
                clauses: list[str] = []
                # Prefer trigram FTS5 for >=3-char substrings (fast CJK + Latin substring search!)
                if self._trigram_enabled and len(term) >= 3:
                    safe_tri = '"' + term.replace('"', '""') + '"'
                    clauses.append("i.id IN (SELECT item_id FROM items_fts_trigram WHERE items_fts_trigram MATCH ?)")
                    args.append(safe_tri)
                if self._fts_enabled:
                    fts_expr = _escape_fts_query(term)
                    if fts_expr:
                        clauses.append("i.id IN (SELECT item_id FROM items_fts WHERE items_fts MATCH ?)")
                        args.append(fts_expr)
                # Always keep LIKE fallback for 1-2 char CJK terms or punctuation queries
                if not clauses or len(term) < 3:
                    clauses.extend(
                        [
                            "i.title LIKE ? ESCAPE '\\'",
                            "i.channel LIKE ? ESCAPE '\\'",
                            "i.author LIKE ? ESCAPE '\\'",
                            "i.user_note LIKE ? ESCAPE '\\'",
                            "i.tags_json LIKE ? ESCAPE '\\'",
                            "i.content_text LIKE ? ESCAPE '\\'",
                        ]
                    )
                    args.extend([like] * 6)
                where += " AND (" + " OR ".join(clauses) + ")"
        return where, args

    def count_items(
        self,
        *,
        collection_id: str = "",
        watcher_id: str = "",
        adapter: str = "",
        item_kind: str = "",
        channel: str = "",
        tag: str = "",
        query: str = "",
        starred: bool | None = None,
        archived: bool | None = False,
        since: str = "",
        only_latest: bool = True,
    ) -> int:
        where, args = self._build_item_where(
            collection_id=collection_id,
            watcher_id=watcher_id,
            adapter=adapter,
            item_kind=item_kind,
            channel=channel,
            tag=tag,
            query=query,
            starred=starred,
            archived=archived,
            since=since,
            only_latest=only_latest,
        )
        sql = f"""
            SELECT COUNT(*)
            FROM items i
            JOIN collections c ON c.id=i.collection_id
            JOIN watchers w ON w.id=i.watcher_id
            {where}
        """
        conn = self.connect()
        try:
            return int(conn.execute(sql, args).fetchone()[0])
        finally:
            conn.close()

    def list_items(
        self,
        *,
        collection_id: str = "",
        watcher_id: str = "",
        adapter: str = "",
        item_kind: str = "",
        channel: str = "",
        tag: str = "",
        query: str = "",
        starred: bool | None = None,
        archived: bool | None = False,
        since: str = "",
        include_content: bool = False,
        only_latest: bool = True,
        limit: int = 200,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        cols = (
            "i.id, i.collection_id, i.watcher_id, i.item_kind, i.source_key, i.title, "
            "i.channel, i.author, i.relative_path, i.summary, i.size, i.occurred_at, "
            "i.sha256, i.object_path, i.version, i.tags_json, i.extra_json, "
            "i.starred, i.archived, i.is_latest, i.user_note, i.collected_at"
        )
        if include_content:
            cols += ", i.content_text"
        where, args = self._build_item_where(
            collection_id=collection_id,
            watcher_id=watcher_id,
            adapter=adapter,
            item_kind=item_kind,
            channel=channel,
            tag=tag,
            query=query,
            starred=starred,
            archived=archived,
            since=since,
            only_latest=only_latest,
        )
        sql = f"""
            SELECT {cols}, c.name AS collection_name, c.category,
                   c.tags_json AS collection_tags_json,
                   w.name AS watcher_name, w.adapter
            FROM items i
            JOIN collections c ON c.id=i.collection_id
            JOIN watchers w ON w.id=i.watcher_id
            {where}
            ORDER BY COALESCE(i.occurred_at, i.collected_at) DESC, i.collected_at DESC
            LIMIT ? OFFSET ?
        """
        args.append(max(1, min(int(limit), 2000)))
        args.append(max(0, int(offset)))
        conn = self.connect()
        try:
            rows = conn.execute(sql, args).fetchall()
            return [self._item_row(row) for row in rows if row is not None]  # type: ignore[misc]
        finally:
            conn.close()

    def get_channel_context(
        self,
        watcher_id: str,
        channel: str,
        occurred_at: str,
        *,
        before: int = 2,
        after: int = 4,
        max_minutes: int = 25,
    ) -> list[dict[str, Any]]:
        """Return chronological same-channel messages immediately surrounding an anchor message.

        When ``max_minutes <= 0``, climbs strictly by chronological order without a time cap.
        """
        if not watcher_id or not channel or not occurred_at:
            return []
        use_window = int(max_minutes or 0) > 0
        lo_iso = ""
        hi_iso = ""
        if use_window:
            try:
                anchor_dt = dt.datetime.fromisoformat(occurred_at)
            except ValueError:
                return []
            lo_iso = (anchor_dt - dt.timedelta(minutes=int(max_minutes))).isoformat(timespec="seconds")
            hi_iso = (anchor_dt + dt.timedelta(minutes=int(max_minutes))).isoformat(timespec="seconds")
        cols = (
            "i.id, i.collection_id, i.watcher_id, i.item_kind, i.source_key, i.title, "
            "i.channel, i.author, i.relative_path, i.summary, i.content_text, i.size, "
            "i.occurred_at, i.sha256, i.object_path, i.version, i.tags_json, i.extra_json, "
            "i.starred, i.archived, i.is_latest, i.user_note, i.collected_at, "
            "c.name AS collection_name, c.category, c.tags_json AS collection_tags_json, "
            "w.name AS watcher_name, w.adapter"
        )
        base_join = (
            f"SELECT {cols} FROM items i "
            "JOIN collections c ON c.id=i.collection_id "
            "JOIN watchers w ON w.id=i.watcher_id "
            "WHERE i.is_latest=1 AND i.archived=0 AND i.watcher_id=? AND i.channel=?"
        )
        lim_before = max(0, min(int(before), 80))
        lim_after = max(1, min(int(after) + 1, 81))
        conn = self.connect()
        try:
            if use_window:
                prev_rows = conn.execute(
                    f"{base_join} AND i.occurred_at >= ? AND i.occurred_at < ? ORDER BY i.occurred_at DESC LIMIT ?",
                    (watcher_id, channel, lo_iso, occurred_at, lim_before),
                ).fetchall()
                next_rows = conn.execute(
                    f"{base_join} AND i.occurred_at >= ? AND i.occurred_at <= ? ORDER BY i.occurred_at ASC LIMIT ?",
                    (watcher_id, channel, occurred_at, hi_iso, lim_after),
                ).fetchall()
            else:
                prev_rows = conn.execute(
                    f"{base_join} AND i.occurred_at < ? ORDER BY i.occurred_at DESC LIMIT ?",
                    (watcher_id, channel, occurred_at, lim_before),
                ).fetchall()
                next_rows = conn.execute(
                    f"{base_join} AND i.occurred_at >= ? ORDER BY i.occurred_at ASC LIMIT ?",
                    (watcher_id, channel, occurred_at, lim_after),
                ).fetchall()
            combined = list(reversed(prev_rows)) + list(next_rows)
            seen: set[str] = set()
            result: list[dict[str, Any]] = []
            for r in combined:
                item = self._item_row(r)
                if item and item["id"] not in seen:
                    seen.add(item["id"])
                    result.append(item)
            return result
        finally:
            conn.close()

    def find_related_items(self, item_id: str, limit: int = 6) -> list[dict[str, Any]]:
        """DEVONthink-style 'See Also': surface top related items across all sources via tags + FTS/trigram."""
        source = self.get_item(item_id)
        if not source:
            raise AppError("Item not found", 404, "not_found")
        generic_tags = {"file", "note", "http", "email", "probe", "ocr", "pdf", "office", "test", "digest", "offline", "llm", "clipboard", "media", "attachment"}
        sig_tags = [t for t in (source.get("tags") or []) if t.lower() not in generic_tags]

        # Extract informative terms from title + summary (CJK 2-4 char spans and Latin words >= 4 chars)
        text_pool = f"{source.get('title', '')} {source.get('summary', '')[:240]}"
        raw_terms: list[str] = []
        for m in re.findall(r"[\u4e00-\u9fff]{2,4}|[A-Za-z0-9][A-Za-z0-9_-]{3,24}", text_pool):
            low = m.lower()
            if low in ("http", "https", "dingwatch", "item", "file", "note", "untitled", "quote"):
                continue
            if m not in raw_terms:
                raw_terms.append(m)
            if len(raw_terms) >= 6:
                break

        scores: dict[str, float] = {}
        reasons: dict[str, list[str]] = {}
        candidates: dict[str, dict[str, Any]] = {}

        def _add_hit(it: dict[str, Any], pts: float, why: str) -> None:
            iid = it["id"]
            if iid == item_id:
                return
            candidates[iid] = it
            scores[iid] = scores.get(iid, 0.0) + pts
            rlist = reasons.setdefault(iid, [])
            if why not in rlist:
                rlist.append(why)

        for tag in sig_tags[:4]:
            for hit in self.list_items(tag=tag, archived=False, limit=12):
                _add_hit(hit, 3.0, f"Tag: {tag}")

        for term in raw_terms[:5]:
            for hit in self.list_items(query=term, archived=False, limit=10):
                _add_hit(hit, 2.0 if len(term) >= 3 else 1.2, f"Keyword: {term}")

        if source.get("channel"):
            for hit in self.list_items(channel=source["channel"], archived=False, limit=8):
                _add_hit(hit, 0.8, f"Channel: {source['channel']}")

        ranked = sorted(
            scores.items(),
            key=lambda kv: (-kv[1], candidates[kv[0]].get("occurred_at") or ""),
        )[: max(1, min(int(limit), 20))]

        out: list[dict[str, Any]] = []
        for iid, sc in ranked:
            entry = dict(candidates[iid])
            entry["relevance_score"] = round(sc, 2)
            entry["relevance_reasons"] = reasons.get(iid, [])[:3]
            out.append(entry)
        return out

    def preview_orphan_blobs(self) -> dict[str, Any]:
        """Read-only scan of objects/ to find unreferenced blobs (never deletes anything)."""
        conn = self.connect()
        try:
            refs = {
                os.path.realpath(os.path.join(self.root, r[0]))
                for r in conn.execute("SELECT DISTINCT object_path FROM items WHERE object_path != ''").fetchall()
                if r[0]
            }
        finally:
            conn.close()

        orphans: list[dict[str, Any]] = []
        total_bytes = 0
        total_files = 0
        if os.path.isdir(self.objects_dir):
            for dirpath, _dirnames, filenames in os.walk(self.objects_dir):
                for fname in filenames:
                    if fname.startswith(".incoming-"):
                        continue
                    full = os.path.realpath(os.path.join(dirpath, fname))
                    if not path_within(full, self.objects_dir) or not os.path.isfile(full):
                        continue
                    total_files += 1
                    if full not in refs:
                        try:
                            sz = os.path.getsize(full)
                        except OSError:
                            sz = 0
                        total_bytes += sz
                        orphans.append({"path": os.path.relpath(full, self.root), "size": sz})
        return {
            "total_objects": total_files,
            "referenced_objects": len(refs),
            "orphan_count": len(orphans),
            "orphan_bytes": total_bytes,
            "samples": orphans[:20],
        }

    def gc_orphan_blobs(self, *, confirm: bool = False) -> dict[str, Any]:
        """Delete ONLY unreferenced orphan files inside objects/ after explicit user confirmation."""
        if not confirm:
            raise AppError("Explicit confirmation (confirm=true) is required before deleting orphan blobs", 400, "confirm_required")
        with self._write_lock:
            preview = self.preview_orphan_blobs()
            conn = self.connect()
            try:
                refs = {
                    os.path.realpath(os.path.join(self.root, r[0]))
                    for r in conn.execute("SELECT DISTINCT object_path FROM items WHERE object_path != ''").fetchall()
                    if r[0]
                }
            finally:
                conn.close()
            removed = 0
            freed = 0
            if os.path.isdir(self.objects_dir):
                for dirpath, _dirnames, filenames in os.walk(self.objects_dir):
                    for fname in filenames:
                        if fname.startswith(".incoming-"):
                            continue
                        full = os.path.realpath(os.path.join(dirpath, fname))
                        if not path_within(full, self.objects_dir) or not os.path.isfile(full):
                            continue
                        if full not in refs:
                            try:
                                sz = os.path.getsize(full)
                                os.unlink(full)
                                removed += 1
                                freed += sz
                            except OSError:
                                continue
            return {"removed": removed, "freed_bytes": freed, "before": preview}

    def items_for_backup(self, collection_id: str) -> list[dict[str, Any]]:
        conn = self.connect()
        try:
            rows = conn.execute(
                "SELECT * FROM items WHERE collection_id=? ORDER BY source_key, version",
                (collection_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    # ---------------- Backups & Policies ----------------

    def create_backup(self, collection_id: str, path: str) -> str:
        backup_id = new_id("bak")
        manifest_path = os.path.join(path, "manifest.json")
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    """
                    INSERT INTO backups(id, collection_id, path, manifest_path, created_at, status)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (backup_id, collection_id, path, manifest_path, now_iso(), "running"),
                )
                conn.commit()
            finally:
                conn.close()
        return backup_id

    def finish_backup(
        self,
        backup_id: str,
        status: str,
        file_count: int = 0,
        total_bytes: int = 0,
        manifest_sha256: str | None = None,
        error: str | None = None,
    ) -> None:
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    """
                    UPDATE backups
                    SET status=?, file_count=?, total_bytes=?, manifest_sha256=?, error=?
                    WHERE id=?
                    """,
                    (status, file_count, total_bytes, manifest_sha256, error, backup_id),
                )
                conn.commit()
            finally:
                conn.close()

    def get_backup(self, backup_id: str) -> dict[str, Any] | None:
        conn = self.connect()
        try:
            row = conn.execute("SELECT * FROM backups WHERE id=?", (backup_id,)).fetchone()
            return self._row(row)
        finally:
            conn.close()

    def list_backups(self) -> list[dict[str, Any]]:
        conn = self.connect()
        try:
            rows = conn.execute(
                """
                SELECT b.*,
                       CASE WHEN b.collection_id='all' THEN 'All Collections' ELSE c.name END AS collection_name
                FROM backups b
                LEFT JOIN collections c ON c.id=b.collection_id
                ORDER BY b.created_at DESC
                """
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def save_backup_policy(self, payload: dict[str, Any]) -> dict[str, Any]:
        collection_id = clean_text(payload.get("collection_id"), "Collection", 100, True)
        if not self.get_collection(collection_id):
            raise AppError("Collection not found", 404, "not_found")
        target = resolve_path(payload.get("target"), "Backup directory")
        try:
            interval = int(payload.get("interval_minutes", 1440))
        except (TypeError, ValueError):
            raise AppError("Invalid backup interval")
        if not 15 <= interval <= 43200:
            raise AppError("Backup interval must be between 15 minutes and 30 days")
        enabled = bool(payload.get("enabled", True))
        following = next_run("interval", interval) if enabled else None
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    """
                    INSERT INTO backup_policies(collection_id, target, interval_minutes, enabled, next_run_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(collection_id) DO UPDATE SET
                        target=excluded.target,
                        interval_minutes=excluded.interval_minutes,
                        enabled=excluded.enabled,
                        next_run_at=excluded.next_run_at,
                        updated_at=excluded.updated_at
                    """,
                    (collection_id, target, interval, int(enabled), following, now_iso()),
                )
                conn.commit()
            finally:
                conn.close()
        return {
            "collection_id": collection_id,
            "target": target,
            "interval_minutes": interval,
            "enabled": enabled,
            "next_run_at": following,
        }

    def due_backup_policies(self, moment: dt.datetime | None = None) -> list[dict[str, Any]]:
        timestamp = (moment or now_dt()).isoformat(timespec="seconds")
        conn = self.connect()
        try:
            rows = conn.execute(
                """
                SELECT collection_id, target FROM backup_policies
                WHERE enabled=1 AND next_run_at IS NOT NULL AND next_run_at<=?
                ORDER BY next_run_at
                """,
                (timestamp,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def mark_backup_policy_run(self, collection_id: str) -> None:
        with self._write_lock:
            conn = self.connect()
            try:
                row = conn.execute(
                    "SELECT interval_minutes, enabled FROM backup_policies WHERE collection_id=?",
                    (collection_id,),
                ).fetchone()
                if row:
                    following = next_run("interval", row["interval_minutes"]) if row["enabled"] else None
                    conn.execute(
                        "UPDATE backup_policies SET next_run_at=?, updated_at=? WHERE collection_id=?",
                        (following, now_iso(), collection_id),
                    )
                    conn.commit()
            finally:
                conn.close()

    def task_snapshot(self, collection_id: str | None = None) -> dict[str, Any]:
        conn = self.connect()
        try:
            if collection_id:
                collections = conn.execute("SELECT * FROM collections WHERE id=?", (collection_id,)).fetchall()
                watchers = conn.execute("SELECT * FROM watchers WHERE collection_id=?", (collection_id,)).fetchall()
                items = conn.execute("SELECT * FROM items WHERE collection_id=?", (collection_id,)).fetchall()
            else:
                collections = conn.execute("SELECT * FROM collections").fetchall()
                watchers = conn.execute("SELECT * FROM watchers").fetchall()
                items = conn.execute("SELECT * FROM items").fetchall()
            return {
                "collections": [dict(row) for row in collections],
                "watchers": [dict(row) for row in watchers],
                "items": [dict(row) for row in items],
                "exported_at": now_iso(),
                "schema_version": SCHEMA_VERSION,
            }
        finally:
            conn.close()

    def sqlite_snapshot(self, destination: str, collection_id: str | None = None) -> None:
        """Create a consistent SQLite backup; when collection_id is set, isolate only that collection."""
        with self._write_lock:
            source = self.connect()
            target = sqlite3.connect(destination)
            try:
                if not collection_id or collection_id == "all":
                    source.backup(target)
                    target.commit()
                else:
                    # Strictly isolated per-collection SQLite export (prevents cross-collection leakage)
                    snap = self.task_snapshot(collection_id)
                    target.executescript(
                        """
                        CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                        CREATE TABLE collections (
                            id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
                            description TEXT NOT NULL, tags_json TEXT NOT NULL, rules_json TEXT NOT NULL,
                            sensitivity TEXT NOT NULL, retention_days INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                        );
                        CREATE TABLE watchers (
                            id TEXT PRIMARY KEY, name TEXT NOT NULL, adapter TEXT NOT NULL, source TEXT NOT NULL,
                            config_json TEXT NOT NULL, collection_id TEXT NOT NULL, schedule_type TEXT NOT NULL,
                            interval_minutes INTEGER, daily_time TEXT, stale_minutes INTEGER, enabled INTEGER NOT NULL,
                            max_bytes INTEGER NOT NULL, next_run_at TEXT, last_run_at TEXT, last_status TEXT,
                            last_error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                        );
                        CREATE TABLE items (
                            id TEXT PRIMARY KEY, collection_id TEXT NOT NULL, watcher_id TEXT NOT NULL,
                            item_kind TEXT NOT NULL, source_key TEXT NOT NULL, title TEXT NOT NULL,
                            channel TEXT NOT NULL, author TEXT NOT NULL, relative_path TEXT NOT NULL,
                            summary TEXT NOT NULL, content_text TEXT NOT NULL, size INTEGER NOT NULL,
                            occurred_at TEXT, sha256 TEXT NOT NULL, object_path TEXT NOT NULL,
                            version INTEGER NOT NULL, tags_json TEXT NOT NULL, extra_json TEXT NOT NULL,
                            starred INTEGER NOT NULL, archived INTEGER NOT NULL, is_latest INTEGER NOT NULL DEFAULT 1,
                            user_note TEXT NOT NULL, collected_at TEXT NOT NULL
                        );
                        """
                    )
                    target.execute("INSERT INTO metadata VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
                    target.execute("INSERT INTO metadata VALUES ('isolated_collection_id', ?)", (collection_id,))
                    for table_name in ("collections", "watchers", "items"):
                        rows = snap.get(table_name) or []
                        if not rows:
                            continue
                        cols = list(rows[0].keys())
                        placeholders = ",".join("?" for _ in cols)
                        col_sql = ",".join(f'"{c}"' for c in cols)
                        target.executemany(
                            f'INSERT INTO "{table_name}" ({col_sql}) VALUES ({placeholders})',
                            [tuple(r[c] for c in cols) for r in rows],
                        )
                    target.commit()
            finally:
                target.close()
                source.close()
        os.chmod(destination, 0o600)

    def overview(self) -> dict[str, Any]:
        conn = self.connect()
        try:
            by_adapter = {
                row["adapter"]: row["cnt"]
                for row in conn.execute(
                    "SELECT adapter, COUNT(*) AS cnt FROM watchers GROUP BY adapter"
                ).fetchall()
            }
            by_kind = {
                row["item_kind"]: row["cnt"]
                for row in conn.execute(
                    "SELECT item_kind, COUNT(*) AS cnt FROM items WHERE archived=0 GROUP BY item_kind"
                ).fetchall()
            }
            return {
                "watchers": conn.execute("SELECT COUNT(*) FROM watchers").fetchone()[0],
                "enabled_watchers": conn.execute("SELECT COUNT(*) FROM watchers WHERE enabled=1").fetchone()[0],
                "collections": conn.execute("SELECT COUNT(*) FROM collections").fetchone()[0],
                "items": conn.execute("SELECT COUNT(*) FROM items WHERE archived=0 AND is_latest=1").fetchone()[0],
                "starred_items": conn.execute("SELECT COUNT(*) FROM items WHERE starred=1 AND archived=0 AND is_latest=1").fetchone()[0],
                "bytes": conn.execute("SELECT COALESCE(SUM(size), 0) FROM items").fetchone()[0],
                "backups": conn.execute("SELECT COUNT(*) FROM backups").fetchone()[0],
                "verified_backups": conn.execute("SELECT COUNT(*) FROM backups WHERE status='verified'").fetchone()[0],
                "failed_runs": conn.execute(
                    "SELECT COUNT(*) FROM runs WHERE status IN ('failed', 'partial')"
                ).fetchone()[0],
                "by_adapter": by_adapter,
                "by_kind": by_kind,
                "fts_enabled": self._fts_enabled,
                "trigram_enabled": self._trigram_enabled,
                "recent_runs": [
                    self._run_row(row)
                    for row in conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT 10").fetchall()
                ],
                "disk": disk_info(self.root),
                "data_root": self.root,
                "server_time": now_iso(),
            }
        finally:
            conn.close()
