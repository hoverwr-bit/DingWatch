#!/usr/bin/env python3
"""DingWatch editions: community (MIT open source), pro (one-time Ed25519), team.

Community is the public MIT repository (zero IM code, zero Pro code).
Pro-Global is the Apple-notarized commercial build (zero IM code, offline DW2/DK2 Ed25519).
"""

from __future__ import annotations

from typing import Any


EDITIONS = ("community", "pro", "team")

# In private local development this remains False so internal workflows & tests run freely.
# The overseas Pro-Global export flips this to True to enforce signed DW2/DK2 keys at runtime.
ENFORCE_PRO_LICENSE = False

# feature -> minimum edition
FEATURE_MIN: dict[str, str] = {
    # Level 1: Simple / Community (Free · MIT)
    "local_dir": "community",
    "http": "community",
    "mail_emlx": "community",
    "command": "community",
    "fts_search": "community",
    "vision_ocr": "community",
    "mcp_core": "community",
    "backup_plain": "community",
    "smart_filing_basic": "community",
    "security_watch_basic": "community",
    # Level 2: Pro (Personal One-Time DW2 / DingKit Bundle DK2 Ed25519)
    "macos_app": "pro",
    "ocr_queue": "pro",
    "saved_views": "pro",
    "digest": "pro",
    "encrypted_backup": "pro",
    "remote_offload": "pro",
    "cloud_drives": "pro",
    "smart_filing_ocr": "pro",
    "security_watch_deep": "pro",
    "imap_mail": "pro",
    "feishu_connector": "pro",
    "oauth_mail": "pro",
    # Level 3: Team (Studio / Multi-Seat DW2 ed=team / DingKit Team Bundle)
    "team_policy_sync": "team",
    "team_audit_export": "team",
    "shared_nas_team_rules": "team",
}

EDITION_TIERS: list[dict[str, Any]] = [
    {
        "id": "community",
        "level": 1,
        "name": "Starter (Free / MIT)",
        "name_zh": "基础版（免费 / MIT）",
        "tagline": "Local Mac folders, SMB, Apple Mail, RSS, Vision OCR, 1-click AI MCP, Read-Only Storage Doctor & Basic Smart Filing.",
        "tagline_zh": "本机目录、SMB、Apple Mail、RSS 嗅探、端侧 Vision OCR、一键接 AI MCP、只读存储医生与基础桌面整理。",
    },
    {
        "id": "pro",
        "level": 2,
        "name": "Pro (Personal One-Time)",
        "name_zh": "专业版 Pro（个人一次买断）",
        "tagline": "Everything in Starter + Cloud Drives, SSH Remote Offload, OCR-Smart Filing, Menu-Bar Screenshot OCR, Async OCR Queue, Saved Views, Local LLM Digest & Encrypted .dwbak.",
        "tagline_zh": "含基础版全部 + 网盘目录、SSH 远程冷备、OCR 发票/合同智能归档、菜单栏截图识字、异步 OCR、保存视图、本地 LLM 简报与加密备份。",
    },
    {
        "id": "team",
        "level": 3,
        "name": "Team (Shared Studio)",
        "name_zh": "团队版 Team（小团队/工作室）",
        "tagline": "Everything in Pro + Shared Team Space/Rule Policy Export & Import, Shared NAS Templates & Compliance Backup Audit Report.",
        "tagline_zh": "含专业版全部 + 团队空间与分类规则包导入导出、共享 NAS 模板与备份合规审计报告。",
    },
]

_RANK = {name: i for i, name in enumerate(EDITIONS)}


class EditionError(Exception):
    """Raised when a requested feature requires DingWatch Pro."""

    def __init__(self, message: str, feature: str = "", minimum: str = "pro") -> None:
        super().__init__(message)
        self.message = message
        self.feature = feature
        self.minimum = minimum


def detect(data_dir: str = "", keys: dict[str, Any] | None = None, now: float | None = None) -> tuple[str, dict[str, Any]]:
    """Return (edition, info) from the installed DW2/DK2 license."""
    return "community", {"reason": "community-build"}


def features(edition: str | None = None, data_dir: str = "") -> set[str]:
    if edition is None:
        edition = detect(data_dir)[0]
    rank = _RANK.get(edition, 0)
    return {name for name, minimum in FEATURE_MIN.items() if rank >= _RANK[minimum]}


def enabled(feature: str, edition: str | None = None, data_dir: str = "") -> bool:
    return feature in features(edition=edition, data_dir=data_dir)


def require(feature: str, edition: str | None = None, data_dir: str = "", *, enforce: bool | None = None) -> bool:
    should_enforce = ENFORCE_PRO_LICENSE if enforce is None else enforce
    if not should_enforce:
        return True
    cur = edition if edition is not None else detect(data_dir)[0]
    if not enabled(feature, edition=cur, data_dir=data_dir):
        minimum = FEATURE_MIN.get(feature, "pro")
        raise EditionError(
            f"'{feature}' requires DingWatch {minimum.capitalize()} (current: {cur}). "
            "Activate an offline DW2 or DingKit Bundle DK2 key via Settings or: dingwatch license install <key>",
            feature=feature,
            minimum=minimum,
        )
    return True


def describe(data_dir: str = "") -> dict[str, Any]:
    ed, info = detect(data_dir)
    return {
        "edition": ed,
        "enforced": ENFORCE_PRO_LICENSE,
        "features": sorted(features(edition=ed, data_dir=data_dir)),
        "tiers": EDITION_TIERS,
        "license": info,
    }
