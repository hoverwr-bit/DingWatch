#!/usr/bin/env python3
"""Zero-friction local discovery, native folder picker, RSS sniffer, 1-click AI MCP installer,
system health check, and read-only duplicate/large-file storage doctor for DingWatch.

100% Python stdlib, strictly local (127.0.0.1), never reads secret/private key files,
and never performs silent destructive deletions.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

from .adapters.base import is_protected_path
from .adapters.http_source import fetch_http_snapshot, parse_rss_or_atom, validate_http_url
from .adapters.local_dir import DEFAULT_EXCLUDE_DIRS
from .store import AppError, AppStore, disk_info, now_iso, resolve_path

_RSS_LINK_RE = re.compile(r"<link\b([^>]+)>", re.IGNORECASE | re.DOTALL)
_ATTR_RE = re.compile(r'([a-zA-Z0-9_:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')


def _quick_folder_preview(root: str, *, max_files: int = 400, max_depth: int = 3) -> dict[str, Any]:
    """Fast bounded read-only sample of a directory for onboarding checkboxes."""
    files = 0
    total_bytes = 0
    truncated = False
    permission_denied = False
    base_depth = root.rstrip(os.sep).count(os.sep)

    def _walk(cur: str) -> None:
        nonlocal files, total_bytes, truncated, permission_denied
        if truncated:
            return
        depth = cur.rstrip(os.sep).count(os.sep) - base_depth
        if depth > max_depth:
            return
        try:
            scanner = os.scandir(cur)
        except PermissionError:
            permission_denied = True
            return
        except OSError:
            return
        with scanner as entries:
            for entry in entries:
                if files >= max_files:
                    truncated = True
                    return
                try:
                    if entry.is_symlink() or entry.name.startswith("."):
                        continue
                    if is_protected_path(entry.path):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name in DEFAULT_EXCLUDE_DIRS:
                            continue
                        _walk(entry.path)
                    elif entry.is_file(follow_symlinks=False):
                        files += 1
                        total_bytes += entry.stat(follow_symlinks=False).st_size
                except PermissionError:
                    permission_denied = True
                except OSError:
                    continue

    _walk(root)
    return {
        "sample_files": files,
        "sample_bytes": total_bytes,
        "truncated": truncated,
        "permission_denied": permission_denied,
    }


def _scan_ssh_host_aliases() -> list[dict[str, Any]]:
    """Read ONLY Host alias names from ~/.ssh/config (never touches private keys or secrets)."""
    cfg_path = Path.home() / ".ssh" / "config"
    if not cfg_path.is_file() or cfg_path.is_symlink():
        return []
    aliases: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        text = cfg_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    cur_hosts: list[str] = []
    cur_hostname = ""
    cur_user = ""

    def _flush() -> None:
        for h in cur_hosts:
            if not h or "*" in h or "?" in h or "!" in h or h in seen:
                continue
            seen.add(h)
            aliases.append(
                {
                    "id": f"ssh:{h}",
                    "alias": h,
                    "hostname_hint": cur_hostname if cur_hostname and not cur_hostname.startswith("100.") else "",
                    "user": cur_user,
                    "pro_only": True,
                }
            )

    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        key, val = parts[0].lower(), parts[1].strip()
        if key == "host":
            _flush()
            cur_hosts = [tok.strip() for tok in val.split() if tok.strip()]
            cur_hostname = ""
            cur_user = ""
        elif key == "hostname" and not cur_hostname:
            cur_hostname = val
        elif key == "user" and not cur_user:
            cur_user = val
    _flush()
    return aliases[:20]


def scan_local_sources(store: AppStore) -> dict[str, Any]:
    """Discover common local folders, mounted volumes, cloud drives, Apple Mail, and SSH aliases."""
    existing_watchers = store.list_watchers()
    watched_sources = {
        os.path.realpath(os.path.expanduser(str(w.get("source") or ""))): w["id"]
        for w in existing_watchers
        if w.get("adapter") in ("local_dir", "mail_emlx") and w.get("source")
    }

    home = Path.home()
    folders: list[dict[str, Any]] = []
    cloud_drives: list[dict[str, Any]] = []
    volumes: list[dict[str, Any]] = []

    standard_candidates = [
        ("documents", "Documents", "Personal & work documents", home / "Documents"),
        ("desktop", "Desktop", "Screenshots, drafts & desktop files", home / "Desktop"),
        ("downloads", "Downloads", "Invoices, PDFs & downloaded files", home / "Downloads"),
        (
            "icloud",
            "iCloud Drive",
            "Synced Apple iCloud files",
            home / "Library" / "Mobile Documents" / "com~apple~CloudDocs",
        ),
    ]

    for cid, label, desc, path in standard_candidates:
        if not path.is_dir() or path.is_symlink():
            continue
        real = os.path.realpath(str(path))
        preview = _quick_folder_preview(real)
        folders.append(
            {
                "id": f"folder:{cid}",
                "label": label,
                "description": desc,
                "adapter": "local_dir",
                "source": real,
                "category": "Personal" if cid in ("desktop", "downloads") else "Work",
                "already_watched": real in watched_sources,
                "watcher_id": watched_sources.get(real, ""),
                "pro_only": False,
                **preview,
            }
        )

    # Cloud drive folders on macOS (~/Library/CloudStorage/* + ~/Dropbox + ~/OneDrive)
    cloud_roots: list[tuple[str, Path]] = []
    cloud_storage_dir = home / "Library" / "CloudStorage"
    if cloud_storage_dir.is_dir():
        try:
            for child in sorted(cloud_storage_dir.iterdir()):
                if child.is_dir() and not child.is_symlink() and not child.name.startswith("."):
                    cloud_roots.append((child.name, child))
        except OSError:
            pass
    for legacy_name in ("Dropbox", "OneDrive", "Google Drive", "Box"):
        cand = home / legacy_name
        if cand.is_dir() and not cand.is_symlink():
            cloud_roots.append((legacy_name, cand))

    seen_cloud: set[str] = set()
    for name, cpath in cloud_roots[:12]:
        real = os.path.realpath(str(cpath))
        if real in seen_cloud:
            continue
        seen_cloud.add(real)
        preview = _quick_folder_preview(real, max_files=200, max_depth=2)
        cloud_drives.append(
            {
                "id": f"cloud:{name.lower().replace(' ', '_')}",
                "label": name,
                "description": "Synced local cloud drive folder (Pro)",
                "adapter": "local_dir",
                "source": real,
                "category": "Cloud",
                "already_watched": real in watched_sources,
                "watcher_id": watched_sources.get(real, ""),
                "pro_only": True,
                **preview,
            }
        )

    # External / SMB / NAS mounted volumes under /Volumes
    vol_root = Path("/Volumes")
    if sys.platform == "darwin" and vol_root.is_dir():
        try:
            for child in sorted(vol_root.iterdir()):
                if child.is_symlink() or not child.is_dir() or child.name.startswith("."):
                    continue
                if child.name in ("Macintosh HD", "Macintosh HD - Data", "Recovery", "Preboot", "VM"):
                    continue
                real = os.path.realpath(str(child))
                preview = _quick_folder_preview(real, max_files=150, max_depth=2)
                volumes.append(
                    {
                        "id": f"vol:{child.name}",
                        "label": child.name,
                        "description": "Mounted external drive or SMB/NAS share",
                        "adapter": "local_dir",
                        "source": real,
                        "category": "Shared",
                        "already_watched": real in watched_sources,
                        "watcher_id": watched_sources.get(real, ""),
                        "pro_only": False,
                        **preview,
                    }
                )
        except OSError:
            pass

    # Apple Mail local archive discovery
    mail_root = home / "Library" / "Mail"
    mail_info: dict[str, Any] = {
        "id": "mail:apple_mail",
        "label": "Apple Mail",
        "description": "Local Apple Mail (.emlx) emails and attachments",
        "adapter": "mail_emlx",
        "source": str(mail_root),
        "available": False,
        "permission_denied": False,
        "already_watched": False,
        "watcher_id": "",
        "sample_files": 0,
        "pro_only": False,
    }
    if mail_root.exists():
        mail_info["available"] = True
        real_mail = os.path.realpath(str(mail_root))
        mail_info["source"] = real_mail
        mail_info["already_watched"] = real_mail in watched_sources
        mail_info["watcher_id"] = watched_sources.get(real_mail, "")
        try:
            subdirs = sorted(p for p in mail_root.iterdir() if p.is_dir() and p.name.startswith("V"))
            probe_dir = subdirs[-1] if subdirs else mail_root
            emlx_count = 0
            for dp, _dn, fns in os.walk(probe_dir):
                for fn in fns:
                    if fn.lower().endswith((".emlx", ".eml")):
                        emlx_count += 1
                        if emlx_count >= 500:
                            break
                if emlx_count >= 500:
                    break
            mail_info["sample_files"] = emlx_count
            mail_info["truncated"] = emlx_count >= 500
        except PermissionError:
            mail_info["permission_denied"] = True
            mail_info["hint"] = "Grant Full Disk Access in macOS Privacy Settings to index Apple Mail locally."
        except OSError:
            pass

    return {
        "ok": True,
        "scanned_at": now_iso(),
        "folders": folders,
        "volumes": volumes,
        "mail": mail_info,
        "cloud_drives": cloud_drives,
        "ssh_hosts": _scan_ssh_host_aliases(),
        "protected_note": "Sensitive paths (.ssh, .aws, .gnupg, .env, *.pem, *.key) are always excluded automatically.",
    }


def pick_local_folder(prompt: str = "Select a folder for DingWatch to index") -> dict[str, Any]:
    """Open the native macOS Finder folder picker and return a validated POSIX path."""
    if sys.platform != "darwin":
        raise AppError("Native folder picker is supported on macOS only", 400, "unsupported_os")
    osa = shutil.which("osascript") or "/usr/bin/osascript"
    safe_prompt = re.sub(r'["\\]', "", prompt)[:120] or "Select a folder"
    script = f'POSIX path of (choose folder with prompt "{safe_prompt}")'
    try:
        proc = subprocess.run([osa, "-e", script], capture_output=True, text=True, timeout=120, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": True, "cancelled": True, "path": ""}
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        if "-128" in stderr or "cancel" in stderr.lower():
            return {"ok": True, "cancelled": True, "path": ""}
        raise AppError(f"Folder picker failed: {stderr[:160] or 'unavailable'}", 500, "picker_failed")
    chosen = (proc.stdout or "").strip().rstrip("/") or "/"
    resolved = resolve_path(chosen, "Selected folder", must_exist=True)
    if is_protected_path(resolved):
        raise AppError("Selected folder overlaps a protected credential directory", 403, "protected_source")
    return {"ok": True, "cancelled": False, "path": resolved}


def open_full_disk_access_settings() -> dict[str, Any]:
    """Open macOS System Settings -> Privacy & Security -> Full Disk Access."""
    if sys.platform != "darwin":
        return {"ok": False, "opened": False, "error": "macOS only"}
    url = "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"
    proc = subprocess.run(["/usr/bin/open", url], capture_output=True, text=True, timeout=8, check=False)
    return {"ok": proc.returncode == 0, "opened": proc.returncode == 0}


def sniff_rss_feeds(raw_url: str) -> dict[str, Any]:
    """Given any website or feed URL, auto-discover RSS/Atom feeds safely via SSRF-guarded HTTP."""
    clean_url = validate_http_url(raw_url)
    snap = fetch_http_snapshot(clean_url, max_bytes=512 * 1024, allow_private_network=False)
    data = snap.get("data") or b""
    final_url = snap.get("source_key") or clean_url

    # 1) Already a direct RSS/Atom feed?
    direct_entries = parse_rss_or_atom(data, final_url)
    if direct_entries:
        return {
            "ok": True,
            "url": final_url,
            "is_direct_feed": True,
            "feeds": [
                {
                    "url": final_url,
                    "title": direct_entries[0].get("channel") or snap.get("name") or final_url,
                    "type": snap.get("content_type") or "application/rss+xml",
                    "entries_preview": len(direct_entries),
                }
            ],
        }

    # 2) Parse HTML <link rel="alternate" type="application/rss+xml|atom+xml">
    html_text = data.decode("utf-8", errors="ignore")
    feeds: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in _RSS_LINK_RE.finditer(html_text):
        attrs = {k.lower(): (v1 or v2) for k, v1, v2 in _ATTR_RE.findall(match.group(1))}
        rel = attrs.get("rel", "").lower()
        ltype = attrs.get("type", "").lower()
        href = attrs.get("href", "").strip()
        if not href or "alternate" not in rel:
            continue
        if not any(tok in ltype for tok in ("rss", "atom", "xml")):
            continue
        abs_url = urllib.parse.urljoin(final_url, href)
        try:
            validated = validate_http_url(abs_url)
        except AppError:
            continue
        if validated in seen:
            continue
        seen.add(validated)
        feeds.append(
            {
                "url": validated,
                "title": attrs.get("title") or urllib.parse.urlsplit(validated).hostname or "Feed",
                "type": ltype or "application/rss+xml",
            }
        )
        if len(feeds) >= 10:
            break

    return {
        "ok": True,
        "url": final_url,
        "is_direct_feed": False,
        "feeds": feeds,
        "page_snapshot_available": True,
    }


def _ai_client_specs(home: Path | None = None) -> list[dict[str, Any]]:
    h = home or Path.home()
    return [
        {
            "id": "claude_desktop",
            "name": "Claude Desktop",
            "config_path": h / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json",
            "app_hint": Path("/Applications/Claude.app"),
        },
        {
            "id": "claude_code",
            "name": "Claude Code",
            "config_path": h / ".claude.json",
            "app_hint": h / ".claude",
        },
        {
            "id": "cursor",
            "name": "Cursor",
            "config_path": h / ".cursor" / "mcp.json",
            "app_hint": Path("/Applications/Cursor.app"),
        },
        {
            "id": "windsurf",
            "name": "Windsurf",
            "config_path": h / ".codeium" / "windsurf" / "mcp_config.json",
            "app_hint": Path("/Applications/Windsurf.app"),
        },
    ]


def _mcp_server_entry(data_dir: str) -> dict[str, Any]:
    py_exec = sys.executable or "python3"
    app_parent = str(Path(__file__).resolve().parent.parent)
    entry: dict[str, Any] = {
        "command": py_exec,
        "args": ["-m", "dingwatch.cli", "--data-dir", data_dir, "mcp"],
    }
    if os.path.isdir(os.path.join(app_parent, "dingwatch")):
        entry["env"] = {"PYTHONPATH": app_parent}
    return entry


def discover_ai_clients(data_dir: str, *, home: Path | None = None) -> dict[str, Any]:
    """Detect installed AI desktop/coding tools and report whether DingWatch MCP is configured."""
    clients: list[dict[str, Any]] = []
    for spec in _ai_client_specs(home=home):
        cfg_path: Path = spec["config_path"]
        installed = cfg_path.is_file() or cfg_path.parent.is_dir() or spec["app_hint"].exists()
        configured = False
        if cfg_path.is_file():
            try:
                raw = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and isinstance(raw.get("mcpServers"), dict):
                    configured = "dingwatch" in raw["mcpServers"]
            except (OSError, ValueError):
                configured = False
        clients.append(
            {
                "id": spec["id"],
                "name": spec["name"],
                "installed": installed,
                "configured": configured,
                "config_path": str(cfg_path),
            }
        )
    return {"ok": True, "clients": clients, "snippet": {"mcpServers": {"dingwatch": _mcp_server_entry(data_dir)}}}


def configure_ai_client(
    client_id: str,
    action: str,
    data_dir: str,
    *,
    home: Path | None = None,
) -> dict[str, Any]:
    """Safely install or remove DingWatch stdio MCP in a supported AI client's JSON config.

    Creates a single `.dingwatch.bak` backup of the original file before the first modification.
    """
    if action not in ("install", "remove"):
        raise AppError("action must be 'install' or 'remove'", 400, "invalid_action")
    specs = {s["id"]: s for s in _ai_client_specs(home=home)}
    spec = specs.get(client_id)
    if not spec:
        raise AppError(f"Unsupported AI client: {client_id}", 400, "invalid_client")

    cfg_path: Path = spec["config_path"]
    if cfg_path.is_symlink():
        raise AppError("Refusing to write through a symlinked config file", 403, "symlink_rejected")

    data: dict[str, Any] = {}
    if cfg_path.is_file():
        try:
            parsed = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise AppError(f"Existing config JSON could not be parsed safely: {exc}", 400, "invalid_existing_json")
        if not isinstance(parsed, dict):
            raise AppError("Existing config root must be a JSON object", 400, "invalid_existing_json")
        data = parsed
        bak_path = Path(str(cfg_path) + ".dingwatch.bak")
        if not bak_path.exists():
            shutil.copy2(cfg_path, bak_path)

    servers = data.get("mcpServers")
    if servers is None:
        servers = {}
    if not isinstance(servers, dict):
        raise AppError("mcpServers in target config is not a JSON object", 400, "invalid_existing_json")

    if action == "install":
        servers["dingwatch"] = _mcp_server_entry(data_dir)
        data["mcpServers"] = servers
    else:
        servers.pop("dingwatch", None)
        data["mcpServers"] = servers

    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(f"{cfg_path}.tmp.{os.getpid()}")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, cfg_path)
    return {"ok": True, "client_id": client_id, "action": action, "config_path": str(cfg_path), "configured": action == "install"}


def analyze_storage_insights(store: AppStore, *, limit: int = 15) -> dict[str, Any]:
    """Read-only Storage Doctor: surface exact SHA-256 duplicates and largest indexed files.

    Never deletes or modifies any user file.
    """
    conn = store.connect()
    try:
        dup_rows = conn.execute(
            """
            SELECT sha256, COUNT(*) AS cnt, MAX(size) AS unit_size
            FROM items
            WHERE is_latest = 1 AND archived = 0 AND item_kind = 'file'
              AND sha256 != '' AND size >= 1024
            GROUP BY sha256
            HAVING COUNT(*) >= 2
            ORDER BY (COUNT(*) - 1) * MAX(size) DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        duplicate_groups: list[dict[str, Any]] = []
        total_reclaimable = 0
        for row in dup_rows:
            sha = row["sha256"]
            members = conn.execute(
                """
                SELECT id, title, relative_path, channel, size, occurred_at
                FROM items
                WHERE is_latest = 1 AND archived = 0 AND sha256 = ?
                ORDER BY occurred_at DESC
                LIMIT 10
                """,
                (sha,),
            ).fetchall()
            wasted = max(0, (int(row["cnt"]) - 1) * int(row["unit_size"] or 0))
            total_reclaimable += wasted
            duplicate_groups.append(
                {
                    "sha256_short": sha[:12],
                    "count": int(row["cnt"]),
                    "unit_bytes": int(row["unit_size"] or 0),
                    "reclaimable_bytes": wasted,
                    "items": [dict(m) for m in members],
                }
            )

        large_rows = conn.execute(
            """
            SELECT i.id, i.title, i.relative_path, i.channel, COALESCE(w.adapter, '') AS adapter, i.size, i.occurred_at
            FROM items i
            LEFT JOIN watchers w ON w.id = i.watcher_id
            WHERE i.is_latest = 1 AND i.archived = 0 AND i.size > 0
            ORDER BY i.size DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()

    return {
        "ok": True,
        "read_only": True,
        "duplicate_groups": duplicate_groups,
        "duplicate_reclaimable_bytes": total_reclaimable,
        "largest_files": [dict(r) for r in large_rows],
        "disk": disk_info(store.root),
    }


def run_health_check(store: AppStore, *, ocr_available: bool, home: Path | None = None) -> dict[str, Any]:
    """Produce a plain-English / plain-Chinese actionable health check for non-technical users."""
    checks: list[dict[str, Any]] = []
    ov = store.overview()
    disk = ov.get("disk") or {}
    pct = float(disk.get("percent") or 0)

    # 1. Privacy & loopback
    checks.append(
        {
            "id": "privacy",
            "title": "100% Local Privacy Guard",
            "title_zh": "100% 本地隐私守护",
            "status": "ok",
            "detail": "Bound strictly to 127.0.0.1 with CSRF protection, zero telemetry, and automatic .ssh/.env exclusion.",
            "detail_zh": "仅限本机运行，具备 CSRF 防护、零云端遥测，并自动排除 .ssh / .env 等敏感路径。",
            "action": "",
        }
    )

    # 2. Disk headroom
    if pct >= 90:
        d_status = "err"
        d_detail = f"Disk is {pct:.0f}% full. Create an external backup or review large duplicates in Storage Doctor."
        d_detail_zh = f"本机磁盘已占用 {pct:.0f}%，空间紧张。建议先做外接盘备份或查看下方重复/大文件。"
    elif pct >= 80:
        d_status = "warn"
        d_detail = f"Disk is {pct:.0f}% full (warning threshold 80%). Review large/duplicate files soon."
        d_detail_zh = f"本机磁盘已占用 {pct:.0f}%（超过 80% 警戒线），建议近期排查大文件与重复文件。"
    else:
        d_status = "ok"
        d_detail = f"Healthy disk headroom ({pct:.0f}% used)."
        d_detail_zh = f"磁盘剩余空间健康（当前已用 {pct:.0f}%）。"
    checks.append(
        {
            "id": "disk",
            "title": "Local Disk Space",
            "title_zh": "本机磁盘余量",
            "status": d_status,
            "detail": d_detail,
            "detail_zh": d_detail_zh,
            "action": "storage_doctor",
        }
    )

    # 3. Vision OCR
    checks.append(
        {
            "id": "ocr",
            "title": "On-Device Apple Vision OCR",
            "title_zh": "端侧 Apple Vision 识字引擎",
            "status": "ok" if ocr_available else "warn",
            "detail": "Ready to extract text from screenshots, photos, and scanned PDFs offline."
            if ocr_available
            else "macOS Vision helper not detected (requires macOS 13+).",
            "detail_zh": "已就绪，可离线提取截图、照片与扫描版 PDF 中的文字。"
            if ocr_available
            else "未检测到 macOS Vision 组件（需 macOS 13 及以上系统）。",
            "action": "",
        }
    )

    # 4. Apple Mail Full Disk Access (macOS)
    mail_root = (home or Path.home()) / "Library" / "Mail"
    if sys.platform == "darwin" and mail_root.exists():
        mail_ok = True
        try:
            list(mail_root.iterdir())
        except PermissionError:
            mail_ok = False
        except OSError:
            mail_ok = True
        checks.append(
            {
                "id": "mail_fda",
                "title": "Apple Mail Access",
                "title_zh": "Apple Mail 邮件读取权限",
                "status": "ok" if mail_ok else "warn",
                "detail": "Apple Mail archive is readable."
                if mail_ok
                else "macOS requires Full Disk Access to read local Apple Mail (.emlx) folders.",
                "detail_zh": "已获权限，可正常索引本机 Apple Mail 邮件与附件。"
                if mail_ok
                else "macOS 需要「完全磁盘访问权限」才能读取本机 Apple Mail 邮件目录。",
                "action": "" if mail_ok else "open_fda",
            }
        )

    # 5. Sources & AI MCP
    watchers_n = int(ov.get("watchers") or 0)
    items_n = int(ov.get("items") or 0)
    checks.append(
        {
            "id": "sources",
            "title": "Indexed Sources",
            "title_zh": "已连接信息源",
            "status": "ok" if watchers_n > 0 else "warn",
            "detail": f"{watchers_n} source(s) configured ({items_n} items searchable)."
            if watchers_n > 0
            else "No folders or feeds connected yet. Use Scan My Mac to check boxes in 10 seconds.",
            "detail_zh": f"已配置 {watchers_n} 个信息源，共 {items_n} 条内容可供秒搜。"
            if watchers_n > 0
            else "尚未连接文件夹或订阅源，点击「扫描我的电脑」10 秒即可勾选启用。",
            "action": "" if watchers_n > 0 else "goto_scan",
        }
    )

    ai_info = discover_ai_clients(store.root, home=home)
    connected = [c["name"] for c in ai_info["clients"] if c["configured"]]
    checks.append(
        {
            "id": "ai_mcp",
            "title": "AI Assistant MCP",
            "title_zh": "AI 助手直连（MCP）",
            "status": "ok" if connected else "info",
            "detail": f"Connected to: {', '.join(connected)}."
            if connected
            else "Optional: connect Claude Desktop, Claude Code, or Cursor with one click.",
            "detail_zh": f"已接入：{', '.join(connected)}。"
            if connected
            else "可选：支持一键将本机知识库接入 Claude Desktop / Claude Code / Cursor。",
            "action": "" if connected else "goto_ai",
        }
    )

    return {"ok": True, "checked_at": now_iso(), "checks": checks}


def apply_quick_setup(
    store: AppStore,
    collector: Any,
    sources: list[dict[str, Any]],
    *,
    run_now: bool = True,
) -> dict[str, Any]:
    """Create watchers from checked discovery cards (idempotent) and optionally run immediately."""
    if not isinstance(sources, list) or not sources:
        raise AppError("Select at least one source to enable", 400, "empty_selection")

    default_col = store.ensure_default_collection()
    existing = store.list_watchers()
    existing_map = {
        (w["adapter"], os.path.realpath(os.path.expanduser(w["source"])) if w["adapter"] in ("local_dir", "mail_emlx") else w["source"]): w
        for w in existing
    }

    created: list[dict[str, Any]] = []
    reused: list[dict[str, Any]] = []
    runs: list[dict[str, Any]] = []

    for item in sources[:25]:
        if not isinstance(item, dict):
            continue
        adapter = str(item.get("adapter") or "").strip()
        raw_src = str(item.get("source") or "").strip()
        name = str(item.get("name") or item.get("label") or raw_src).strip()[:80]
        if adapter not in ("local_dir", "mail_emlx", "http"):
            raise AppError(f"Unsupported quick-setup adapter: {adapter}", 400, "invalid_adapter")
        if not raw_src:
            continue
        norm_src = os.path.realpath(os.path.expanduser(raw_src)) if adapter in ("local_dir", "mail_emlx") else raw_src
        key = (adapter, norm_src)
        if key in existing_map:
            watcher = existing_map[key]
            reused.append(watcher)
        else:
            watcher = store.create_watcher(
                {
                    "name": name or adapter,
                    "adapter": adapter,
                    "source": norm_src,
                    "collection_id": str(item.get("collection_id") or default_col["id"]),
                    "schedule_type": "interval",
                    "interval_minutes": 60,
                    "enabled": True,
                }
            )
            existing_map[key] = watcher
            created.append(watcher)
        if run_now:
            try:
                runs.append(collector.run_watcher(watcher["id"]))
            except AppError as exc:
                runs.append({"watcher_id": watcher["id"], "status": "failed", "error": exc.message, "stats": {}})

    added_items = sum(int((r.get("stats") or {}).get("added") or 0) for r in runs)
    return {
        "ok": True,
        "created_count": len(created),
        "reused_count": len(reused),
        "added_items": added_items,
        "watchers": created + reused,
        "runs": runs,
    }
