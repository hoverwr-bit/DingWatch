#!/usr/bin/env python3
"""Atomic, verifiable, and restorable local snapshot backup engine."""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import stat
import subprocess
import tarfile
import uuid
from typing import Any

from .store import (
    AppError,
    AppStore,
    assert_write_allowed,
    atomic_json,
    now_dt,
    now_iso,
    path_within,
    resolve_path,
    sha256_file,
)

MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_MANIFEST_FILES = 100000


def safe_relative(value: Any) -> str:
    if not isinstance(value, str) or not value or "\x00" in value or "\\" in value:
        raise AppError("Backup manifest contains invalid path", 503, "manifest_invalid")
    path = pathlib.PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise AppError("Backup manifest contains unsafe path", 503, "manifest_invalid")
    return str(path)


def read_manifest(backup_path: str) -> dict[str, Any]:
    manifest_path = os.path.join(backup_path, "manifest.json")
    if os.path.islink(manifest_path) or not os.path.isfile(manifest_path):
        raise AppError("Backup manifest is missing", 404, "manifest_missing")
    size = os.stat(manifest_path, follow_symlinks=False).st_size
    if size > MAX_MANIFEST_BYTES:
        raise AppError("Backup manifest exceeds size limit", 413, "manifest_too_large")
    with open(manifest_path, "rb") as handle:
        raw = handle.read(MAX_MANIFEST_BYTES + 1)
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError):
        raise AppError("Backup manifest is corrupted", 503, "manifest_invalid")
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != 1
        or not isinstance(manifest.get("files"), list)
    ):
        raise AppError("Unsupported backup manifest schema", 503, "manifest_invalid")
    if len(manifest["files"]) > MAX_MANIFEST_FILES:
        raise AppError("Backup manifest file count exceeds limit", 413, "manifest_too_large")
    seen: set[str] = set()
    for row in manifest["files"]:
        if not isinstance(row, dict):
            raise AppError("Invalid manifest file record", 503, "manifest_invalid")
        relative = safe_relative(row.get("path"))
        if relative == "manifest.json" or relative in seen:
            raise AppError("Duplicate or reserved manifest path", 503, "manifest_invalid")
        seen.add(relative)
        row["path"] = relative
        if not isinstance(row.get("sha256"), str) or len(row["sha256"]) != 64:
            raise AppError("Invalid manifest SHA256 digest", 503, "manifest_invalid")
        try:
            fsize = int(row.get("size"))
        except (TypeError, ValueError):
            raise AppError("Invalid manifest file size", 503, "manifest_invalid")
        if fsize < 0:
            raise AppError("Invalid manifest file size", 503, "manifest_invalid")
        row["size"] = fsize
    return manifest


def _run_openssl_with_passphrase(args: list[str], passphrase: str) -> None:
    """Invoke openssl passing the passphrase strictly over an anonymous pipe FD (never argv/env/disk)."""
    openssl = shutil.which("openssl")
    if not openssl:
        raise AppError("openssl CLI is required for encrypted .dwbak snapshots", 503, "openssl_missing")
    r_fd, w_fd = os.pipe()
    try:
        os.write(w_fd, (passphrase + "\n").encode("utf-8"))
        os.close(w_fd)
        w_fd = -1
        proc = subprocess.run(
            [openssl, *args, "-pass", f"fd:{r_fd}"],
            pass_fds=(r_fd,),
            capture_output=True,
            timeout=180,
        )
        if proc.returncode != 0:
            raise AppError("Encrypted backup operation failed (check passphrase)", 400, "crypto_failed")
    finally:
        if w_fd >= 0:
            os.close(w_fd)
        os.close(r_fd)


