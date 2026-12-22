#!/usr/bin/env python3
"""Read-only External Intrusion & Exposure Risk Watch for DingWatch.

100% Python 3.9+ stdlib, strictly read-only, zero root privileges required,
and NEVER reads private SSH keys, keychains, or user passwords.

Six plain-language security checks + SQLite baseline drift alerting:
  1. Remote Access Exposure (macOS Remote Login / Screen Sharing / ARD)
  2. External Network Listeners (non-loopback TCP LISTEN ports)
  3. SSH Authorized Public Keys (count + comment + SHA-256 fingerprint only)
  4. Persistent Background Startup Items (LaunchAgents/Daemons + unsigned binary check)
  5. Recent Remote Login History (non-local logins from `last`)
  6. macOS Core Defenses (Application Firewall, FileVault, Gatekeeper)
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import plistlib
import re
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from .store import AppError, AppStore, now_iso

_MACOS_SETTING_URLS: dict[str, str] = {
    "sharing": "x-apple.systempreferences:com.apple.Sharing-Settings.extension",
    "security": "x-apple.systempreferences:com.apple.preference.security",
    "fda": "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles",
    "login_items": "x-apple.systempreferences:com.apple.LoginItems-Settings.extension",
    "firewall": "x-apple.systempreferences:com.apple.Network-Settings.extension",
}

_LSOF_LISTEN_RE = re.compile(r"^(\S+)\s+(\d+)\s+\S+\s+\S+\s+(IPv[46])\s+\S+\s+\S+\s+TCP\s+(\S+)\s+\(LISTEN\)")


def _run_cmd(argv: list[str], timeout: float = 5.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=timeout, check=False)
        return proc.returncode, (proc.stdout or ""), (proc.stderr or "")
    except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError):
        return -1, "", ""


def open_macos_setting(target: str) -> dict[str, Any]:
    """Open an allowlisted macOS System Settings pane safely."""
    url = _MACOS_SETTING_URLS.get(target)
    if not url:
        raise AppError(f"Unsupported settings target: {target}", 400, "invalid_setting_target")
    if sys.platform != "darwin":
        return {"ok": False, "opened": False, "error": "macOS only"}
    rc, _out, _err = _run_cmd(["/usr/bin/open", url], timeout=6.0)
    return {"ok": rc == 0, "opened": rc == 0, "target": target}


_APPLE_SYSTEM_LISTENERS = {"controlce", "controlcenter", "rapportd", "airplayxp", "mdnsresponder"}
_APP_BUNDLE_RE = re.compile(r"/([^/]+\.app)/")
_INTERPRETERS = {"python", "python3", "node", "ruby", "java", "sh", "bash", "zsh", "perl", "php"}


def _friendly_process_label(command_line: str, fallback_name: str) -> str:
    """Turn a raw process command line into a privacy-safe friendly label (no personal paths or flags)."""
    cmd = (command_line or "").strip()
    if not cmd:
        return fallback_name
    app_match = _APP_BUNDLE_RE.search(cmd)
    if app_match and app_match.group(1).lower() != "python.app":
        return app_match.group(1)

    tokens = cmd.split()
    if not tokens:
        return fallback_name
    exe_base = os.path.basename(tokens[0])
    low_base = exe_base.lower()
    # Match python3.9, python3.11, node, etc.
    is_interp = low_base in _INTERPRETERS or low_base.startswith("python")
    if is_interp and len(tokens) >= 2:
        # Handle `-m module.name`
        for idx, tok in enumerate(tokens[1:], 1):
            if tok == "-m" and idx + 1 < len(tokens):
                mod = tokens[idx + 1].split()[0][:40]
                return f"{fallback_name} ({mod})"
        # Find first script filename token (handling spaces in macOS paths like `Google gemini/.../foo.py`)
        py_match = re.search(r"([^/\s]+\.(?:py|js|mjs|cjs|ts|rb|sh|jar|php))\b", cmd, re.IGNORECASE)
        if py_match:
            return f"{fallback_name} ({py_match.group(1)[:48]})"
    return exe_base[:40] or fallback_name


def _resolve_pid_label(pid: int, fallback_name: str, cache: dict[int, str]) -> str:
    if pid in cache:
        return cache[pid]
    rc, out, _err = _run_cmd(["/bin/ps", "-ww", "-o", "command=", "-p", str(pid)], timeout=2.0)
    label = _friendly_process_label(out, fallback_name) if rc == 0 and out.strip() else fallback_name
    cache[pid] = label
    return label


def _scan_external_tcp_listeners() -> dict[str, Any]:
    """Identify TCP LISTEN sockets bound to non-loopback addresses (0.0.0.0 / :: / LAN)."""
    rc, out, _err = _run_cmd(["/usr/sbin/lsof", "-nP", "-iTCP", "-sTCP:LISTEN"], timeout=6.0)
    external: list[dict[str, Any]] = []
    apple_system_count = 0
    loopback_count = 0
    seen: set[tuple[str, int, str]] = set()
    pid_cache: dict[int, str] = {}
    if rc != 0 and not out:
        return {"available": False, "external": [], "loopback_count": 0, "apple_system_count": 0}

    for line in out.splitlines()[1:]:
        m = _LSOF_LISTEN_RE.match(line.strip())
        if not m:
            continue
        proc_name, pid_s, ip_ver, endpoint = m.groups()
        if ":" not in endpoint:
            continue
        host_part, port_s = endpoint.rsplit(":", 1)
        try:
            port = int(port_s)
            pid = int(pid_s)
        except ValueError:
            continue
        host_clean = host_part.strip("[]")
        if host_clean in ("127.0.0.1", "::1", "localhost"):
            loopback_count += 1
            continue
        if proc_name.lower() in _APPLE_SYSTEM_LISTENERS:
            apple_system_count += 1
            continue
        key = (proc_name, port, host_clean)
        if key in seen:
            continue
        seen.add(key)
        friendly = _resolve_pid_label(pid, proc_name, pid_cache)
        external.append(
            {
                "process": proc_name,
                "label": friendly,
                "pid": pid,
                "port": port,
                "bind": host_clean,
                "proto": ip_ver,
            }
        )
    external.sort(key=lambda x: (x["port"], x["process"]))
    return {
        "available": True,
        "external": external[:30],
        "loopback_count": loopback_count,
        "apple_system_count": apple_system_count,
    }


def _scan_remote_access(listeners: list[dict[str, Any]]) -> dict[str, Any]:
    """Detect active macOS Remote Login (SSH), Screen Sharing (VNC), and Remote Management (ARD)."""
    ports = {int(item["port"]) for item in listeners}
    procs = {str(item["process"]).lower() for item in listeners}

    ssh_on = 22 in ports or "sshd" in procs
    vnc_on = 5900 in ports or "screensharingd" in procs
    ard_on = 3283 in ports or "ardagent" in procs

    if sys.platform == "darwin":
        rc_l, out_l, _ = _run_cmd(["/bin/launchctl", "list"], timeout=4.0)
        if rc_l == 0:
            labels = {line.split("\t")[-1].strip() for line in out_l.splitlines() if "\t" in line}
            if "com.openssh.sshd" in labels:
                ssh_on = True
            if "com.apple.screensharing" in labels:
                vnc_on = True
            if "com.apple.RemoteDesktop.PrivilegeProxy" in labels:
                ard_on = True

    active: list[str] = []
    if ssh_on:
        active.append("Remote Login (SSH :22)")
    if vnc_on:
        active.append("Screen Sharing (VNC :5900)")
    if ard_on:
        active.append("Remote Management (ARD)")

    return {
        "ssh_enabled": ssh_on,
        "screen_sharing_enabled": vnc_on,
        "remote_management_enabled": ard_on,
        "active_services": active,
    }


def _scan_ssh_authorized_keys(home: Path | None = None) -> dict[str, Any]:
    """Read ONLY public key counts, comments, and SHA-256 fingerprints from ~/.ssh/authorized_keys.

    NEVER touches private keys (`id_*`) or outputs raw key bodies.
    """
    auth_path = (home or Path.home()) / ".ssh" / "authorized_keys"
    if not auth_path.is_file() or auth_path.is_symlink():
        return {"count": 0, "keys": []}
    keys: list[dict[str, str]] = []
    try:
        text = auth_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {"count": 0, "keys": []}

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        # Handle optional SSH options prefix before ssh-* / ecdsa-* / sk-*
        key_idx = -1
        for i, tok in enumerate(parts):
            if tok.startswith(("ssh-", "ecdsa-sha2-", "sk-ssh-", "sk-ecdsa-")):
                key_idx = i
                break
        if key_idx < 0 or key_idx + 1 >= len(parts):
            continue
        algo = parts[key_idx]
        b64 = parts[key_idx + 1]
        comment = " ".join(parts[key_idx + 2 :]).strip()[:80] or "(no label)"
        fp = ""
        try:
            blob = base64.b64decode(b64.encode("ascii"), validate=True)
            fp = "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii").rstrip("=")[:24]
        except ValueError:
            fp = "unparsed"
        keys.append({"algorithm": algo, "comment": comment, "fingerprint": fp})
        if len(keys) >= 30:
            break
    return {"count": len(keys), "keys": keys}


def _check_codesign_signed(binary_path: str) -> str:
    """Return 'signed', 'unsigned', or 'missing' for a startup item executable."""
    if not binary_path or not os.path.exists(binary_path):
        return "missing"
    if binary_path.startswith(("/System/", "/usr/libexec/", "/usr/sbin/", "/usr/bin/", "/bin/")):
        return "signed"
    if sys.platform != "darwin":
        return "unknown"
    rc, _out, _err = _run_cmd(["/usr/bin/codesign", "-v", binary_path], timeout=2.0)
    return "signed" if rc == 0 else "unsigned"


def _scan_launch_items(home: Path | None = None, *, verify_signatures: bool = True) -> dict[str, Any]:
    """Scan user & system LaunchAgents/LaunchDaemons (read-only plist inspection)."""
    h = home or Path.home()
    roots = [
        ("user_agent", h / "Library" / "LaunchAgents"),
        ("global_agent", Path("/Library/LaunchAgents")),
        ("global_daemon", Path("/Library/LaunchDaemons")),
    ]
    items: list[dict[str, Any]] = []
    unsigned: list[dict[str, Any]] = []
    sig_cache: dict[str, str] = {}

    for scope, root in roots:
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for plist_file in entries:
            if plist_file.suffix.lower() != ".plist" or not plist_file.is_file() or plist_file.is_symlink():
                continue
            label = plist_file.stem
            program = ""
            disabled = False
            try:
                with open(plist_file, "rb") as fh:
                    obj = plistlib.load(fh)
                if isinstance(obj, dict):
                    label = str(obj.get("Label") or label)
                    disabled = bool(obj.get("Disabled", False))
                    prog = obj.get("Program")
                    args = obj.get("ProgramArguments")
                    if isinstance(prog, str) and prog:
                        program = prog
                    elif isinstance(args, list) and args and isinstance(args[0], str):
                        program = args[0]
            except (OSError, plistlib.InvalidFileException, ValueError):
                program = ""

            sig_status = "skipped"
            if verify_signatures and program and not disabled:
                if program not in sig_cache:
                    sig_cache[program] = _check_codesign_signed(program)
                sig_status = sig_cache[program]

            rec = {
                "label": label,
                "scope": scope,
                "program": program,
                "disabled": disabled,
                "signature": sig_status,
            }
            items.append(rec)
            if sig_status == "unsigned":
                unsigned.append(rec)
            if len(items) >= 120:
                break

    return {"total": len(items), "unsigned_count": len(unsigned), "unsigned": unsigned[:15], "items": items}


def _scan_recent_remote_logins() -> dict[str, Any]:
    """Read recent `last` login entries and surface non-local remote sessions."""
    rc, out, _err = _run_cmd(["/usr/bin/last", "-20"], timeout=4.0)
    if rc != 0:
        return {"available": False, "remote_count": 0, "sessions": []}
    remote: list[dict[str, str]] = []
    for line in out.splitlines():
        s = line.strip()
        if not s or s.startswith(("wtmp", "reboot", "shutdown")):
            continue
        parts = s.split()
        if len(parts) < 5:
            continue
        user, tty = parts[0], parts[1]
        # Local macOS sessions look like: `user console Mon Dec 7 ...` or `user ttys001 Mon Dec 7 ...`
        # Remote SSH sessions include a host/IP in column 2: `user ttys001 198.51.100.4 Mon Dec 7 ...`
        col2 = parts[2]
        is_weekday = col2 in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
        if is_weekday or col2 in ("127.0.0.1", "::1", "localhost"):
            continue
        remote.append({"user": user, "tty": tty, "host": col2, "when": " ".join(parts[3:7])})
        if len(remote) >= 10:
            break
    return {"available": True, "remote_count": len(remote), "sessions": remote}


def _scan_system_shields() -> dict[str, Any]:
    """Check macOS Application Firewall, FileVault disk encryption, and Gatekeeper status."""
    if sys.platform != "darwin":
        return {"firewall": "unknown", "filevault": "unknown", "gatekeeper": "unknown"}

    _, fw_out, _ = _run_cmd(["/usr/libexec/ApplicationFirewall/socketfilterfw", "--getglobalstate"], timeout=3.0)
    fw_low = fw_out.lower()
    firewall = "on" if ("enabled" in fw_low or "state = 1" in fw_low or "state = 2" in fw_low) else ("off" if fw_out else "unknown")

    _, fv_out, _ = _run_cmd(["/usr/bin/fdesetup", "status"], timeout=3.0)
    fv_low = fv_out.lower()
    filevault = "on" if "filevault is on" in fv_low else ("off" if "filevault is off" in fv_low else "unknown")

    _, gk_out, gk_err = _run_cmd(["/usr/sbin/spctl", "--status"], timeout=3.0)
    gk_text = (gk_out + " " + gk_err).lower()
    gatekeeper = "on" if "assessments enabled" in gk_text else ("off" if "assessments disabled" in gk_text else "unknown")

    return {"firewall": firewall, "filevault": filevault, "gatekeeper": gatekeeper}


def _load_latest_baseline(store: AppStore) -> dict[str, Any] | None:
    conn = store.connect()
    try:
        row = conn.execute(
            "SELECT baseline_json, created_at FROM security_snapshots ORDER BY created_at DESC, rowid DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        return {"baseline": json.loads(row["baseline_json"]), "created_at": row["created_at"]}
    except (OSError, ValueError):
        return None
    finally:
        conn.close()


def _save_snapshot(
    store: AppStore,
    *,
    score: int,
    status: str,
    deep_mode: bool,
    drift_count: int,
    summary: dict[str, Any],
    baseline: dict[str, Any],
) -> str:
    snap_id = f"sec_{uuid.uuid4().hex[:12]}"
    with store._write_lock:
        conn = store.connect()
        try:
            conn.execute(
                """
                INSERT INTO security_snapshots (id, score, status, deep_mode, drift_count, summary_json, baseline_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snap_id,
                    int(score),
                    status,
                    1 if deep_mode else 0,
                    int(drift_count),
                    json.dumps(summary, ensure_ascii=False),
                    json.dumps(baseline, ensure_ascii=False),
                    now_iso(),
                ),
            )
            conn.commit()
        finally:
            conn.close()
    return snap_id


