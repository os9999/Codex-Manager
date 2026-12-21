"""Transactional, validated file updates with verified backup and rollback.

A transaction is the only path by which Codex Manager modifies user files:

1. validate the complete proposed file set (TOML parse + semantic checks),
2. create a verified backup,
3. write every file atomically (temp file + fsync + rename),
4. re-parse and optionally run a live validation callback,
5. on any failure, restore only the paths touched by the transaction.

Diff text persisted to SQLite is redacted so configuration values that happen to
contain credentials never reach logs or history.
"""

from __future__ import annotations

import difflib
import hashlib
import os
import tomllib
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from .backup import BackupError, BackupManager
from .db import Database
from .redaction import redact_text, safe_error
from .util import FileLock, atomic_write_text, fsync_dir, now_iso


class TransactionError(Exception):
    pass


class TransactionConflict(TransactionError):
    pass


_PROFILE_FILE = __import__("re").compile(r"^[A-Za-z0-9_-]{1,64}\.config\.toml$")
_AGENT_FILE = __import__("re").compile(r"^[A-Za-z0-9_-]{1,64}\.toml$")


def validate_managed_relative(path: str) -> str:
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts or not pure.parts:
        raise TransactionError(f"Unsafe path: {path!r}")
    text = pure.as_posix()
    if text in ("config.toml", "AGENTS.md"):
        return text
    if len(pure.parts) == 1 and _PROFILE_FILE.match(pure.parts[0]):
        return text
    if len(pure.parts) == 2 and pure.parts[0] == "agents" and _AGENT_FILE.match(pure.parts[1]):
        return text
    raise TransactionError(f"Path is not a managed Codex file: {path!r}")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _validate_proposed(rel: str, text: str) -> None:
    if not isinstance(text, str):
        raise TransactionError(f"Proposed content for {rel} is not text")
    if "\x00" in text:
        raise TransactionError(f"Proposed content for {rel} contains NUL bytes")
    if rel.endswith(".toml"):
        try:
            parsed = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise TransactionError(f"Proposed {rel} is not valid TOML: {exc}") from exc
        if not isinstance(parsed, dict):
            raise TransactionError(f"Proposed {rel} is not a TOML table")
        if rel == "config.toml":
            # The base configuration should remain a table with optional string
            # model fields; avoid writing obviously broken semantic types.
            for key in ("model", "model_reasoning_effort", "model_verbosity", "service_tier"):
                value = parsed.get(key)
                if value is not None and not isinstance(value, str):
                    raise TransactionError(f"config.toml field {key} must be a string")


def _diff(rel: str, before: str, after: str) -> str:
    if before == after:
        return ""
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=f"a/{rel}",
        tofile=f"b/{rel}",
        n=3,
    )
    return "".join(lines)


