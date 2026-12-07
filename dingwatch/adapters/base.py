#!/usr/bin/env python3
"""Base adapter abstractions, rule classification, and content-addressed object helpers."""

from __future__ import annotations

import hashlib
import os
import stat
import uuid
from typing import Any

from ..store import AppError, AppStore

TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".json", ".jsonl", ".csv", ".tsv", ".xml", ".yaml", ".yml",
    ".ini", ".cfg", ".conf", ".log", ".html", ".htm", ".py", ".js", ".ts", ".sh", ".sql",
}

PROTECTED_DIRS = {
    ".ssh", ".aws", ".gnupg", ".kube", ".docker", "keychains",
}
PROTECTED_FILES = {
    ".env", ".netrc", ".npmrc", ".pypirc", ".git-credentials",
    "id_rsa", "id_ed25519", "id_ecdsa", "credentials", "cookies", "login data",
}
SENSITIVE_ENV_TOKENS = ("KEY", "UIN", "SECRET", "TOKEN", "PASSWORD", "PASSWD", "AUTH")


def sanitized_subprocess_env() -> dict[str, str]:
    """Return a copy of os.environ stripped of secret/IM credential variables."""
    return {
        k: v
        for k, v in os.environ.items()
        if not any(tok in k.upper() for tok in SENSITIVE_ENV_TOKENS)
    }


def is_protected_path(path: str) -> bool:
    for candidate in {os.path.abspath(path), os.path.realpath(path)}:
        parts = [part.lower() for part in candidate.split(os.sep) if part]
        if any(part in PROTECTED_DIRS for part in parts):
            return True
        if len(parts) >= 2 and parts[-2] == ".config" and parts[-1] == "gh":
            return True
        name = parts[-1] if parts else ""
        if name in PROTECTED_FILES or name.startswith(".env.") or name.endswith((".pem", ".p12", ".pfx", ".key", ".kdbx")):
            return True
    return False


def classify_tags(watcher: dict[str, Any], *text_fields: str, extra_tags: list[str] | None = None) -> list[str]:
    """Apply collection default tags + pattern=tag classification rules."""
    tags = list(watcher.get("collection_tags", []))
    for t in extra_tags or []:
        if t and t not in tags:
            tags.append(t)
    haystack = " ".join(f for f in text_fields if f).lower()
    for rule in watcher.get("collection_rules", []):
        pattern = str(rule.get("match") or "").lower()
        tag = str(rule.get("tag") or "").strip()
        if not pattern or not tag:
            continue
        matched = any(
            (f.lower().endswith(pattern) if pattern.startswith(".") else pattern in f.lower())
            for f in text_fields
            if f
        ) or (not pattern.startswith(".") and pattern in haystack)
        if matched and tag not in tags:
            tags.append(tag)
    return tags


def extract_preview_text(data: bytes, filename: str, max_chars: int = 32000) -> str:
    """Extract UTF-8 text from text-like files for FTS indexing."""
    ext = os.path.splitext(filename.lower())[1]
    if ext not in TEXT_EXTS and b"\x00" in data[:1024]:
        return ""
    if ext not in TEXT_EXTS and len(data) > 512 * 1024:
        return ""
    try:
        text = data[: max_chars * 4].decode("utf-8")
    except UnicodeDecodeError:
        if ext not in TEXT_EXTS:
            return ""
        text = data[: max_chars * 4].decode("utf-8", errors="replace")
    if "\x00" in text:
        return ""
    return text[:max_chars]


class ObjectIngestor:
    """Writes immutable content-addressed blobs under <data_root>/objects/<aa>/<sha256>."""

    def __init__(self, store: AppStore) -> None:
        self.store = store

    def _object_relpath(self, digest: str) -> str:
        return os.path.join("objects", digest[:2], digest)

    def ingest_file(self, path: str, expected_size: int) -> tuple[str, str, int]:
        digest = hashlib.sha256()
        total = 0
        temp = None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags)
        try:
            with os.fdopen(fd, "rb") as source:
                pre = os.fstat(source.fileno())
                if not stat.S_ISREG(pre.st_mode) or pre.st_size != expected_size:
                    raise AppError("Source file changed before reading", 409, "source_changed")
                temp = os.path.join(self.store.objects_dir, f".incoming-{uuid.uuid4().hex}")
                with open(temp, "xb") as target:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        digest.update(chunk)
                        target.write(chunk)
                        total += len(chunk)
                    target.flush()
                    os.fsync(target.fileno())
                post = os.fstat(source.fileno())
                current = os.stat(path, follow_symlinks=False)
                sig = lambda v: (v.st_dev, v.st_ino, v.st_size, v.st_mtime_ns)
                if sig(pre) != sig(post) or sig(post) != sig(current):
                    raise AppError("Source file changed during read", 409, "source_changed")
            value = digest.hexdigest()
            relative = self._object_relpath(value)
            final = os.path.join(self.store.root, relative)
            os.makedirs(os.path.dirname(final), mode=0o700, exist_ok=True)
            if os.path.exists(final):
                os.unlink(temp)
            else:
                os.chmod(temp, 0o600)
                os.replace(temp, final)
            temp = None
            return relative, value, total
        finally:
            if temp and os.path.exists(temp):
                os.unlink(temp)

    def ingest_bytes(self, data: bytes) -> tuple[str, str, int]:
        value = hashlib.sha256(data).hexdigest()
        relative = self._object_relpath(value)
        final = os.path.join(self.store.root, relative)
        if not os.path.exists(final):
            os.makedirs(os.path.dirname(final), mode=0o700, exist_ok=True)
            temp = f"{final}.tmp-{uuid.uuid4().hex}"
            try:
                with open(temp, "xb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(temp, 0o600)
                os.replace(temp, final)
            finally:
                if os.path.exists(temp):
                    os.unlink(temp)
        return relative, value, len(data)


class BaseAdapter:
    """Common interface implemented by every DingWatch source adapter."""

    name: str = ""
    label: str = ""
    description: str = ""

    def __init__(self, store: AppStore, objects: ObjectIngestor) -> None:
        self.store = store
        self.objects = objects

    def test_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def collect(self, watcher: dict[str, Any], *, confirm_large: bool = False) -> tuple[str, dict[str, Any], str | None]:
        raise NotImplementedError
