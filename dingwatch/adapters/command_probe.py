#!/usr/bin/env python3
"""Generic local script / command probe adapter (no shell=True, streaming cap, JSON/JSONL/text ingestion)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shlex
import subprocess
import time
from typing import Any

from ..store import AppError, assert_write_allowed, local_tz
from .base import BaseAdapter, classify_tags, sanitized_subprocess_env

DEFAULT_TIMEOUT_SECONDS = 60
MAX_TIMEOUT_SECONDS = 300


def parse_command_argv(source: str) -> list[str]:
    argv = shlex.split(source or "")
    if not argv:
        raise AppError("Command source cannot be empty")
    return argv


def _normalize_timestamp(val: Any) -> str | None:
    if val is None or val == "":
        return None
    tz = local_tz()
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        ts = float(val)
        if ts > 10**12:
            ts /= 1000.0
        try:
            return dt.datetime.fromtimestamp(ts, tz=tz).isoformat(timespec="seconds")
        except (OverflowError, OSError, ValueError):
            return None
    s = str(val).strip()
    if not s:
        return None
    if s.isdigit():
        return _normalize_timestamp(int(s))
    try:
        parsed = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=tz)
        return parsed.astimezone(tz).isoformat(timespec="seconds")
    except ValueError:
        return None


def _run_bounded(argv: list[str], *, max_bytes: int, timeout: int, env: dict[str, str]) -> tuple[int, bytes, bytes]:
    """Run subprocess without shell and enforce a streaming stdout cap so unbounded output cannot OOM."""
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False, env=env)
    assert proc.stdout is not None and proc.stderr is not None
    chunks: list[bytes] = []
    total = 0
    deadline = time.monotonic() + timeout
    try:
        while True:
            if time.monotonic() > deadline:
                proc.kill()
                proc.wait(timeout=5)
                raise AppError(f"Command timed out after {timeout}s", 504, "command_timeout")
            chunk = proc.stdout.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                proc.kill()
                proc.wait(timeout=5)
                raise AppError("Command output exceeds watcher size limit", 413, "size_limit")
            chunks.append(chunk)
        remaining = max(0.5, deadline - time.monotonic())
        err_bytes = proc.stderr.read(65536)
        rc = proc.wait(timeout=remaining)
        return rc, b"".join(chunks), err_bytes
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
        raise AppError(f"Command timed out after {timeout}s", 504, "command_timeout")
    finally:
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream is not None:
                    stream.close()
            except OSError:
                pass


class CommandProbeAdapter(BaseAdapter):
    name = "command"
    label = "Custom Command / Probe"
    description = (
        "Run a local script/CLI without shell expansion (with streaming output cap and DINGWATCH_SINCE cursor) "
        "and ingest JSON, JSONL, or plain-text output as structured items."
    )

    def test_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        argv = parse_command_argv(payload.get("source") or "")
        return {
            "ok": True,
            "adapter": self.name,
            "argv": argv,
            "note": "Command syntax validated (dry-run does not execute arbitrary commands automatically).",
        }

    def collect(
        self, watcher: dict[str, Any], *, confirm_large: bool = False
    ) -> tuple[str, dict[str, Any], str | None]:
        argv = parse_command_argv(watcher["source"])
        cfg = watcher.get("config") or {}
        timeout = max(5, min(int(cfg.get("timeout_seconds") or DEFAULT_TIMEOUT_SECONDS), MAX_TIMEOUT_SECONDS))
        fmt = str(cfg.get("format") or "auto").lower()

        env = sanitized_subprocess_env()
        if watcher.get("last_success_at"):
            env["DINGWATCH_SINCE"] = str(watcher["last_success_at"])
        env["DINGWATCH_WATCHER_ID"] = str(watcher["id"])

        try:
            rc, out_bytes, err_bytes = _run_bounded(argv, max_bytes=int(watcher["max_bytes"]), timeout=timeout, env=env)
        except FileNotFoundError:
            raise AppError(f"Executable not found: {argv[0]}", 404, "command_not_found")

        if rc != 0:
            err_tail = (err_bytes or out_bytes).decode("utf-8", errors="replace").strip()[:300]
            raise AppError(f"Command exited with code {rc}: {err_tail}", 502, "command_failed")

        assert_write_allowed(self.store.root, len(out_bytes), confirm_large)
        raw = out_bytes.decode("utf-8", errors="replace")

        records = self._parse_records(raw, fmt, watcher["name"])
        stats = {"scanned": len(records), "added": 0, "duplicates": 0, "failed": 0, "bytes": 0}
        for idx, rec in enumerate(records):
            title = str(rec.get("title") or f"{watcher['name']} #{idx + 1}")
            content = str(rec.get("content") or "")
            source_key = str(rec.get("source_key") or f"cmd:{hashlib.sha256((title + '|' + content).encode()).hexdigest()[:16]}")
            channel = str(rec.get("channel") or watcher["name"])
            author = str(rec.get("author") or "")
            occurred_at = _normalize_timestamp(rec.get("occurred_at"))
            extra = rec.get("extra") if isinstance(rec.get("extra"), dict) else {}
            tags = classify_tags(
                watcher,
                title,
                channel,
                content[:500],
                extra_tags=["probe", *(rec.get("tags") or [])],
            )
            res = self.store.record_item(
                watcher,
                source_key,
                title,
                item_kind="event",
                channel=channel,
                author=author,
                content_text=content,
                size=len(content.encode("utf-8")),
                occurred_at=occurred_at,
                tags=tags,
                extra=extra,
            )
            if res["created"]:
                stats["added"] += 1
                stats["bytes"] += len(content.encode("utf-8"))
            else:
                stats["duplicates"] += 1
        return "success", stats, None

    def _parse_records(self, raw: str, fmt: str, default_title: str) -> list[dict[str, Any]]:
        stripped = raw.strip()
        if not stripped:
            return []
        if fmt in ("auto", "json"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [self._coerce_dict(r, default_title) for r in parsed]
                if isinstance(parsed, dict):
                    if isinstance(parsed.get("items"), list):
                        return [self._coerce_dict(r, default_title) for r in parsed["items"]]
                    return [self._coerce_dict(parsed, default_title)]
            except ValueError:
                if fmt == "json":
                    raise AppError("Command output is not valid JSON", 502, "invalid_json")
        if fmt in ("auto", "jsonl"):
            lines = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
            if fmt == "jsonl" and not all(ln.startswith("{") for ln in lines):
                raise AppError("Command output contains non-JSONL line", 502, "invalid_json")
            if lines and all(ln.startswith("{") for ln in lines):
                out = []
                for ln in lines:
                    try:
                        out.append(self._coerce_dict(json.loads(ln), default_title))
                    except ValueError:
                        if fmt == "jsonl":
                            raise AppError("Command output contains invalid JSONL line", 502, "invalid_json")
                        out = []
                        break
                if out:
                    return out
        return [{"title": default_title, "content": stripped}]

    @staticmethod
    def _coerce_dict(obj: Any, default_title: str) -> dict[str, Any]:
        if not isinstance(obj, dict):
            return {"title": default_title, "content": str(obj)}
        return {
            "title": obj.get("title") or obj.get("name") or obj.get("subject") or default_title,
            "content": obj.get("content") or obj.get("body") or obj.get("message") or json.dumps(obj, ensure_ascii=False),
            "source_key": obj.get("source_key") or obj.get("id"),
            "channel": obj.get("channel") or obj.get("source"),
            "author": obj.get("author") or obj.get("sender"),
            "occurred_at": obj.get("occurred_at") or obj.get("timestamp") or obj.get("time"),
            "tags": obj.get("tags") if isinstance(obj.get("tags"), list) else [],
            "extra": obj,
        }