class TransactionManager:
    def __init__(self, db: Database, codex_home: Path, backups: BackupManager):
        self.db = db
        self.codex_home = Path(codex_home)
        self.backups = backups

    def _lock(self) -> FileLock:
        return FileLock(self.backups.backups_dir.parent / "transactions.lock", blocking=True, timeout=20.0)

    def apply(
        self,
        plan: dict[str, dict[str, Any] | str],
        *,
        reason: str,
        mode: str,
        validate_callback: Callable[[dict[str, str]], None] | None = None,
        actor: str = "system",
        allow_apply: bool = True,
    ) -> dict[str, Any]:
        if not allow_apply:
            raise TransactionError("Applying changes is disabled in the current mode")
        if not plan:
            raise TransactionError("Empty change plan")
        with self._lock():
            return self._apply_locked(plan, reason=reason, mode=mode, validate_callback=validate_callback, actor=actor)

    def _normalize_plan(self, plan: dict[str, dict[str, Any] | str]) -> dict[str, dict[str, Any]]:
        normalized: dict[str, dict[str, Any]] = {}
        for raw_rel, raw_spec in plan.items():
            rel = validate_managed_relative(raw_rel)
            if isinstance(raw_spec, str):
                spec: dict[str, Any] = {"proposed": raw_spec}
            elif isinstance(raw_spec, dict):
                spec = dict(raw_spec)
            else:
                raise TransactionError(f"Invalid plan entry for {rel}")
            if "proposed" not in spec:
                raise TransactionError(f"Plan entry for {rel} is missing proposed content")
            path = self.codex_home / rel
            if path.is_symlink():
                raise TransactionError(f"Refusing to write through symlink: {rel}")
            exists = path.is_file()
            if rel == "AGENTS.md" and not exists:
                raise TransactionError("AGENTS.md does not exist")
            original = path.read_text(encoding="utf-8") if exists else ""
            original_sha = _sha(original) if exists else None
            expected = spec.get("base_sha256")
            if expected is not None and expected != original_sha:
                raise TransactionConflict(f"{rel} changed on disk since it was read; refresh and retry")
            proposed = spec["proposed"]
            if not isinstance(proposed, str):
                raise TransactionError(f"Proposed content for {rel} must be text")
            if exists and proposed == original:
                continue
            if not exists and rel == "config.toml":
                raise TransactionError("config.toml is missing; refusing to create a new base configuration")
            _validate_proposed(rel, proposed)
            normalized[rel] = {
                "exists": exists,
                "original": original,
                "original_sha256": original_sha,
                "proposed": proposed,
                "proposed_sha256": _sha(proposed),
                "created": not exists,
            }
        if not normalized:
            raise TransactionError("Plan contains no effective changes")
        return normalized

    def _apply_locked(
        self,
        plan: dict[str, dict[str, Any] | str],
        *,
        reason: str,
        mode: str,
        validate_callback: Callable[[dict[str, str]], None] | None,
        actor: str,
    ) -> dict[str, Any]:
        normalized = self._normalize_plan(plan)
        proposed_map = {rel: spec["proposed"] for rel, spec in normalized.items()}
        if validate_callback is not None:
            try:
                validate_callback(proposed_map)
            except Exception as exc:
                raise TransactionError(f"Plan validation failed: {safe_error(exc)}") from exc

        tx_id = f"tx-{now_iso().replace('-', '').replace(':', '').replace('T', '-').replace('Z', '')}-{uuid.uuid4().hex[:8]}"
        created_at = now_iso()
        diff_parts = [
            _diff(rel, spec["original"], spec["proposed"]) for rel, spec in sorted(normalized.items())
        ]
        diff_text = redact_text("".join(diff_parts))
        tx: dict[str, Any] = {
            "id": tx_id,
            "created_at": created_at,
            "status": "preparing",
            "reason": reason,
            "mode": mode,
            "plan": {
                "files": [
                    {
                        "path": rel,
                        "created": spec["created"],
                        "original_sha256": spec["original_sha256"],
                        "proposed_sha256": spec["proposed_sha256"],
                    }
                    for rel, spec in normalized.items()
                ]
            },
            "diff_text": diff_text,
            "current_hashes": {rel: spec["original_sha256"] for rel, spec in normalized.items()},
            "proposed_hashes": {rel: spec["proposed_sha256"] for rel, spec in normalized.items()},
            "validation": {"pre_write": "passed"},
        }
        self.db.add_transaction(tx)

        try:
            manifest = self.backups.create(
                f"Before transaction: {reason}",
                transaction_id=tx_id,
            )
        except Exception as exc:
            error = safe_error(exc)
            self.db.update_transaction(
                tx_id,
                status="failed",
                error=f"Backup failed: {error}",
                completed_at=now_iso(),
            )
            self.db.add_event("error", "transaction", "Transaction aborted: backup failed", error[:500], {"transaction_id": tx_id}, actor=actor)
            raise TransactionError(f"Backup failed; no files were modified: {error}") from exc

        self.db.update_transaction(tx_id, backup_id=manifest["id"], status="applying")
        written: list[str] = []
        try:
            for rel in sorted(normalized):
                spec = normalized[rel]
                target = self.codex_home / rel
                atomic_write_text(target, spec["proposed"], mode=0o600)
                written.append(rel)
                actual = target.read_text(encoding="utf-8")
                if _sha(actual) != spec["proposed_sha256"]:
                    raise TransactionError(f"Post-write checksum mismatch for {rel}")
            # On-disk validation after all files are in place.
            for rel in sorted(normalized):
                target = self.codex_home / rel
                if rel.endswith(".toml"):
                    try:
                        parsed = tomllib.loads(target.read_text(encoding="utf-8"))
                    except tomllib.TOMLDecodeError as exc:
                        raise TransactionError(f"Post-write TOML validation failed for {rel}: {exc}") from exc
                    if not isinstance(parsed, dict):
                        raise TransactionError(f"Post-write validation failed for {rel}")
            if validate_callback is not None:
                try:
                    validate_callback(proposed_map)
                except Exception as exc:
                    raise TransactionError(f"Post-write validation failed: {safe_error(exc)}") from exc
        except BaseException as exc:
            error_text = safe_error(exc)
            rollback_error = self._rollback_backup(manifest["id"], normalized)
            if rollback_error:
                self.db.update_transaction(
                    tx_id,
                    status="rollback_failed",
                    error=f"{error_text}; rollback error: {rollback_error}",
                    completed_at=now_iso(),
                    validation={"pre_write": "passed", "post_write": "failed", "rollback": "failed"},
                )
                self.db.add_event(
                    "critical",
                    "transaction",
                    "Rollback FAILED — manual recovery required",
                    f"{error_text} / {rollback_error}",
                    {"transaction_id": tx_id, "backup_id": manifest["id"]},
                    actor=actor,
                )
                raise TransactionError(
                    f"Transaction failed and automatic rollback failed. Restore backup {manifest['id']} manually. {error_text}"
                ) from exc
            self.db.update_transaction(
                tx_id,
                status="rolled_back",
                error=error_text,
                completed_at=now_iso(),
                rolled_back_at=now_iso(),
                validation={"pre_write": "passed", "post_write": "failed", "rollback": "succeeded"},
            )
            self.db.add_event(
                "warning",
                "transaction",
                "Transaction failed and was rolled back",
                f"{error_text} · backup {manifest['id']} verified",
                {"transaction_id": tx_id, "backup_id": manifest["id"], "files": sorted(normalized)},
                actor=actor,
            )
            if isinstance(exc, (TransactionError, TransactionConflict)):
                raise
            raise TransactionError(f"Transaction failed and was rolled back: {error_text}") from exc

        completed_at = now_iso()
        self.db.update_transaction(
            tx_id,
            status="applied",
            completed_at=completed_at,
            validation={"pre_write": "passed", "post_write": "passed"},
        )
        self.db.add_event(
            "info",
            "transaction",
            "Configuration updated transactionally",
            f"{len(normalized)} file(s) changed · {reason}",
            {
                "transaction_id": tx_id,
                "backup_id": manifest["id"],
                "files": sorted(normalized),
                "mode": mode,
            },
            actor=actor,
        )
        return self.db.get_transaction(tx_id) or {}

    def _rollback_backup(self, backup_id: str, normalized: dict[str, dict[str, Any]]) -> str | None:
        try:
            self.backups.restore_for_rollback(
                backup_id,
                reason="Automatic rollback of failed transaction",
                paths=list(normalized),
                created={
                    rel: spec["proposed_sha256"]
                    for rel, spec in normalized.items()
                    if spec.get("created")
                },
            )
            return None
        except Exception as exc:
            return safe_error(exc)

    def rollback(self, tx_id: str, *, actor: str = "user") -> dict[str, Any]:
        with self._lock():
            tx = self.db.get_transaction(tx_id)
            if tx is None:
                raise TransactionError(f"Unknown transaction: {tx_id}")
            if tx["status"] == "rolled_back":
                return tx
            if tx["status"] != "applied":
                raise TransactionError(
                    f"Only applied transactions can be rolled back (status is {tx['status']}; automatic rollback handles failed ones)"
                )
            backup_id = tx.get("backup_id")
            if not backup_id:
                raise TransactionError("Transaction has no backup reference")
            files = [f["path"] for f in tx["plan"].get("files", [])]
            if not files:
                raise TransactionError("Transaction plan has no files")
            # Concurrency guard: refuse to overwrite newer manual edits.
            for entry in tx["plan"]["files"]:
                target = self.codex_home / entry["path"]
                if target.is_symlink():
                    raise TransactionError(f"Refusing to roll back through symlink: {entry['path']}")
                if entry.get("created"):
                    if target.is_file() and _sha(target.read_text(encoding="utf-8")) != entry["proposed_sha256"]:
                        raise TransactionError(
                            f"{entry['path']} was modified after the transaction; refusing automatic rollback"
                        )
                else:
                    if not target.is_file() or _sha(target.read_text(encoding="utf-8")) != entry["proposed_sha256"]:
                        raise TransactionError(
                            f"{entry['path']} has changed since the transaction; refusing automatic rollback"
                        )
            created_refs = {
                entry["path"]: entry["proposed_sha256"]
                for entry in tx["plan"]["files"]
                if entry.get("created")
            }
            try:
                info = self.backups.restore_for_rollback(
                    backup_id,
                    reason=f"Manual rollback of {tx_id}",
                    paths=files,
                    created=created_refs,
                )
            except BackupError as exc:
                raise TransactionError(str(exc)) from exc
            now = now_iso()
            self.db.update_transaction(
                tx_id,
                status="rolled_back",
                rolled_back_at=now,
                completed_at=tx.get("completed_at") or now,
                validation={**(tx.get("validation") or {}), "manual_rollback": "succeeded"},
            )
            self.db.add_event(
                "warning",
                "transaction",
                "Transaction rolled back",
                f"Restored {len(info.get('restored_files', []))} file(s), removed {len(info.get('removed_files', []))} created file(s) · {tx['reason']}",
                {"transaction_id": tx_id, "backup_id": backup_id, "files": files},
                actor=actor,
            )
            return self.db.get_transaction(tx_id) or {}

    def verify_transaction(self, tx_id: str) -> tuple[bool, str]:
        tx = self.db.get_transaction(tx_id)
        if tx is None:
            return False, "transaction not found"
        if tx["status"] != "applied":
            return False, f"transaction status is {tx['status']}"
        for entry in tx["plan"].get("files", []):
            target = self.codex_home / entry["path"]
            if not target.is_file():
                return False, f"missing file {entry['path']}"
            if _sha(target.read_text(encoding="utf-8")) != entry["proposed_sha256"]:
                return False, f"file differs from applied transaction: {entry['path']}"
        return True, "ok"
