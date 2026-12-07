# DingWatch Architecture (v1.0)

## 1. Design Goals

1. **Local-First & Zero Cloud Lock-in**: All indexed items, content-addressed objects, FTS5 indexes, and verified backups live under a single user-owned directory (`~/Library/Application Support/DingWatch` by default) with `0700`/`0600` permissions.
2. **Unified Information Model**: Local folders/SMB shares, Apple Mail `.emlx`/`.eml` archives, HTTP/RSS snapshots, OCR-extracted images/PDFs, and custom script probes normalize into one `items` schema with SQLite WAL + FTS5 + trigram search and curation fields (`starred`, `archived`, `tags`, `user_note`).
3. **Zero External Python Dependencies**: The entire Python runtime, HTTP API, CLI, and stdio MCP server run strictly on the Python 3.9+ standard library.
4. **Native macOS Vision OCR**: On macOS, a tiny compiled Swift helper (`macos/ocr_helper.swift`) invokes Apple `Vision.framework` and `PDFKit` completely offline with zero network calls.

## 2. Layered Architecture

```text
+-------------------------------------------------------------------+
|  Interfaces: WebUI (127.0.0.1)  |  CLI (`dingwatch`)  |  MCP stdio |
+-------------------------------------------------------------------+
|  Application Layer: server.py + router.py (Declarative HTTP)      |
|  Edition & Licensing: edition.py (Offline Ed25519 DW2/DK2 in Pro) |
|  On-Device OCR: ocr.py (+ AsyncOCRWorker queue in Pro)            |
+-------------------------------------------------------------------+
|  Collector Engine (`dingwatch/adapters/`)                         |
|   - local_dir   : Folder / SMB incremental + Office/PDF/OCR       |
|   - mail_emlx   : Apple Mail .emlx / RFC822 .eml MIME extractor   |
|   - http        : Safe HTTP(S) GET / API / RSS snapshots + SSRF   |
|   - command     : No-shell local script/probe (JSON/JSONL/text)   |
+-------------------------------------------------------------------+
|  Core Storage & Safety (`store.py`, `backup.py`)                  |
|   - SQLite WAL + FTS5 index + Content-addressed `objects/`        |
|   - Disk guard (80/90/95%) + Atomic SHA-256 verified snapshots    |
+-------------------------------------------------------------------+
```

## 3. Unified Data Model (`dingwatch.sqlite3`)

- **`collections`**: User-defined spaces with `category`, `tags`, `rules` (`pattern=tag`), `sensitivity`, and `retention_days`.
- **`watchers`**: Configured sources bound to an adapter, `source` locator, sanitized `config_json` (rejecting secret keys at write time), schedule (`manual` | `interval` | `daily`), `stale_minutes`, and live health status.
- **`items`**: Normalized records (`file`, `http`, `email`, `event`, `note`) deduplicated by `(collection_id, watcher_id, source_key, sha256)` with automatic version increments and mirrored into `items_fts` (FTS5).
- **`runs`**: Immutable audit trail of collection, backup, verification, and restore executions.
- **`backups` & `backup_policies`**: Manifest-verified atomic local snapshots with read-back SHA-256 checks.
