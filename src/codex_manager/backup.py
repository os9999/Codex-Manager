"""Verified, user-owned backups and restore support for managed Codex files.

Backups contain only explicitly managed text files (``config.toml``, profile
layers, custom agents and ``AGENTS.md``).  Credential stores, API keys, SQLite
history and unrelated Codex files are never copied.  Every file is verified by
SHA-256 on creation, verification and before restore.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

from . import __version__
from .codex_env import ManagedFile, managed_files
from .db import Database
from .util import (
    CodexManagerError,
    FileLock,
    atomic_write_bytes,
    atomic_write_json,
    fsync_dir,
    now_iso,
    parse_iso,
    read_json,
    sha256_bytes,
    sha256_file,
)

MANIFEST_NAME = "manifest.json"
MANAGED_ROOTS = ("config.toml", "AGENTS.md", "agents")
_PROFILE_FILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}\.config\.toml$")
_AGENT_FILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}\.toml$")


class BackupError(CodexManagerError):
    pass


@dataclass(frozen=True)
class BackupFile:
    path: str
    sha256: str | None
    bytes: int
    existed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "sha256": self.sha256,
            "bytes": self.bytes,
            "existed": self.existed,
        }


def _validate_relative(path: str) -> str:
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts or not pure.parts:
        raise BackupError(f"Unsafe backup path: {path!r}")
    if len(pure.parts) == 1:
        name = pure.parts[0]
        if name in ("config.toml", "AGENTS.md") or _PROFILE_FILE_RE.match(name):
            return pure.as_posix()
        raise BackupError(f"Backup path is not a managed Codex file: {path!r}")
    if pure.parts[0] == "agents" and len(pure.parts) == 2 and _AGENT_FILE_RE.match(pure.parts[1]):
        return pure.as_posix()
    raise BackupError(f"Backup path is not a managed Codex file: {path!r}")


def _write_manifest(backup_dir: Path, manifest: dict[str, Any]) -> None:
    atomic_write_json(backup_dir / MANIFEST_NAME, manifest, mode=0o600)


class BackupManager:
    def __init__(self, db: Database, codex_home: Path, backups_dir: Path):
        self.db = db
        self.codex_home = Path(codex_home)
        self.backups_dir = Path(backups_dir)

    def _new_id(self) -> str:
        from datetime import datetime, timezone

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        return f"cm-{stamp}-{uuid.uuid4().hex[:8]}"

    def create(
        self,
        reason: str,
        *,
        extra_paths: Iterable[str] | None = None,
        transaction_id: str | None = None,
        stored: bool = True,
    ) -> dict[str, Any]:
        """Create a verified backup of all managed Codex files.

        Returns a manifest dictionary.  The backup directory is fsynced and
        verified before it is reported as successful.
        """
        if not self.codex_home.is_dir():
            raise BackupError(f"Codex home does not exist: {self.codex_home}")
        backup_id = self._new_id()
        created_at = now_iso()
        backup_dir = self.backups_dir / backup_id
        files_dir = backup_dir / "files"
        files_dir.mkdir(parents=True, exist_ok=False)
        try:
            managed = managed_files(self.codex_home)
            known = {m.relative_path for m in managed}
            requested = list(extra_paths or [])
            for rel in requested:
                rel = _validate_relative(rel)
                if rel not in known:
                    managed.append(ManagedFile(rel, "extra", Path(rel).name))
                    known.add(rel)
            records: list[BackupFile] = []
            total_bytes = 0
            for item in managed:
                rel = _validate_relative(item.relative_path)
                source = self.codex_home / rel
                if not source.is_file():
                    records.append(BackupFile(rel, None, 0, False))
                    continue
                data = source.read_bytes()
                # Defensive: never copy credential-like files or symlink targets.
                if source.is_symlink():
                    raise BackupError(f"Refusing to back up symlinked Codex file: {rel}")
                dest = files_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                os.chmod(dest, 0o600)
                digest = sha256_bytes(data)
                if sha256_file(dest) != digest:
                    raise BackupError(f"Backup verification failed for {rel}")
                records.append(BackupFile(rel, digest, len(data), True))
                total_bytes += len(data)

            manifest: dict[str, Any] = {
                "format": 1,
                "id": backup_id,
                "created_at": created_at,
                "app_version": __version__,
                "reason": reason,
                "codex_home": str(self.codex_home),
                "transaction_id": transaction_id,
                "files": [r.to_dict() for r in records],
                "file_count": sum(1 for r in records if r.existed),
                "total_bytes": total_bytes,
            }
            manifest["manifest_sha256"] = sha256_bytes(
                json.dumps({k: v for k, v in manifest.items() if k != "manifest_sha256"}, sort_keys=True, separators=(",", ":")).encode("utf-8")
            )
            _write_manifest(backup_dir, manifest)
            ok, detail = self.verify_directory(backup_dir)
            if not ok:
                raise BackupError(f"Backup failed verification: {detail}")
            fsync_dir(backup_dir)
            fsync_dir(self.backups_dir)
            if stored:
                self.db.add_backup(
                    {
                        "id": backup_id,
                        "created_at": created_at,
                        "reason": reason,
                        "manifest_path": str(backup_dir / MANIFEST_NAME),
                        "files": manifest["files"],
                        "file_count": manifest["file_count"],
                        "total_bytes": total_bytes,
                        "status": "verified",
                        "transaction_id": transaction_id,
                    }
                )
                self.db.add_event(
                    "info",
                    "backup",
                    "Verified backup created",
                    f"{manifest['file_count']} files, {total_bytes} bytes · {reason}",
                    {"backup_id": backup_id},
                )
            return manifest
        except BaseException:
            with contextlib.suppress(OSError):
                shutil.rmtree(backup_dir)
            raise

    def verify_directory(self, backup_dir: Path) -> tuple[bool, str]:
        manifest = read_json(backup_dir / MANIFEST_NAME, default=None)
        if not isinstance(manifest, dict) or manifest.get("format") != 1:
            return False, "manifest missing or unsupported format"
        expected_sig = manifest.get("manifest_sha256")
        unsigned = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
        actual_sig = sha256_bytes(
            json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        if expected_sig != actual_sig:
            return False, "manifest integrity signature mismatch"
        files_dir = backup_dir / "files"
        for record in manifest.get("files", []):
            try:
                rel = _validate_relative(str(record["path"]))
            except (BackupError, KeyError):
                return False, "manifest contains an unsafe path"
            stored = files_dir / rel
            if record.get("existed"):
                if not stored.is_file():
                    return False, f"missing backup file: {rel}"
                if sha256_file(stored) != record.get("sha256"):
                    return False, f"checksum mismatch: {rel}"
                if stored.stat().st_size != record.get("bytes"):
                    return False, f"size mismatch: {rel}"
            elif stored.exists():
                return False, f"unexpected file in backup: {rel}"
        return True, "ok"

    def verify(self, backup_id: str) -> tuple[bool, str]:
        backup_dir = self.backups_dir / _validate_relative_id(backup_id)
        ok, detail = self.verify_directory(backup_dir)
        if not ok:
            self.db.update_backup_status(backup_id, "failed")
        return ok, detail

    def restore(self, backup_id: str, *, reason: str = "Manual restore", safety_backup: bool = True) -> dict[str, Any]:
        """Restore a verified backup into the active Codex home.

        Restores only the files recorded in the manifest, removes managed agent
        files that did not exist at backup time when they match the manifest's
        record of newly added managed files?  No: absence records are left
        untouched to avoid deleting user work.  Instead, created files are not
        deleted on restore; callers rolling back a transaction use
        :meth:`restore_for_rollback` with the transaction's exact file set.
        """
        return self._restore(backup_id, reason=reason, safety_backup=safety_backup, exact=False)

    def restore_for_rollback(
        self,
        backup_id: str,
        *,
        reason: str,
        paths: Iterable[str],
        created: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return self._restore(
            backup_id,
            reason=reason,
            safety_backup=False,
            exact=True,
            only_paths={_validate_relative(p) for p in paths},
            created=dict(created or {}),
        )

    def _restore(
        self,
        backup_id: str,
        *,
        reason: str,
        safety_backup: bool,
        exact: bool,
        only_paths: set[str] | None = None,
        created: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        backup_id = _validate_relative_id(backup_id)
        backup_dir = self.backups_dir / backup_id
        ok, detail = self.verify_directory(backup_dir)
        if not ok:
            raise BackupError(f"Refusing to restore corrupt backup {backup_id}: {detail}")
        manifest = read_json(backup_dir / MANIFEST_NAME)
        files = manifest.get("files", [])
        lock = FileLock(self.backups_dir.parent / "restore.lock", blocking=True, timeout=15.0)
        with lock:
            safety_manifest = None
            if safety_backup:
                safety_manifest = self.create(f"Before restore: {reason}", stored=True)
            restored: list[str] = []
            removed: list[str] = []
            try:
                for record in files:
                    rel = _validate_relative(str(record["path"]))
                    if exact and only_paths is not None and rel not in only_paths:
                        continue
                    target = self.codex_home / rel
                    # Never follow symlinks out of Codex home.
                    if target.is_symlink():
                        raise BackupError(f"Refusing to restore through symlink: {rel}")
                    stored = backup_dir / "files" / rel
                    if record.get("existed"):
                        data = stored.read_bytes()
                        if sha256_bytes(data) != record.get("sha256"):
                            raise BackupError(f"Checksum changed during restore: {rel}")
                        target.parent.mkdir(parents=True, exist_ok=True)
                        atomic_write_bytes(target, data, mode=0o600)
                        if sha256_file(target) != record.get("sha256"):
                            raise BackupError(f"Restored file failed verification: {rel}")
                        restored.append(rel)
                    elif exact and target.is_file() and _safe_to_remove_created(target, rel):
                        target.unlink()
                        fsync_dir(target.parent)
                        removed.append(rel)
                if exact and created:
                    # Files created by the failed transaction were absent from
                    # the pre-write backup manifest; remove only those whose
                    # content still matches what the transaction wrote.
                    for rel, expected_sha in created.items():
                        rel = _validate_relative(rel)
                        if only_paths is not None and rel not in only_paths:
                            continue
                        if rel in restored or rel in removed:
                            continue
                        target = self.codex_home / rel
                        if target.is_symlink():
                            raise BackupError(f"Refusing to remove through symlink: {rel}")
                        if not target.is_file():
                            continue
                        if not _safe_to_remove_created(target, rel):
                            raise BackupError(f"Refusing to remove unmanaged created file: {rel}")
                        actual = sha256_bytes(target.read_bytes())
                        if expected_sha and actual != expected_sha:
                            raise BackupError(f"Created file was modified after transaction: {rel}")
                        target.unlink()
                        fsync_dir(target.parent)
                        removed.append(rel)
                info = {
                    "backup_id": backup_id,
                    "restored_at": now_iso(),
                    "restored_files": restored,
                    "removed_files": removed,
                    "reason": reason,
                    "safety_backup_id": safety_manifest["id"] if safety_manifest else None,
                }
                self.db.update_backup_status(backup_id, "verified")
                self.db.add_event(
                    "warning" if safety_backup else "info",
                    "backup",
                    "Backup restored" if safety_backup else "Transaction rolled back from backup",
                    f"{len(restored)} files restored from {backup_id} · {reason}",
                    info,
                )
                return info
            except BaseException as exc:
                if safety_manifest is not None:
                    self.db.add_event(
                        "error",
                        "backup",
                        "Restore failed",
                        f"{type(exc).__name__} · safety backup {safety_manifest['id']} retained",
                        {"backup_id": backup_id},
                    )
                raise

    def prune(self, *, retention_count: int = 50, retention_days: int = 90) -> list[str]:
        """Delete old verified backup directories beyond retention limits."""
        removed: list[str] = []
        if not self.backups_dir.is_dir():
            return removed
        entries: list[tuple[str, Path]] = []
        for entry in sorted(self.backups_dir.iterdir()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            if entry.name.startswith("cm-"):
                entries.append((entry.name, entry))
        entries.sort(reverse=True)
        from datetime import datetime, timedelta, timezone

        cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, retention_days))
        keep_safety = 10  # never prune the newest safety backups aggressively
        for index, (name, directory) in enumerate(entries):
            manifest = read_json(directory / MANIFEST_NAME, default={}) or {}
            created = parse_iso(manifest.get("created_at"))
            too_many = index >= max(1, retention_count)
            too_old = created is not None and created < cutoff and index >= min(keep_safety, len(entries) - 1)
            if not (too_many or too_old):
                continue
            with contextlib.suppress(OSError):
                shutil.rmtree(directory)
                removed.append(name)
                self.db.add_event(
                    "info",
                    "backup",
                    "Old backup pruned",
                    f"Removed {name} (retention {retention_count} backups / {retention_days} days)",
                )
        # Remove stale DB rows whose directories no longer exist.
        for row in self.db.list_backups(limit=1000):
            if not Path(row["manifest_path"]).is_file():
                self.db.update_backup_status(row["id"], "missing")
        return removed


def _validate_relative_id(backup_id: str) -> str:
    if not backup_id or "/" in backup_id or "\\" in backup_id or backup_id in (".", "..") or backup_id.startswith("."):
        raise BackupError(f"Invalid backup id: {backup_id!r}")
    return backup_id


def _safe_to_remove_created(target: Path, rel: str) -> bool:
    """Only remove files in the managed agent namespace created by a failed apply."""
    return rel.startswith("agents/") and target.is_file()