def _safe_extract_tar_gz(archive_path: str, dest_dir: str) -> None:
    """Safely extract a tar.gz archive rejecting symlinks, absolute paths, and '..' traversal."""
    with tarfile.open(archive_path, "r:gz") as tf:
        for member in tf.getmembers():
            if member.issym() or member.islnk() or member.isdev():
                raise AppError("Encrypted archive contains unsafe link/device entry", 403, "unsafe_archive")
            rel = safe_relative(member.name.lstrip("./")) if member.name not in (".", "./") else ""
            if not rel:
                continue
            target = os.path.realpath(os.path.join(dest_dir, *pathlib.PurePosixPath(rel).parts))
            if not path_within(target, dest_dir):
                raise AppError("Encrypted archive entry escapes destination", 403, "unsafe_archive")
            if member.isdir():
                os.makedirs(target, mode=0o700, exist_ok=True)
            elif member.isfile():
                os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
                src = tf.extractfile(member)
                if src is not None:
                    with open(target, "wb") as out:
                        shutil.copyfileobj(src, out, 1024 * 1024)
                    os.chmod(target, 0o600)


class BackupEngine:
    """Produces verifiable, read-back-checked, atomic backups and safe restores."""

    def __init__(self, store: AppStore) -> None:
        self.store = store

    def _target(self, raw: str | None) -> str:
        target = resolve_path(raw or self.store.backups_dir, "Backup directory")
        if path_within(target, self.store.objects_dir) or path_within(self.store.objects_dir, target):
            raise AppError("Backup directory cannot overlap with objects directory", 403, "unsafe_target")
        return target

    def _copy_verified(self, source: str, destination: str, expected_hash: str | None = None) -> dict[str, Any]:
        if os.path.islink(source) or not os.path.isfile(source):
            raise AppError("Backup source is not a regular file", 409, "source_invalid")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(source, flags)
        digest = hashlib.sha256()
        total = 0
        with os.fdopen(fd, "rb") as src:
            pre = os.fstat(src.fileno())
            if not stat.S_ISREG(pre.st_mode):
                raise AppError("Backup source is not a regular file", 409, "source_invalid")
            os.makedirs(os.path.dirname(destination), mode=0o700, exist_ok=True)
            with open(destination, "xb") as dst:
                while True:
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
                    total += len(chunk)
                    dst.write(chunk)
                dst.flush()
                os.fsync(dst.fileno())
            post = os.fstat(src.fileno())
            if (pre.st_dev, pre.st_ino, pre.st_size, pre.st_mtime_ns) != (
                post.st_dev,
                post.st_ino,
                post.st_size,
                post.st_mtime_ns,
            ):
                raise AppError("Backup source changed during read", 409, "source_changed")
        os.chmod(destination, 0o600)
        value = digest.hexdigest()
        if expected_hash and value != expected_hash:
            raise AppError("Backup source digest mismatch", 409, "source_hash_mismatch")
        copied_hash, copied_size = sha256_file(destination)
        if copied_hash != value or copied_size != total:
            raise AppError("Backup read-back verification failed", 409, "copy_verify_failed")
        return {"sha256": value, "size": total}

    def _verify_path(self, backup_path: str) -> dict[str, Any]:
        manifest = read_manifest(backup_path)
        errors: list[dict[str, str]] = []
        checked = 0
        total = 0
        for row in manifest["files"]:
            path = os.path.join(backup_path, *pathlib.PurePosixPath(row["path"]).parts)
            try:
                if os.path.islink(path) or not os.path.isfile(path):
                    raise AppError("File missing or not a regular file", 404, "file_missing")
                digest, size = sha256_file(path)
                if size != row["size"] or digest != row["sha256"]:
                    raise AppError("Digest or size mismatch", 409, "hash_mismatch")
                checked += 1
                total += size
            except (AppError, OSError) as exc:
                errors.append(
                    {"path": row["path"], "error": exc.message if isinstance(exc, AppError) else "read_failed"}
                )
        status = (
            "verified"
            if not errors
            else ("missing" if all(row["error"] == "File missing or not a regular file" for row in errors) else "failed")
        )
        return {
            "status": status,
            "checked": checked,
            "total": len(manifest["files"]),
            "bytes": total,
            "errors": errors,
            "manifest": manifest,
        }

    def run_backup(
        self,
        collection_id: str = "all",
        target: str | None = None,
        confirm_large: bool = False,
        passphrase: str | None = None,
    ) -> dict[str, Any]:
        collection_id = collection_id or "all"
        clean_pass = (passphrase or "").strip()
        if passphrase is not None and clean_pass and len(clean_pass) < 6:
            raise AppError("Backup encryption passphrase must be at least 6 characters", 400, "weak_passphrase")
        with self.store.coordinator.run("backup:" + collection_id):
            run_id = self.store.start_run("backup", collection_id)
            backup_id = None
            staging = None
            try:
                if collection_id != "all" and not self.store.get_collection(collection_id):
                    raise AppError("Collection not found", 404, "not_found")
                target_dir = self._target(target)
                collections = self.store.list_collections()
                selected = collections if collection_id == "all" else [c for c in collections if c["id"] == collection_id]
                if collection_id == "all" and not selected:
                    raise AppError("No collections available to back up", 409, "no_collections")
                item_rows: list[dict[str, Any]] = []
                for col in selected:
                    item_rows.extend(self.store.items_for_backup(col["id"]))
                unique_objects: dict[str, dict[str, Any]] = {}
                for row in item_rows:
                    if row.get("object_path"):
                        unique_objects[row["sha256"]] = row
                database_size = os.path.getsize(self.store.db_path)
                wal_path = self.store.db_path + "-wal"
                if os.path.isfile(wal_path):
                    database_size += os.path.getsize(wal_path)
                estimated = sum(row["size"] for row in unique_objects.values()) + database_size
                space = assert_write_allowed(target_dir, estimated, confirm_large)
                if os.path.exists(target_dir) and (os.path.islink(target_dir) or not os.path.isdir(target_dir)):
                    raise AppError("Backup target must be a regular directory", 403, "unsafe_target")
                os.makedirs(target_dir, mode=0o700, exist_ok=True)
                token = uuid.uuid4().hex[:12]
                name = f"DingWatch-{now_dt().strftime('%Y%m%d-%H%M%S')}-{token}"
                final = os.path.join(target_dir, name)
                staging = os.path.join(target_dir, f".dingwatch-staging-{token}")
                if os.path.exists(final) or os.path.exists(staging):
                    raise AppError("Backup batch directory already exists", 409, "backup_exists")
                backup_id = self.store.create_backup(collection_id, final)
                os.makedirs(staging, mode=0o700)
                manifest_files: list[dict[str, Any]] = []
                for digest, row in sorted(unique_objects.items()):
                    relative = safe_relative(row["object_path"])
                    source = os.path.join(self.store.root, *pathlib.PurePosixPath(relative).parts)
                    if not path_within(source, self.store.objects_dir):
                        raise AppError("Object path escapes objects directory", 409, "source_invalid")
                    destination = os.path.join(staging, "objects", digest)
                    result = self._copy_verified(source, destination, digest)
                    manifest_files.append({"path": "objects/" + digest, "size": result["size"], "sha256": result["sha256"]})
                snapshot = self.store.task_snapshot(None if collection_id == "all" else collection_id)
                metadata_path = os.path.join(staging, "metadata.json")
                atomic_json(metadata_path, snapshot)
                mdigest, msize = sha256_file(metadata_path)
                manifest_files.append({"path": "metadata.json", "size": msize, "sha256": mdigest})
                database_path = os.path.join(staging, "metadata.sqlite3")
                self.store.sqlite_snapshot(database_path, collection_id=collection_id)
                db_res = self._copy_verified(database_path, database_path + ".verified")
                os.replace(database_path + ".verified", database_path)
                manifest_files.append({"path": "metadata.sqlite3", "size": db_res["size"], "sha256": db_res["sha256"]})
                encrypted = bool(clean_pass)
                if encrypted:
                    # Pack verified staging payload into tar.gz and encrypt to archive.dwbak (AES-256-CBC + PBKDF2 200k)
                    tar_tmp = os.path.join(staging, ".payload.tar.gz")
                    dwbak_path = os.path.join(staging, "archive.dwbak")
                    with tarfile.open(tar_tmp, "w:gz") as tf:
                        for row in sorted(manifest_files, key=lambda r: r["path"]):
                            full_p = os.path.join(staging, *pathlib.PurePosixPath(row["path"]).parts)
                            tf.add(full_p, arcname=row["path"], recursive=False)
                    _run_openssl_with_passphrase(
                        ["enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-salt", "-in", tar_tmp, "-out", dwbak_path],
                        clean_pass,
                    )
                    os.chmod(dwbak_path, 0o600)
                    os.unlink(tar_tmp)
                    # Remove plaintext staged files so only encrypted archive.dwbak remains
                    for row in manifest_files:
                        p = os.path.join(staging, *pathlib.PurePosixPath(row["path"]).parts)
                        if os.path.isfile(p):
                            os.unlink(p)
                    obj_dir_stage = os.path.join(staging, "objects")
                    if os.path.isdir(obj_dir_stage):
                        shutil.rmtree(obj_dir_stage, ignore_errors=True)
                    edig, esize = sha256_file(dwbak_path)
                    manifest_files = [{"path": "archive.dwbak", "size": esize, "sha256": edig}]

                manifest = {
                    "schema_version": 1,
                    "app": "DingWatch",
                    "backup_id": backup_id,
                    "collection_id": collection_id,
                    "encrypted": encrypted,
                    "created_at": now_iso(),
                    "files": sorted(manifest_files, key=lambda row: row["path"]),
                    "total_bytes": sum(row["size"] for row in manifest_files),
                    "space_precheck": space,
                }
                manifest_path = os.path.join(staging, "manifest.json")
                atomic_json(manifest_path, manifest)
                os.rename(staging, final)
                staging = None
                verification = self._verify_path(final)
                manifest_digest, _ = sha256_file(os.path.join(final, "manifest.json"))
                status = verification["status"]
                stats = {
                    "files": len(manifest_files),
                    "bytes": manifest["total_bytes"],
                    "checked": verification["checked"],
                    "errors": verification["errors"],
                }
                error = None if status == "verified" else "Post-backup verification failed"
                self.store.finish_backup(
                    backup_id, status, len(manifest_files), manifest["total_bytes"], manifest_digest, error
                )
                self.store.finish_run(run_id, "success" if status == "verified" else "failed", stats, error)
                self.store.mark_backup_policy_run(collection_id)
                return {
                    "run_id": run_id,
                    "backup_id": backup_id,
                    "status": status,
                    "path": final,
                    "stats": stats,
                    "error": error,
                }
            except AppError as exc:
                if backup_id:
                    self.store.finish_backup(backup_id, "failed", error=exc.message)
                self.store.finish_run(run_id, "failed", {}, exc.message)
                self.store.mark_backup_policy_run(collection_id)
                return {"run_id": run_id, "backup_id": backup_id, "status": "failed", "error": exc.message}
            except Exception as exc:
                error = f"Backup internal error: {type(exc).__name__}"
                if backup_id:
                    self.store.finish_backup(backup_id, "failed", error=error)
                self.store.finish_run(run_id, "failed", {}, error)
                self.store.mark_backup_policy_run(collection_id)
                return {"run_id": run_id, "backup_id": backup_id, "status": "failed", "error": error}
            finally:
                if staging and os.path.isdir(staging) and not os.path.islink(staging):
                    shutil.rmtree(staging)

    def verify_backup(self, backup_id: str) -> dict[str, Any]:
        backup = self.store.get_backup(backup_id)
        if not backup:
            raise AppError("Backup not found", 404, "not_found")
        with self.store.coordinator.run("verify:" + backup_id):
            run_id = self.store.start_run("verify", backup["collection_id"], backup_id)
            try:
                result = self._verify_path(backup["path"])
                stats = {
                    "checked": result["checked"],
                    "total": result["total"],
                    "bytes": result["bytes"],
                    "errors": result["errors"],
                }
                error = None if result["status"] == "verified" else "Backup integrity check failed"
                manifest_digest, _ = sha256_file(os.path.join(backup["path"], "manifest.json"))
                self.store.finish_backup(
                    backup_id, result["status"], result["total"], result["bytes"], manifest_sha256=manifest_digest, error=error
                )
                self.store.finish_run(run_id, "success" if result["status"] == "verified" else "failed", stats, error)
                result.update({"run_id": run_id, "backup_id": backup_id, "error": error})
                result.pop("manifest", None)
                return result
            except AppError as exc:
                self.store.finish_backup(
                    backup_id,
                    "missing" if exc.code == "manifest_missing" else "failed",
                    manifest_sha256=backup["manifest_sha256"],
                    error=exc.message,
                )
                self.store.finish_run(run_id, "failed", {}, exc.message)
                return {"run_id": run_id, "backup_id": backup_id, "status": "failed", "error": exc.message, "errors": []}

    def restore_backup(
        self, backup_id: str, target: str, confirm_large: bool = False, passphrase: str | None = None
    ) -> dict[str, Any]:
        backup = self.store.get_backup(backup_id)
        if not backup:
            raise AppError("Backup not found", 404, "not_found")
        with self.store.coordinator.run("restore:" + backup_id):
            run_id = self.store.start_run("restore", backup["collection_id"], backup_id)
            staging = None
            try:
                target_dir = resolve_path(target, "Restore directory")
                if os.path.exists(target_dir):
                    raise AppError("Restore target must be a new, non-existent directory", 409, "restore_target_exists")
                if path_within(target_dir, self.store.objects_dir) or path_within(target_dir, self.store.backups_dir):
                    raise AppError("Cannot restore inside objects or backups directories", 403, "unsafe_target")
                parent = os.path.dirname(target_dir)
                if not os.path.isdir(parent) or os.path.islink(parent):
                    raise AppError("Parent of restore target must exist and not be a symlink", 404, "restore_parent_missing")
                verification = self._verify_path(backup["path"])
                if verification["status"] != "verified":
                    raise AppError("Backup failed verification; restore aborted", 409, "backup_not_verified")
                manifest = verification["manifest"]
                assert_write_allowed(parent, verification["bytes"] * (2 if manifest.get("encrypted") else 1), confirm_large)
                staging = os.path.join(parent, f".dingwatch-restore-{uuid.uuid4().hex}")
                os.makedirs(staging, mode=0o700)
                restored = 0
                if manifest.get("encrypted"):
                    clean_pass = (passphrase or "").strip()
                    if not clean_pass:
                        raise AppError("Passphrase is required to restore an encrypted .dwbak snapshot", 401, "passphrase_required")
                    enc_src = os.path.join(backup["path"], "archive.dwbak")
                    dec_tar = os.path.join(staging, ".restored.tar.gz")
                    _run_openssl_with_passphrase(
                        ["enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-in", enc_src, "-out", dec_tar],
                        clean_pass,
                    )
                    try:
                        _safe_extract_tar_gz(dec_tar, staging)
                    finally:
                        if os.path.exists(dec_tar):
                            os.unlink(dec_tar)
                    restored = sum(len(f) for _, _, f in os.walk(staging))
                else:
                    for row in manifest["files"]:
                        relative = pathlib.PurePosixPath(row["path"])
                        source = os.path.join(backup["path"], *relative.parts)
                        destination = os.path.join(staging, *relative.parts)
                        self._copy_verified(source, destination, row["sha256"])
                        restored += 1
                    for row in manifest["files"]:
                        path = os.path.join(staging, *pathlib.PurePosixPath(row["path"]).parts)
                        digest, size = sha256_file(path)
                        if digest != row["sha256"] or size != row["size"]:
                            raise AppError("Post-restore verification failed", 409, "restore_verify_failed")
                os.rename(staging, target_dir)
                staging = None
                stats = {"files": restored, "bytes": verification["bytes"], "verified": True}
                self.store.finish_run(run_id, "success", stats)
                return {
                    "run_id": run_id,
                    "backup_id": backup_id,
                    "status": "restored",
                    "path": target_dir,
                    "stats": stats,
                }
            except AppError as exc:
                self.store.finish_run(run_id, "failed", {}, exc.message)
                return {"run_id": run_id, "backup_id": backup_id, "status": "failed", "error": exc.message}
            except Exception as exc:
                error = f"Restore internal error: {type(exc).__name__}"
                self.store.finish_run(run_id, "failed", {}, error)
                return {"run_id": run_id, "backup_id": backup_id, "status": "failed", "error": error}
            finally:
                if staging and os.path.isdir(staging) and not os.path.islink(staging):
                    shutil.rmtree(staging)