def list_security_history(store: AppStore, *, limit: int = 15) -> dict[str, Any]:
    conn = store.connect()
    try:
        rows = conn.execute(
            """
            SELECT id, score, status, deep_mode, drift_count, created_at
            FROM security_snapshots
            ORDER BY created_at DESC, rowid DESC
            LIMIT ?
            """,
            (max(1, min(50, int(limit))),),
        ).fetchall()
        return {"ok": True, "snapshots": [dict(r) for r in rows]}
    finally:
        conn.close()


def scan_intrusion_risks(
    store: AppStore,
    *,
    deep_checks: bool = True,
    save_baseline: bool = True,
    home: Path | None = None,
) -> dict[str, Any]:
    """Run read-only external intrusion & exposure checks and compare against previous baseline."""
    listeners_info = _scan_external_tcp_listeners()
    ext_listeners = listeners_info["external"]
    remote_info = _scan_remote_access(ext_listeners)
    shields = _scan_system_shields()

    checks: list[dict[str, Any]] = []
    score = 100

    # 1. Remote Access Exposure
    active_remote = remote_info["active_services"]
    if active_remote:
        score -= 15
        checks.append(
            {
                "id": "remote_access",
                "status": "warn",
                "title_en": "Remote Access Services",
                "title_zh": "系统远程访问入口",
                "detail_en": f"Enabled: {', '.join(active_remote)}. Turn off if you don't remotely log in to this Mac.",
                "detail_zh": f"已开启：{', '.join(active_remote)}。如无需远程连接本机，建议前往系统设置关闭。",
                "action": "sharing",
                "action_en": "Open Sharing Settings",
                "action_zh": "前往「共享」设置",
                "data": remote_info,
            }
        )
    else:
        checks.append(
            {
                "id": "remote_access",
                "status": "ok",
                "title_en": "Remote Access Services",
                "title_zh": "系统远程访问入口",
                "detail_en": "Remote Login (SSH), Screen Sharing (VNC), and Remote Management are all off.",
                "detail_zh": "远程登录（SSH）、屏幕共享与远程管理均已关闭，无直接远程入口。",
                "action": "",
                "data": remote_info,
            }
        )

    # 2. External Network Listeners
    if ext_listeners:
        deduct = min(20, 5 * len(ext_listeners))
        score -= deduct
        preview = ", ".join(f"{x.get('label') or x['process']}:{x['port']}" for x in ext_listeners[:5])
        more = f" (+{len(ext_listeners) - 5})" if len(ext_listeners) > 5 else ""
        checks.append(
            {
                "id": "external_ports",
                "status": "warn",
                "title_en": "Externally Reachable Ports",
                "title_zh": "对外开放网络端口",
                "detail_en": f"{len(ext_listeners)} app(s) listening beyond localhost: {preview}{more}. ({listeners_info['loopback_count']} local-only services safe.)",
                "detail_zh": f"发现 {len(ext_listeners)} 个对外网/局域网开放的监听端口：{preview}{more}（另有 {listeners_info['loopback_count']} 个仅限本机安全运行）。",
                "action": "firewall",
                "action_en": "Review Network & Firewall",
                "action_zh": "检查网络与防火墙",
                "data": listeners_info,
            }
        )
    else:
        checks.append(
            {
                "id": "external_ports",
                "status": "ok",
                "title_en": "Externally Reachable Ports",
                "title_zh": "对外开放网络端口",
                "detail_en": f"Zero externally bound TCP ports ({listeners_info['loopback_count']} safe localhost-only services).",
                "detail_zh": f"未发现对外开放的监听端口（{listeners_info['loopback_count']} 个服务均仅限本机访问）。",
                "action": "",
                "data": listeners_info,
            }
        )

    # 6. macOS Core Defenses (available in Starter Level 1)
    off_shields: list[str] = []
    off_shields_zh: list[str] = []
    if shields["firewall"] == "off":
        score -= 10
        off_shields.append("Firewall")
        off_shields_zh.append("防火墙")
    if shields["filevault"] == "off":
        score -= 10
        off_shields.append("FileVault Encryption")
        off_shields_zh.append("FileVault 磁盘加密")
    if shields["gatekeeper"] == "off":
        score -= 15
        off_shields.append("Gatekeeper")
        off_shields_zh.append("Gatekeeper 未知应用拦截")

    if off_shields:
        checks.append(
            {
                "id": "system_shields",
                "status": "warn",
                "title_en": "macOS Built-In Protections",
                "title_zh": "macOS 系统基础防护盾",
                "detail_en": f"Disabled: {', '.join(off_shields)}. Enable them in Privacy & Security.",
                "detail_zh": f"以下防护尚未开启：{', '.join(off_shields_zh)}，建议前往「隐私与安全性」开启。",
                "action": "security",
                "action_en": "Open Privacy & Security",
                "action_zh": "打开隐私与安全性",
                "data": shields,
            }
        )
    else:
        checks.append(
            {
                "id": "system_shields",
                "status": "ok",
                "title_en": "macOS Built-In Protections",
                "title_zh": "macOS 系统基础防护盾",
                "detail_en": "Application Firewall, FileVault, and Gatekeeper checks look healthy.",
                "detail_zh": "系统防火墙、磁盘加密与未知应用拦截均处于健康保护状态。",
                "action": "",
                "data": shields,
            }
        )

    # Pro Deep Checks (3, 4, 5) + Baseline Drift
    ssh_keys_info: dict[str, Any] = {"count": 0, "keys": []}
    launch_info: dict[str, Any] = {"total": 0, "unsigned_count": 0, "unsigned": [], "items": []}
    logins_info: dict[str, Any] = {"available": False, "remote_count": 0, "sessions": []}
    drift_alerts: list[dict[str, Any]] = []

    if deep_checks:
        ssh_keys_info = _scan_ssh_authorized_keys(home=home)
        if ssh_keys_info["count"] > 0:
            score -= 8
            labels = ", ".join(k["comment"] for k in ssh_keys_info["keys"][:4])
            checks.append(
                {
                    "id": "ssh_authorized_keys",
                    "status": "warn",
                    "title_en": "SSH Passwordless Keys",
                    "title_zh": "SSH 免密登录授权钥匙",
                    "detail_en": f"{ssh_keys_info['count']} external public key(s) authorized ({labels}). Verify you recognize every device.",
                    "detail_zh": f"检测到 {ssh_keys_info['count']} 把外部免密公钥（{labels}），请确认均为您本人信任的设备。",
                    "action": "",
                    "data": ssh_keys_info,
                }
            )
        else:
            checks.append(
                {
                    "id": "ssh_authorized_keys",
                    "status": "ok",
                    "title_en": "SSH Passwordless Keys",
                    "title_zh": "SSH 免密登录授权钥匙",
                    "detail_en": "No external SSH keys in ~/.ssh/authorized_keys.",
                    "detail_zh": "未发现外部免密登录公钥（~/.ssh/authorized_keys 为空）。",
                    "action": "",
                    "data": ssh_keys_info,
                }
            )

        launch_info = _scan_launch_items(home=home, verify_signatures=True)
        if launch_info["unsigned_count"] > 0:
            score -= min(20, 10 * launch_info["unsigned_count"])
            bad_names = ", ".join(x["label"] for x in launch_info["unsigned"][:4])
            checks.append(
                {
                    "id": "launch_agents",
                    "status": "err" if launch_info["unsigned_count"] >= 2 else "warn",
                    "title_en": "Background Startup Items",
                    "title_zh": "后台持久化自启动项",
                    "detail_en": f"{launch_info['total']} startup item(s) scanned; {launch_info['unsigned_count']} unsigned executable(s): {bad_names}.",
                    "detail_zh": f"共扫描 {launch_info['total']} 个自启动项，发现 {launch_info['unsigned_count']} 个未通过代码签名的后台程序：{bad_names}。",
                    "action": "login_items",
                    "action_en": "Inspect Login Items",
                    "action_zh": "查看登录项与扩展",
                    "data": {"total": launch_info["total"], "unsigned_count": launch_info["unsigned_count"], "unsigned": launch_info["unsigned"]},
                }
            )
        else:
            checks.append(
                {
                    "id": "launch_agents",
                    "status": "ok",
                    "title_en": "Background Startup Items",
                    "title_zh": "后台持久化自启动项",
                    "detail_en": f"{launch_info['total']} background startup item(s) checked; zero unsigned binaries found.",
                    "detail_zh": f"已核查 {launch_info['total']} 个后台自启动项，未发现未签名的可疑程序。",
                    "action": "",
                    "data": {"total": launch_info["total"], "unsigned_count": 0, "unsigned": []},
                }
            )

        logins_info = _scan_recent_remote_logins()
        if logins_info["remote_count"] > 0:
            score -= 10
            hosts = ", ".join(dict.fromkeys(s["host"] for s in logins_info["sessions"][:4]))
            checks.append(
                {
                    "id": "recent_remote_logins",
                    "status": "warn",
                    "title_en": "Recent Remote Logins",
                    "title_zh": "近期外部远程登录记录",
                    "detail_en": f"{logins_info['remote_count']} remote login session(s) detected from: {hosts}.",
                    "detail_zh": f"近期检测到 {logins_info['remote_count']} 次外部远程登录（来源：{hosts}）。",
                    "action": "sharing",
                    "action_en": "Open Sharing Settings",
                    "action_zh": "检查共享与远程登录",
                    "data": logins_info,
                }
            )
        else:
            checks.append(
                {
                    "id": "recent_remote_logins",
                    "status": "ok",
                    "title_en": "Recent Remote Logins",
                    "title_zh": "近期外部远程登录记录",
                    "detail_en": "No recent external remote logins recorded on this Mac.",
                    "detail_zh": "近期未发现任何外部远程登录记录。",
                    "action": "",
                    "data": logins_info,
                }
            )

    score = max(0, min(100, score))
    overall_status = "ok" if score >= 85 else ("warn" if score >= 60 else "err")

    cur_baseline = {
        "external_ports": sorted(f"{x['process']}:{x['port']}" for x in ext_listeners),
        "launch_labels": sorted(x["label"] for x in launch_info.get("items", [])) if deep_checks else [],
        "authorized_key_fps": sorted(k["fingerprint"] for k in ssh_keys_info.get("keys", [])) if deep_checks else [],
    }

    prev = _load_latest_baseline(store) if deep_checks else None
    if prev and isinstance(prev.get("baseline"), dict):
        pb = prev["baseline"]
        new_ports = sorted(set(cur_baseline["external_ports"]) - set(pb.get("external_ports") or []))
        new_agents = sorted(set(cur_baseline["launch_labels"]) - set(pb.get("launch_labels") or []))
        new_keys = sorted(set(cur_baseline["authorized_key_fps"]) - set(pb.get("authorized_key_fps") or []))
        if new_ports:
            drift_alerts.append(
                {
                    "kind": "new_external_ports",
                    "title_en": f"New external port(s) opened since last scan: {', '.join(new_ports[:5])}",
                    "title_zh": f"较上次基线新增对外监听端口：{', '.join(new_ports[:5])}",
                    "items": new_ports,
                }
            )
        if new_agents:
            drift_alerts.append(
                {
                    "kind": "new_launch_items",
                    "title_en": f"New background startup item(s) added: {', '.join(new_agents[:5])}",
                    "title_zh": f"较上次基线新增后台自启动项：{', '.join(new_agents[:5])}",
                    "items": new_agents,
                }
            )
        if new_keys:
            drift_alerts.append(
                {
                    "kind": "new_authorized_keys",
                    "title_en": f"New SSH authorized key(s) detected ({len(new_keys)})",
                    "title_zh": f"较上次基线新增 {len(new_keys)} 把 SSH 免密公钥",
                    "items": new_keys,
                }
            )

    snapshot_id = ""
    if save_baseline:
        snapshot_id = _save_snapshot(
            store,
            score=score,
            status=overall_status,
            deep_mode=deep_checks,
            drift_count=len(drift_alerts),
            summary={"score": score, "status": overall_status, "checks_count": len(checks)},
            baseline=cur_baseline,
        )

    return {
        "ok": True,
        "read_only": True,
        "scanned_at": now_iso(),
        "snapshot_id": snapshot_id,
        "score": score,
        "status": overall_status,
        "deep_checks": deep_checks,
        "checks": checks,
        "drift_alerts": drift_alerts,
        "previous_baseline_at": prev["created_at"] if prev else "",
    }
