#!/usr/bin/env python3
"""Adapter registry and unified CollectorEngine dispatcher."""

from __future__ import annotations

from typing import Any

from ..store import AppError, AppStore
from .base import BaseAdapter, ObjectIngestor
from .command_probe import CommandProbeAdapter
from .feishu import FeishuAdapter
from .http_source import HttpAdapter
from .imap_mail import ImapMailAdapter
from .local_dir import LocalDirAdapter
from .mail_emlx import MailEmlxAdapter
from .oauth_mail import OAuthMailAdapter

_CORE_ADAPTER_CLASSES: tuple[type[BaseAdapter], ...] = (
    LocalDirAdapter,
    HttpAdapter,
    MailEmlxAdapter,
    CommandProbeAdapter,
    ImapMailAdapter,
    FeishuAdapter,
    OAuthMailAdapter,
)

_EXTRA_ADAPTER_CLASSES: tuple[type[BaseAdapter], ...] = ()

ADAPTER_CLASSES: tuple[type[BaseAdapter], ...] = _CORE_ADAPTER_CLASSES + _EXTRA_ADAPTER_CLASSES


class CollectorEngine:
    """Dispatches watcher runs and source tests across all registered adapters."""

    def __init__(self, store: AppStore) -> None:
        self.store = store
        self.objects = ObjectIngestor(store)
        self.adapters: dict[str, BaseAdapter] = {cls.name: cls(store, self.objects) for cls in ADAPTER_CLASSES}

    def list_adapters(self) -> list[dict[str, str]]:
        return [
            {"name": a.name, "label": a.label, "description": a.description}
            for a in self.adapters.values()
        ]

    def _get(self, name: str) -> BaseAdapter:
        adapter = self.adapters.get(name)
        if not adapter:
            raise AppError(f"Unsupported adapter: {name}")
        return adapter

    def test_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        adapter = self._get(str(payload.get("adapter") or ""))
        return adapter.test_source(payload)

    def run_watcher(self, watcher_id: str, *, confirm_large: bool = False) -> dict[str, Any]:
        watcher = self.store.get_watcher(watcher_id)
        if not watcher:
            raise AppError("Watcher not found", 404, "not_found")
        adapter = self._get(watcher["adapter"])
        with self.store.coordinator.run("collect:" + watcher_id):
            run_id = self.store.start_run("collect", watcher_id)
            stats: dict[str, Any] = {}
            status = "success"
            error: str | None = None
            try:
                status, stats, error = adapter.collect(watcher, confirm_large=confirm_large)
            except AppError as exc:
                status = "failed"
                error = exc.message
            except Exception as exc:
                status = "failed"
                error = f"Internal error: {type(exc).__name__}"
            self.store.finish_run(run_id, status, stats, error)
            self.store.mark_watcher_run(watcher_id, status, error)
            return {"run_id": run_id, "watcher_id": watcher_id, "status": status, "stats": stats, "error": error}
