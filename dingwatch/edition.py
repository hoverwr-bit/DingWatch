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
    # Community (MIT)
    "local_dir": "community",
    "http": "community",
    "mail_emlx": "community",
    "command": "community",
    "fts_search": "community",
    "vision_ocr": "community",
    "mcp_core": "community",
    "backup_plain": "community",
    # Pro (offline DW2 / DingKit Bundle DK2 Ed25519)
    "macos_app": "pro",
    "ocr_queue": "pro",
    "saved_views": "pro",
    "digest": "pro",
    "encrypted_backup": "pro",
    "remote_offload": "pro",
    "cloud_drives": "pro",
}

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
        "license": info,
    }
