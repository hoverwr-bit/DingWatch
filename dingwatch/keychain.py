#!/usr/bin/env python3
"""OS-native Keychain credential store for DingWatch connectors (zero plaintext in SQLite).

On macOS, secrets are stored in the user's login Keychain via `/usr/bin/security`
under service `dev.dingkit.dingwatch` so SQLite `watchers.config_json` only ever holds
opaque `keychain:<kind>:<account>` references.

For isolated unit tests (or Linux/CI without macOS Keychain), setting
`DINGWATCH_KEYCHAIN_FILE` routes storage to a `0600` private JSON file.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from .store import AppError, atomic_write

SERVICE_NAME = "dev.dingkit.dingwatch"
_REF_RE = re.compile(r"^keychain:[a-z0-9_]{2,20}:[a-zA-Z0-9._@+-]{2,120}$")


def make_ref(kind: str, account_id: str) -> str:
    clean_kind = re.sub(r"[^a-z0-9_]", "_", kind.lower()).strip("_")[:20]
    clean_acc = re.sub(r"[^a-zA-Z0-9._@+-]", "_", account_id.strip())[:120]
    ref = f"keychain:{clean_kind}:{clean_acc}"
    validate_ref(ref)
    return ref


def validate_ref(ref: str) -> str:
    val = str(ref or "").strip()
    if not _REF_RE.match(val):
        raise AppError("Invalid Keychain credential reference format", 400, "invalid_credential_ref")
    return val


def _vault_file() -> Path | None:
    env_path = os.environ.get("DINGWATCH_KEYCHAIN_FILE", "").strip()
    if env_path:
        return Path(env_path)
    if sys.platform != "darwin":
        return Path.home() / ".config" / "dingwatch" / "vault.json"
    return None


def _load_file_vault(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_file_vault(path: Path, data: dict[str, str]) -> None:
    atomic_write(str(path), (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), mode=0o600)


def store_secret(ref: str, secret: str) -> str:
    """Persist a secret in macOS Keychain (or isolated 0600 vault file) and return its ref."""
    clean_ref = validate_ref(ref)
    val = str(secret or "")
    if not val:
        raise AppError("Credential value cannot be empty", 400, "empty_secret")

    vfile = _vault_file()
    if vfile is not None:
        data = _load_file_vault(vfile)
        data[clean_ref] = val
        _save_file_vault(vfile, data)
        return clean_ref

    # macOS Keychain: feed command over stdin (`security -i`) using hex (-X) so the secret never appears in argv/ps.
    hex_val = val.encode("utf-8").hex()
    cmd_line = f'add-generic-password -U -s "{SERVICE_NAME}" -a "{clean_ref}" -X {hex_val}\n'
    proc = subprocess.run(
        ["/usr/bin/security", "-i"],
        input=cmd_line,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if proc.returncode != 0 or (proc.stderr or "").strip():
        raise AppError("Failed to store credential in macOS Keychain", 500, "keychain_store_failed")
    return clean_ref


def load_secret(ref: str) -> str | None:
    """Retrieve a secret by its opaque Keychain reference (returns None if missing)."""
    clean_ref = validate_ref(ref)
    vfile = _vault_file()
    if vfile is not None:
        return _load_file_vault(vfile).get(clean_ref)

    proc = subprocess.run(
        ["/usr/bin/security", "find-generic-password", "-s", SERVICE_NAME, "-a", clean_ref, "-w"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout.rstrip("\r\n")


def delete_secret(ref: str) -> bool:
    clean_ref = validate_ref(ref)
    vfile = _vault_file()
    if vfile is not None:
        data = _load_file_vault(vfile)
        if clean_ref in data:
            del data[clean_ref]
            _save_file_vault(vfile, data)
            return True
        return False

    proc = subprocess.run(
        ["/usr/bin/security", "delete-generic-password", "-s", SERVICE_NAME, "-a", clean_ref],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    return proc.returncode == 0


def has_secret(ref: str) -> bool:
    return bool(load_secret(ref))
