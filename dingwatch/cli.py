#!/usr/bin/env python3
"""Unified CLI for DingWatch (serve, mcp, overview, search, run, backup)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from . import APP_NAME, DEFAULT_PORT, __version__
from .adapters import CollectorEngine
from .backup import BackupEngine
from . import edition
from .mcp_server import run_stdio_mcp
from .server import build_server, default_data_dir, default_web_root, serve
from .store import AppError, AppStore


def _print_json(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dingwatch",
        description=f"{APP_NAME} v{__version__} — Local-first information watcher, Vision OCR & stdio MCP hub",
    )
    parser.add_argument("--data-dir", default=default_data_dir(), help="Local DingWatch data directory")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # serve
    p_serve = sub.add_parser("serve", help="Run local HTTP server & WebUI on 127.0.0.1")
    p_serve.add_argument("--port", type=int, default=int(os.environ.get("DINGWATCH_PORT", str(DEFAULT_PORT))))
    p_serve.add_argument("--web-root", default=default_web_root())
    p_serve.add_argument(
        "--auto-port",
        action="store_true",
        help="Automatically fall back to the next free localhost port if busy",
    )

    # mcp
    sub.add_parser("mcp", help="Run zero-dependency stdio MCP server for AI agents")

    # overview
    sub.add_parser("overview", help="Show local store overview JSON")

    # search
    p_search = sub.add_parser("search", help="Full-text FTS5 search across collected items")
    p_search.add_argument("query", nargs="?", default="")
    p_search.add_argument("--adapter", default="")
    p_search.add_argument("--kind", default="")
    p_search.add_argument("--tag", default="")
    p_search.add_argument("--limit", type=int, default=30)

    # run
    p_run = sub.add_parser("run", help="Run a specific watcher or all enabled watchers")
    p_run.add_argument("watcher_id", nargs="?", default="all")

    # backup
    p_bak = sub.add_parser("backup", help="Create a verified local snapshot backup")
    p_bak.add_argument("--collection", default="all")
    p_bak.add_argument("--target", default="")



    args = parser.parse_args(argv)

    try:
        if args.cmd == "serve":
            srv = build_server(args.data_dir, args.web_root, args.port, auto_port=bool(args.auto_port))
            serve(srv)
            return 0

        if args.cmd == "mcp":
            return run_stdio_mcp(args.data_dir)



        store = AppStore(args.data_dir)
        if args.cmd == "overview":
            _print_json(store.overview())
            return 0
        if args.cmd == "search":
            items = store.list_items(
                query=args.query,
                adapter=args.adapter,
                item_kind=args.kind,
                tag=args.tag,
                limit=args.limit,
            )
            _print_json({"count": len(items), "items": items})
            return 0
        if args.cmd == "run":
            engine = CollectorEngine(store)
            if args.watcher_id == "all":
                results = [engine.run_watcher(w["id"]) for w in store.list_watchers() if w["enabled"]]
                _print_json({"runs": results})
            else:
                _print_json(engine.run_watcher(args.watcher_id))
            return 0
        if args.cmd == "backup":
            engine_b = BackupEngine(store)
            _print_json(engine_b.run_backup(args.collection, args.target or None))
            return 0
    except AppError as exc:
        print(f"Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
