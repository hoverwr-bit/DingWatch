#!/usr/bin/env python3
"""Zero-dependency stdio MCP (Model Context Protocol) server for DingWatch.

Allows AI coding agents (Claude Code, Codex, Cursor, Gemini CLI, etc.) to search,
read, trigger watchers, and organize locally aggregated folders, emails, HTTP/RSS
snapshots, OCR text, and notes without ever leaving 127.0.0.1.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from . import APP_NAME, __version__, edition
from .adapters import CollectorEngine
from .store import AppError, AppStore

TOOLS: list[dict[str, Any]] = [
    {
        "name": "dingwatch_overview",
        "description": "Get summary counts of collections, watchers, collected items, backups, FTS5 status, and local disk headroom.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "dingwatch_list_collections",
        "description": "List all collections (spaces/datasets) with item counts, tags, and classification rules.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "dingwatch_list_watchers",
        "description": "List configured local watchers across local_dir (folders/SMB), mail_emlx (Apple Mail), http (web/RSS snapshots), and command probes.",
        "inputSchema": {
            "type": "object",
            "properties": {"adapter": {"type": "string", "description": "Optional adapter filter."}},
            "additionalProperties": False,
        },
    },
    {
        "name": "dingwatch_run_watcher",
        "description": "Trigger an immediate incremental collection run for a specific watcher ID.",
        "inputSchema": {
            "type": "object",
            "properties": {"watcher_id": {"type": "string", "description": "Watcher ID (e.g. w_...)."}},
            "required": ["watcher_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "dingwatch_search",
        "description": "Full-text SQLite FTS5 & trigram search across locally indexed folders/SMB files, Office docs, Vision OCR images/PDFs, Apple Mail emails, HTTP/RSS snapshots, and notes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keywords (matches title, channel, author, body, OCR text, tags, and user notes)."},
                "collection_id": {"type": "string", "description": "Optional collection ID filter."},
                "adapter": {"type": "string", "description": "Optional source adapter filter (local_dir, http, mail_emlx, command)."},
                "item_kind": {"type": "string", "description": "Optional kind filter (file, http, message, email, event, note)."},
                "tag": {"type": "string", "description": "Optional tag filter."},
                "since": {"type": "string", "description": "Optional ISO date prefix or 'today'."},
                "starred": {"type": "boolean", "description": "Filter by starred status."},
                "archived": {"type": "boolean", "description": "Include archived items (default false)."},
                "limit": {"type": "integer", "description": "Maximum results (default 30, max 200)."},
                "offset": {"type": "integer", "description": "Pagination offset (default 0)."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "dingwatch_get_item",
        "description": "Retrieve full content, OCR text, metadata, tags, and user notes of a specific item by ID.",
        "inputSchema": {
            "type": "object",
            "properties": {"item_id": {"type": "string", "description": "Item ID (e.g. item_...)."}},
            "required": ["item_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "dingwatch_curate_item",
        "description": "Organize a collected item by updating its tags, starred flag, archived flag, or personal note.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "starred": {"type": "boolean"},
                "archived": {"type": "boolean"},
                "user_note": {"type": "string"},
                "collection_id": {"type": "string"},
            },
            "required": ["item_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "dingwatch_add_note",
        "description": "Save a new manual note, insight, or summary directly into a DingWatch collection for future FTS5 search.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "content_text": {"type": "string"},
                "collection_id": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "starred": {"type": "boolean"},
            },
            "required": ["title", "content_text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "dingwatch_related_items",
        "description": "Find top related items across all local sources (files, emails, HTTP snapshots, notes) for a given item ID ('See Also').",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "string", "description": "Reference item ID (e.g. item_...)."},
                "limit": {"type": "integer", "description": "Maximum related items (default 6, max 20)."},
            },
            "required": ["item_id"],
            "additionalProperties": False,
        },
    },
]


def _safe_int(value: Any, default: int, low: int, high: int) -> int:
    if value is None or value == "":
        return default
    try:
        v = int(value)
    except (TypeError, ValueError):
        raise AppError(f"Expected integer parameter, got {value!r}", 400, "invalid_param")
    return max(low, min(v, high))


def handle_mcp_request(store: AppStore, req: Any) -> dict[str, Any] | None:
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}

    method = req.get("method")
    has_id = "id" in req
    req_id = req.get("id")
    params = req.get("params") if isinstance(req.get("params"), dict) else {}

    # JSON-RPC 2.0 notifications have no id and MUST NOT receive a response
    if not has_id or (isinstance(method, str) and method.startswith("notifications/")):
        return None

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": APP_NAME.lower(), "version": __version__},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            payload = _call_tool(store, str(name), args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except edition.EditionError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": exc.message, "code": "pro_license_required"}, ensure_ascii=False)}],
                    "isError": True,
                },
            }
        except AppError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": exc.message, "code": exc.code}, ensure_ascii=False)}],
                    "isError": True,
                },
            }
        except Exception:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": "Internal server error", "code": "internal_error"}, ensure_ascii=False)}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _call_tool(store: AppStore, name: str, args: dict[str, Any]) -> Any:
    if name == "dingwatch_overview":
        return store.overview()
    if name == "dingwatch_list_collections":
        return {"collections": store.list_collections()}
    if name == "dingwatch_list_watchers":
        return {"watchers": store.list_watchers(str(args.get("adapter") or ""))}
    if name == "dingwatch_run_watcher":
        wid = str(args.get("watcher_id") or "").strip()
        if not wid:
            raise AppError("watcher_id is required", 400, "invalid_param")
        engine = CollectorEngine(store)
        return engine.run_watcher(wid)
    if name == "dingwatch_search":
        limit = _safe_int(args.get("limit"), 30, 1, 200)
        offset = _safe_int(args.get("offset"), 0, 0, 100000)
        archived = args.get("archived") if isinstance(args.get("archived"), bool) else False
        filters = dict(
            collection_id=str(args.get("collection_id") or ""),
            adapter=str(args.get("adapter") or ""),
            item_kind=str(args.get("item_kind") or ""),
            tag=str(args.get("tag") or ""),
            query=str(args.get("query") or ""),
            since=str(args.get("since") or ""),
            starred=args.get("starred") if isinstance(args.get("starred"), bool) else None,
            archived=archived,
        )
        items = store.list_items(**filters, include_content=False, limit=limit, offset=offset)
        total = store.count_items(**filters)
        return {"count": len(items), "total_count": total, "offset": offset, "items": items}
    if name == "dingwatch_get_item":
        item = store.get_item(str(args.get("item_id") or ""))
        if not item:
            raise AppError("Item not found", 404, "not_found")
        return item
    if name == "dingwatch_curate_item":
        item_id = str(args.get("item_id") or "")
        patch = {k: v for k, v in args.items() if k != "item_id"}
        return store.curate_item(item_id, patch)
    if name == "dingwatch_add_note":
        return store.create_note_item(args)
    if name == "dingwatch_related_items":
        item_id = str(args.get("item_id") or "").strip()
        limit = _safe_int(args.get("limit"), 6, 1, 20)
        return {"items": store.find_related_items(item_id, limit=limit)}
    raise AppError(f"Unknown tool: {name}", 404, "unknown_tool")


MAX_MCP_MESSAGE_BYTES = 16 * 1024 * 1024


def _read_exact(stream: Any, length: int) -> bytes:
    buf = bytearray()
    while len(buf) < length:
        chunk = stream.read(length - len(buf))
        if not chunk:
            break
        buf.extend(chunk.encode("utf-8", "surrogateescape") if isinstance(chunk, str) else chunk)
    return bytes(buf)


def _read_framed_message(stream: Any) -> tuple[str, Any]:
    """Read one JSON-RPC message (Content-Length or NDJSON) with a strict 16 MiB cap.

    Returns (mode, payload_or_error_dict) where mode is 'eof', 'ndjson', 'cl', 'error_cl', or 'error_ndjson'.
    """
    headers: dict[str, str] = {}
    while True:
        raw_line = stream.readline(MAX_MCP_MESSAGE_BYTES + 1)
        if not raw_line:
            return ("eof", None)
        raw_bytes = raw_line.encode("utf-8", "surrogateescape") if isinstance(raw_line, str) else raw_line
        if len(raw_bytes) > MAX_MCP_MESSAGE_BYTES:
            return ("error_ndjson", {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Message exceeds 16 MiB limit"}})
        stripped = raw_bytes.strip()
        if not headers and not stripped:
            continue
        if not headers and stripped.startswith(b"{"):
            try:
                return ("ndjson", json.loads(stripped.decode("utf-8")))
            except (UnicodeDecodeError, ValueError):
                return ("error_ndjson", {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
        if raw_bytes in (b"\r\n", b"\n"):
            break
        try:
            decoded = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return ("error_cl", {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
        if ":" in decoded:
            k, v = decoded.split(":", 1)
            headers[k.strip().lower()] = v.strip()
        else:
            return ("error_ndjson", {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
    if "content-length" not in headers:
        return ("error_cl", {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Missing Content-Length"}})
    try:
        length = int(headers["content-length"])
    except ValueError:
        return ("error_cl", {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid Content-Length"}})
    if length <= 0 or length > MAX_MCP_MESSAGE_BYTES:
        return ("error_cl", {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Content-Length out of bounds"}})
    body_bytes = _read_exact(stream, length)
    if len(body_bytes) < length:
        if not body_bytes:
            return ("eof", None)
        return ("error_cl", {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Truncated message body"}})
    try:
        return ("cl", json.loads(body_bytes.decode("utf-8")))
    except (UnicodeDecodeError, ValueError):
        return ("error_cl", {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})


def _write_framed_message(out_stream: Any, payload: dict[str, Any], mode: str) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if mode == "cl":
        frame = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii") + encoded
    else:
        frame = encoded + b"\n"
    if hasattr(out_stream, "buffer"):
        out_stream.buffer.write(frame)
        out_stream.buffer.flush()
    else:
        try:
            out_stream.write(frame)
        except TypeError:
            out_stream.write(frame.decode("utf-8"))
        out_stream.flush()


def run_stdio_mcp(data_dir: str, *, stdin: Any = None, stdout: Any = None) -> int:
    store = AppStore(data_dir)
    store.ensure_default_collection()
    in_stream = stdin if stdin is not None else getattr(sys.stdin, "buffer", sys.stdin)
    out_stream = stdout if stdout is not None else sys.stdout
    while True:
        mode, payload = _read_framed_message(in_stream)
        if mode == "eof":
            break
        if mode in ("error_cl", "error_ndjson"):
            _write_framed_message(out_stream, payload, "cl" if mode == "error_cl" else "ndjson")
            break
        resp = handle_mcp_request(store, payload)
        if resp is not None:
            _write_framed_message(out_stream, resp, mode)
    return 0
