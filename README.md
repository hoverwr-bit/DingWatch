<!-- mcp-name: io.github.hoverwr-bit/dingwatch -->

# DingWatch

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-hoverwr-bit-dingwatch-d82ff52b/badge.svg)](https://www.tensorblock.co/mcp/servers/github-hoverwr-bit-dingwatch-d82ff52b)

**Local-first universal information hub with on-device Vision OCR, SQLite FTS5, and a zero-dependency stdio MCP server.**

Index scattered **local folders / SMB shares**, **Apple Mail (`.emlx`/`.eml`) archives**, **HTTP/API/RSS snapshots**, **PDF & Office documents**, **screenshots & images (Apple Vision OCR)**, and **local script probes** into a single private SQLite WAL + FTS5 database on your Mac — then query and curate everything from your browser (`127.0.0.1` only) or directly from **Claude Code, Cursor, Codex, and Gemini CLI** via built-in stdio MCP.

> **Local-first by design.** Zero Electron bloat, zero cloud sync, zero telemetry, strictly `127.0.0.1`, pure Python 3.9+ standard library + native macOS Swift/Vision.
>
> **Dual-Mode UX (`Simple` + `Expert`), Native macOS Desktop Window (`WKWebView`), & Instant `EN` / `中文` Toggle**: Open DingWatch as a lightweight native macOS desktop window (zero Electron) or in your browser. Click **Scan My Mac** to check boxes (local folders, SMB drives, Apple Mail, RSS auto-detect), run the **Read-Only External Intrusion & Exposure Watch**, organize messy Desktop/Downloads with **Dry-Run Preview + 1-Click Undo**, or connect **Claude Desktop / Claude Code / Cursor / Windsurf** in one click.
>
> **中文简介**：面向开发者与普通用户的本地优先多源信息枢纽（提供独立 macOS 原生 `WKWebView` 桌面窗口、「极简模式 / 专业模式」一键切换与中英文双语界面）。支持「扫描本机 → 勾选导入」文件夹/SMB、Apple Mail、RSS 自动嗅探、端侧 Vision OCR（含菜单栏 `⌘⇧S` 截图入库）、**只读外部侵入风险守卫（基线变动告警）**、桌面/下载干跑整理一键撤回与一键接入 Claude/Cursor MCP。
>
> Studio Hub: [dingkit.dev](https://dingkit.dev) · Sibling Tool: [DingCode](https://github.com/hoverwr-bit/DingCode) · License: MIT (Simple Core) · Version: `v1.3.0`

---

## Why DingWatch?

| Capability | Cloud RAG / SaaS Notes | Electron Local Apps | **DingWatch** |
| :--- | :--- | :--- | :--- |
| **Data residency** | Uploaded to vendor cloud | Local (often telemetry-enabled) | **100% `127.0.0.1` local SSD (`0700`/`0600`)** |
| **Runtime footprint** | SaaS subscription + lock-in | 180–400 MB Chromium + Node | **Pure Python stdlib + tiny native Swift/Vision** |
| **On-device OCR** | Paid cloud OCR API | Often missing or plugin-based | **Built-in Apple Vision + PDFKit (zero network)** |
| **AI Agent access** | Proprietary API / OAuth | Rarely native | **Built-in zero-dep stdio MCP (`dingwatch mcp`)** |
| **Backup durability** | Export zip (unverified) | Vendor format | **Atomic SHA-256 manifest snapshots + offline restore** |

---

## Quick Start

### 1. Run from Source (MIT Community — Zero `pip install` Required)

```bash
git clone https://github.com/hoverwr-bit/DingWatch.git
cd DingWatch
python3 -m dingwatch.cli serve --auto-port
# Opens local workspace on http://127.0.0.1:18865 (auto-falls back if busy)
```

### 2. macOS Native Menu-Bar App (Pro · Apple-Notarized Universal Binary)

```bash
brew install --cask hoverwr-bit/tap/dingwatch
```

### 3. Connect to Claude Code / Cursor / Codex (Zero-Dependency Stdio MCP)

Add DingWatch to your MCP client configuration:

```json
{
  "mcpServers": {
    "dingwatch": {
      "command": "python3",
      "args": ["-m", "dingwatch.cli", "mcp"]
    }
  }
}
```

**Core MCP tools**: `dingwatch_overview`, `dingwatch_list_collections`, `dingwatch_list_watchers`, `dingwatch_run_watcher`, `dingwatch_search`, `dingwatch_get_item`, `dingwatch_curate_item`, `dingwatch_add_note`, `dingwatch_related_items` *(plus `dingwatch_generate_digest` in Pro)*.

### 4. CLI Usage

```bash
python3 -m dingwatch.cli overview                    # Store & disk safety overview
python3 -m dingwatch.cli search "architecture"       # Cross-source SQLite FTS5 search
python3 -m dingwatch.cli run all                     # Run all enabled local watchers
python3 -m dingwatch.cli backup                      # Create SHA-256 verified snapshot
```

---

## Pair with DingCode (The DingKit Local-First MCP Stack)

- **[DingCode](https://github.com/hoverwr-bit/DingCode)** hands your AI coding agent **exact live UI coordinates, DOM selectors, and local screen OCR** (`⌥⌘A`) without pasting full-screen PNGs.
- **DingWatch** hands your AI coding agent **long-term local specs, PDFs, Apple Mail threads, SMB project docs, and web snapshots** via SQLite FTS5.
- Together, both run as **zero-dependency stdio MCP servers** on `127.0.0.1` with optional one-time offline Ed25519 **DingKit Bundle (`DK2`)** licensing — no forced subscriptions, no cloud lock-in.

---

## 3-Level Editions (Starter · Pro · Team)

| Feature | Level 1 · Starter (Free / MIT) | Level 2 · Pro (Personal) | Level 3 · Team (Studio) |
|---|:---:|:---:|:---:|
| Local Folder / SMB (`local_dir`) + Office (`.docx`/`.xlsx`/`.pptx`) parsing | ✅ | ✅ | ✅ |
| Apple Mail (`.emlx`/`.eml`) MIME & attachment extractor (`mail_emlx`) | ✅ | ✅ | ✅ |
| Safe HTTP/HTTPS / RSS auto-sniffer with SSRF & credential guard (`http`) | ✅ | ✅ | ✅ |
| SQLite WAL + FTS5 + CJK/trigram search, Gallery View & MD/CSV/JSON export | ✅ | ✅ | ✅ |
| On-device Apple Vision OCR + PDFKit extraction (`ocr.py` / `ocr_helper.swift`) | ✅ | ✅ | ✅ |
| 1-Click AI MCP Installer (`Claude` / `Cursor` / `Windsurf`) & stdio MCP | ✅ | ✅ | ✅ |
| Read-Only Storage Doctor + Basic Desktop/Downloads Dry-Run Organizer & Undo | ✅ | ✅ | ✅ |
| Read-Only External Intrusion & Exposure Watch (Remote Access, External Ports, macOS Shields) | ✅ (3-point) | ✅ (6-point + Drift) | ✅ (+ Team Audit) |
| Atomic SHA-256 verified local snapshot backups & safe offline restore | ✅ | ✅ | ✅ |
| Apple-notarized Universal macOS Native Desktop Window (`WKWebView` + `⌘⇧S` Screenshot OCR) | — | ✅ | ✅ |
| Cloud Drive Discovery + OCR-Smart Invoice/Contract Filing (`smart_filing_ocr`) | — | ✅ | ✅ |
| Crash-safe Async OCR Queue, Saved Views, Local LLM Digest & Encrypted `.dwbak` | — | ✅ | ✅ |
| SSH/rsync Remote Vault Offload with SHA-256 verified prune & on-demand fetch | — | ✅ | ✅ |
| OS Keychain Vault + Read-Only IMAP SSL, OAuth 2.0 PKCE (Gmail/Outlook) & Feishu/Lark | — | ✅ | ✅ |
| Shared Team Space & Auto-Tag Rule Policy Export/Import (`/api/team/policy-*`) | — | — | ✅ |
| Compliance Backup & Filing Undo Audit Report (`/api/team/audit-report`) | — | — | ✅ |

Pro/Team keys (`DW2.*`) and DingKit Bundle keys (`DK2.*`) are verified **100% offline with Ed25519** — zero activation servers, zero telemetry.

---

## Security & Privacy Highlights

- **Strict `127.0.0.1` loopback binding** with `Host`, `Origin`, `Sec-Fetch-Site`, `Content-Type: application/json`, and per-session `X-DingWatch-Token` CSRF validation on all write endpoints.
- **Protected path blocking**: `local_dir` and `mail_emlx` skip symlinks and block `.ssh`, `.aws`, `.gnupg`, `.kube`, `.docker`, `.env*`, `*.pem`, `*.p12`, `*.pfx`, `*.key`.
- **SSRF & secret-URL protection**: `http` rejects private/link-local targets and URLs containing embedded userinfo or secret query parameters across redirects.
- **Disk safety guard**: Automatic 80% warning / 90% limit / 95% hard-stop thresholds before large writes.

See [ARCHITECTURE.md](ARCHITECTURE.md) and [PRIVACY_SECURITY.md](PRIVACY_SECURITY.md) for details.

---

## Testing & Privacy Audit

```bash
python3 -m unittest discover -s tests -v
python3 scripts/privacy_audit.py
```
