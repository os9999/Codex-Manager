"""Maintenance engine orchestration.

One ``check_now`` pass acquires native metadata (no inference), evaluates the
configuration against policy, stores evidence/history and — only in Automatic
Maintenance or Adaptive Optimization — applies validated, low-risk updates
through the transactional file writer.
"""

from __future__ import annotations

import contextlib
import time
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .backup import BackupManager
from .catalog import CatalogService, CatalogSnapshot, snapshot_from_row
from .codex_env import CodexInstallation, discover_installation
from .config_state import ConfigState, compute_config_changes, load_config_state
from .db import Database
from .paths import AppPaths
from .policy import (
    PolicyError,
    StaleRecommendation,
    auto_eligible,
    build_plan,
    evaluate,
    manual_eligible,
    sync_recommendations,
    validate_proposed_config,
)
from .protocol import AppServerClient, AppServerError
from .redaction import redact_obj, safe_error
from .settings import AppSettings, SettingsStore
from .transactions import TransactionError, TransactionManager
from .usage import UsageSnapshot, collect_usage, derive_usage_metrics, record_usage_snapshot, sanitize_account
from .util import CodexManagerError, FileLock, LockBusy, epoch_to_iso, now_iso, now_utc, parse_iso, read_json, sha256_text, atomic_write_json


class EngineError(CodexManagerError):
    pass


class EngineBusy(EngineError):
    pass


def sanitize_mcp_status(raw: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Reduce mcpServerStatus/list to names/status/tool counts only.

    Tool schemas and descriptions are not persisted or exported.
    """
    if not isinstance(raw, dict):
        return []
    servers: list[dict[str, Any]] = []
    for item in raw.get("data") or []:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name:
            continue
        tools = item.get("tools")
        servers.append(
            {
                "name": name,
                "environment": item.get("environmentId") if isinstance(item.get("environmentId"), str) else "local",
                "runtime_status": item.get("runtimeStatus") if isinstance(item.get("runtimeStatus"), str) else None,
                "auth_status": item.get("authStatus") if isinstance(item.get("authStatus"), str) else None,
                "tool_count": len(tools) if isinstance(tools, dict) else 0,
            }
        )
    servers.sort(key=lambda s: s["name"])
    return servers


def summarize_requirements(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"available": False}
    req = raw.get("requirements")
    return {
        "available": True,
        "supports_independent_speed_modes": raw.get("supportsIndependentSpeedModes") is True,
        "requirements_present": bool(req),
        # Managed requirements may contain policy text; we only report presence.
    }


class CodexManagerEngine:
    def __init__(
        self,
        paths: AppPaths | None = None,
        *,
        codex_home: Path | None = None,
        db: Database | None = None,
        client_factory: Callable[..., AppServerClient] = AppServerClient,
        discovery: Callable[..., CodexInstallation | None] = discover_installation,
    ):
        self.paths = paths or AppPaths.from_env(codex_home=codex_home)
        self.paths.ensure()
        self.codex_home = self.paths.codex_home
        self.db = db or Database(self.paths.db_path)
        self.db.initialize()
        self.settings_store = SettingsStore(self.db)
        self.backups = BackupManager(self.db, self.codex_home, self.paths.backups_dir)
        self.transactions = TransactionManager(self.db, self.codex_home, self.backups)
        self.catalog_service = CatalogService(self.db, self.codex_home)
        self.client_factory = client_factory
        self.discovery = discovery

    # -- settings ---------------------------------------------------------
    def settings(self) -> AppSettings:
        return self.settings_store.load()

    def update_settings(self, changes: dict[str, Any], *, actor: str = "user") -> AppSettings:
        before = self.settings()
        after = self.settings_store.update(changes)
        changed = {
            k: {"before": getattr(before, k), "after": getattr(after, k)}
            for k in before.to_dict()
            if getattr(before, k) != getattr(after, k) and k not in ("role_map",)
        }
        if before.mode != after.mode:
            self.db.add_event(
                "warning" if after.mode != "monitor_only" else "info",
                "settings",
                "Maintenance mode changed",
                f"{before.mode} → {after.mode}",
                {"before": before.mode, "after": after.mode},
                actor=actor,
            )
            if after.mode != "monitor_only":
                self.db.add_event(
                    "info",
                    "settings",
                    "Mode behavior acknowledged",
                    "Automatic modes apply only validated compatibility changes; inference remains disabled unless explicitly authorized for benchmarking.",
                    actor=actor,
                )
        elif changed:
            self.db.add_event(
                "info",
                "settings",
                "Settings updated",
                ", ".join(sorted(changed)),
                changed,
                actor=actor,
            )
        return after

    def installation(self, settings: AppSettings | None = None) -> CodexInstallation | None:
        settings = settings or self.settings()
        try:
            return self.discovery(settings.codex_bin_override, codex_home=self.codex_home)
        except Exception:
            return None

    # -- state helpers ----------------------------------------------------
    def load_state(self) -> ConfigState:
        return load_config_state(self.codex_home)

    def latest_catalog(self) -> CatalogSnapshot | None:
        snap = self.catalog_service.latest_snapshot()
        if snap is None:
            return None
        # Recompute freshness against the current wall clock for display/auto
        # gating; the stored flag reflects the acquisition time.
        age = parse_iso(snap.checked_at)
        fresh = False
        if snap.checked_at:
            fresh = age is not None and (now_utc() - age).total_seconds() <= max(60, self.settings().catalog_freshness_minutes * 60)
        if snap.source == "app-server" and snap.authoritative:
            snap.fresh = fresh
        else:
            snap.fresh = bool(snap.fresh and fresh)
        return snap

    def current_benchmark_summary(self) -> list[dict[str, Any]]:
        return self.db.benchmark_summary()

    def refresh_recommendations(self, state: ConfigState | None = None, catalog: CatalogSnapshot | None = None) -> list[dict[str, Any]]:
        settings = self.settings()
        state = state or self.load_state()
        catalog = catalog if catalog is not None else self.latest_catalog()
        recs = evaluate(state, catalog, settings, self.current_benchmark_summary())
        # Defensive redaction: evidence/reason never contain PII, but apply at boundary.
        sync_recommendations(self.db, recs)
        return recs

    # -- metadata pass ----------------------------------------------------
    def _collect_metadata(
        self,
        installation: CodexInstallation | None,
        settings: AppSettings,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "client_started": False,
            "catalog": None,
            "catalog_recorded": None,
            "usage": None,
            "mcp": None,
            "requirements": None,
            "account": None,
            "errors": [],
        }
        if installation is None:
            result["errors"].append("Codex executable not found")
            return result
        client: AppServerClient | None = None
        try:
            client = self.client_factory(installation.path, self.codex_home, timeout=25.0, initialize_timeout=20.0)
            client.start()
            result["client_started"] = True
            # Model catalog (pagination, complete-only authoritative policy).
            snapshot = self.catalog_service.acquire_live(client)
            result["catalog"] = snapshot
            if snapshot.complete and snapshot.models:
                result["catalog_recorded"] = self.catalog_service.record(snapshot)
            else:
                if snapshot.error:
                    result["errors"].append(f"catalog: {snapshot.error}")
                result["catalog_recorded"] = self.catalog_service.record(snapshot)
            # Usage / rate limits.
            usage_snapshot = collect_usage(client)
            result["usage"] = usage_snapshot
            record_usage_snapshot(self.db, usage_snapshot)
            result["account"] = usage_snapshot.account
            if usage_snapshot.rate_error or usage_snapshot.usage_error:
                result["errors"].append(
                    "usage: " + "; ".join(e for e in (usage_snapshot.rate_error, usage_snapshot.usage_error) if e)
                )
            # Optional MCP status; failures are isolated.
            try:
                result["mcp"] = sanitize_mcp_status(client.read_mcp_status())
            except AppServerError as exc:
                result["errors"].append(f"mcp: {safe_error(exc)}")
            # Optional requirements.
            try:
                result["requirements"] = summarize_requirements(client.read_requirements())
            except AppServerError as exc:
                result["errors"].append(f"requirements: {safe_error(exc)}")
        except AppServerError as exc:
            result["errors"].append(safe_error(exc))
        except Exception as exc:
            result["errors"].append(safe_error(exc))
        finally:
            if client is not None:
                with contextlib.suppress(Exception):
                    client.close()
        return result

    def _fallback_catalog(self, metadata: dict[str, Any]) -> CatalogSnapshot:
        snapshot: CatalogSnapshot | None = metadata.get("catalog")
        if snapshot is not None and snapshot.complete and snapshot.models:
            return snapshot
        error = snapshot.error if snapshot is not None else "; ".join(metadata.get("errors") or [])
        error_kind = snapshot.error_kind if snapshot is not None else "unavailable"
        fallback = self.catalog_service.fallback(error=error or "Live metadata unavailable", error_kind=error_kind)
        recorded = self.catalog_service.record(fallback)
        metadata["catalog_recorded"] = recorded
        return recorded

    # -- recommendations / apply -----------------------------------------
    def _apply_selected(
        self,
        recs: list[dict[str, Any]],
        *,
        reason: str,
        actor: str,
    ) -> dict[str, Any] | None:
        if not recs:
            return None
        state = self.load_state()
        catalog = self.latest_catalog()
        plan = build_plan(state, recs)

        def validator(proposed_map: dict[str, str]) -> None:
            validate_proposed_config(proposed_map, state, catalog)

        # Backup and plan are fully created by TransactionManager; a monitor-only
        # guard is repeated here as a last line of defence.
        settings = self.settings()
        if settings.mode == "monitor_only":
            raise PolicyError("Monitor Only never modifies configuration.")
        tx = self.transactions.apply(
            plan,
            reason=reason,
            mode=settings.mode,
            validate_callback=validator,
            actor=actor,
        )
        for rec in recs:
            self.db.update_recommendation_status(int(rec["id"]), "applied", transaction_id=tx["id"])
        after_state = self.load_state()
        self.refresh_recommendations(after_state, catalog)
        return tx

    def apply_recommendations(self, rec_ids: list[int], *, actor: str = "user") -> dict[str, Any]:
        settings = self.settings()
        recs: list[dict[str, Any]] = []
        for rec_id in rec_ids:
            rec = self.db.get_recommendation(int(rec_id))
            if rec is None:
                raise EngineError(f"Recommendation #{rec_id} not found.")
            allowed, why = manual_eligible(rec, settings)
            if not allowed:
                raise EngineError(why)
            recs.append(rec)
        if not recs:
            raise EngineError("Select at least one pending recommendation.")
        try:
            tx = self._apply_selected(recs, reason="Apply selected recommendations: " + ", ".join(sorted({r["kind"] for r in recs})), actor=actor)
        except (PolicyError, StaleRecommendation, TransactionError) as exc:
            self.db.add_event("error", "recommendation", "Recommendations could not be applied", safe_error(exc), {"recommendation_ids": rec_ids}, actor=actor)
            if isinstance(exc, StaleRecommendation):
                self.refresh_recommendations()
            raise EngineError(safe_error(exc)) from exc
        assert tx is not None
        return tx

    def update_target(
        self,
        target_id: str,
        *,
        model: str,
        reasoning_effort: str,
        verbosity: str | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        """Explicit user edit of a managed target (disabled in Monitor Only)."""
        from .policy import _supported_levels, VALID_VERBOSITY, display_target
        from .toml_edit import TomlEdit, apply_toml_edits

        settings = self.settings()
        if settings.mode == "monitor_only":
            raise EngineError("Monitor Only never modifies configuration. Switch to Automatic Maintenance or Adaptive Optimization first.")
        state = self.load_state()
        target = state.targets.get(target_id)
        if target is None:
            raise EngineError("Configuration target not found.")
        file_state = state.files.get(target.relative_path)
        if file_state is None or not file_state.exists or not file_state.parse_ok:
            raise EngineError(f"{target.relative_path} is not a valid editable TOML file.")
        catalog = self.latest_catalog()
        if catalog is None or not catalog.complete or not catalog.models:
            raise EngineError("A complete model catalog is required before editing model assignments. Run Check Now.")
        meta = catalog.by_id.get(model)
        if meta is None:
            raise EngineError(f"Model {model!r} is not in the current catalog.")
        levels = _supported_levels(meta)
        if levels and reasoning_effort not in levels:
            raise EngineError(f"{model} does not support reasoning effort {reasoning_effort!r}.")
        if verbosity is not None and verbosity not in VALID_VERBOSITY:
            raise EngineError("Verbosity must be low, medium or high.")
        edits: list[TomlEdit] = []
        if model != target.model:
            edits.append(TomlEdit(target.model_path, model))
        if reasoning_effort != target.reasoning_effort:
            edits.append(TomlEdit(target.effort_path, reasoning_effort))
        if verbosity is not None and target.verbosity_path is not None and verbosity != target.verbosity:
            edits.append(TomlEdit(target.verbosity_path, verbosity))
        if not edits:
            raise EngineError("No changes to save.")
        try:
            proposed = apply_toml_edits(file_state.text, edits)
        except Exception as exc:
            raise EngineError(safe_error(exc)) from exc
        plan = {target.relative_path: {"proposed": proposed, "base_sha256": file_state.sha256}}

        def validator(proposed_map: dict[str, str]) -> None:
            validate_proposed_config(proposed_map, state, catalog)

        try:
            tx = self.transactions.apply(
                plan,
                reason=f"Manual edit: {display_target(target)} → {model} @ {reasoning_effort}",
                mode=settings.mode,
                validate_callback=validator,
                actor=actor,
            )
        except TransactionError as exc:
            self.db.add_event("error", "transaction", "Manual edit failed", safe_error(exc), {"target": target_id}, actor=actor)
            raise EngineError(safe_error(exc)) from exc
        self.refresh_recommendations()
        return tx

    def rollback_transaction(self, tx_id: str, *, actor: str = "user") -> dict[str, Any]:
        try:
            tx = self.transactions.rollback(tx_id, actor=actor)
        except TransactionError as exc:
            self.db.add_event("error", "transaction", "Rollback refused", safe_error(exc), {"transaction_id": tx_id}, actor=actor)
            raise EngineError(str(exc)) from exc
        self.refresh_recommendations()
        return tx

    def restore_backup(self, backup_id: str, *, actor: str = "user") -> dict[str, Any]:
        try:
            info = self.backups.restore(backup_id, reason=f"Manual restore requested by {actor}")
        except Exception as exc:
            self.db.add_event("error", "backup", "Restore failed", safe_error(exc), {"backup_id": backup_id}, actor=actor)
            raise EngineError(safe_error(exc)) from exc
        self.refresh_recommendations()
        return info

    # -- main pass --------------------------------------------------------
    def check_now(self, *, trigger: str = "manual", actor: str | None = None) -> dict[str, Any]:
        started = time.monotonic()
        actor = actor or ("service" if trigger == "timer" else "user")
        settings = self.settings()
        self.catalog_service.freshness_minutes = settings.catalog_freshness_minutes
        try:
            lock = FileLock(self.paths.lock_path, blocking=False)
            lock.acquire()
        except LockBusy as exc:
            raise EngineBusy("Another Codex Manager check is already running.") from exc
        run_id = self.db.add_service_run(now_iso(), settings.mode, trigger)
        summary: dict[str, Any] = {
            "status": "error",
            "checked_at": now_iso(),
            "trigger": trigger,
            "mode": settings.mode,
            "app_version": __version__,
        }
        try:
            state_before = self.load_state()
            installation = self.installation(settings)
            summary["installation"] = installation.to_dict() if installation else None
            metadata = self._collect_metadata(installation, settings)
            summary["client_started"] = bool(metadata["client_started"])
            summary["errors"] = list(metadata["errors"])

            catalog: CatalogSnapshot | None = None
            queried = metadata.get("catalog")
            if queried is not None and queried.complete and queried.models:
                catalog = queried
            else:
                catalog = self._fallback_catalog(metadata)
            if catalog is not None:
                summary["catalog"] = {
                    "checked_at": catalog.checked_at,
                    "source": catalog.source,
                    "complete": catalog.complete,
                    "authoritative": catalog.authoritative,
                    "fresh": catalog.fresh,
                    "count": catalog.count,
                    "error": catalog.error,
                    "changes": catalog.changes,
                    "note": catalog.note,
                }
            usage_snapshot: UsageSnapshot | None = metadata.get("usage")
            if usage_snapshot is not None:
                summary["usage"] = {
                    "ok": usage_snapshot.ok,
                    "source": usage_snapshot.source,
                    "ordinary_usage_allowed": usage_snapshot.ordinary_usage_allowed,
                    "metrics": derive_usage_metrics(usage_snapshot.usage),
                    "rate_error": usage_snapshot.rate_error,
                    "usage_error": usage_snapshot.usage_error,
                    "error_kind": usage_snapshot.error_kind,
                }
            if metadata.get("mcp") is not None:
                self.db.set_meta("mcp_status", {"checked_at": now_iso(), "servers": metadata["mcp"]})
            if metadata.get("requirements") is not None:
                self.db.set_meta("requirements_status", metadata["requirements"])
            if metadata.get("account") is not None:
                self.db.set_meta("account_metadata", metadata["account"])

            state_after = self.load_state()
            config_changes = compute_config_changes(state_before, state_after)
            summary["config_files"] = len(state_after.files)
            summary["config_targets"] = len(state_after.targets)
            summary["invalid_files"] = list(state_after.invalid_files)
            summary["config_changes"] = config_changes

            # Evaluate and record pending recommendations.
            pending_before = {
                r["fingerprint"] for r in self.db.list_recommendations(status="pending", limit=5000)
            }
            recs = self.refresh_recommendations(state_after, catalog)
            newly_ids: list[int] = []
            newly_fps: list[str] = []
            for rec in recs:
                if rec["fingerprint"] in pending_before:
                    continue
                stored = self.db.get_recommendation_by_fingerprint(rec["fingerprint"])
                if stored is not None and stored.get("status") == "pending":
                    newly_ids.append(int(stored["id"]))
                    newly_fps.append(rec["fingerprint"])
            summary["recommendations"] = {
                "active": len(recs),
                "auto_eligible": 0,
                "applied_transactions": [],
                "apply_errors": [],
                "newly_detected_ids": newly_ids,
                "newly_detected_fps": newly_fps,
            }

            # Automatic/adaptive apply gate: only complete, fresh, live
            # authoritative metadata can drive automatic configuration edits.
            catalog_ok_for_auto = bool(
                catalog is not None
                and catalog.complete
                and catalog.fresh
                and catalog.source == "app-server"
                and catalog.authoritative_now
            )
            if settings.mode != "monitor_only" and catalog_ok_for_auto:
                pending = self.db.list_recommendations(status="pending", limit=1000)
                eligible = [r for r in pending if auto_eligible(r, settings) and r.get("proposed")]
                summary["recommendations"]["auto_eligible"] = len(eligible)
                if eligible:
                    try:
                        tx = self._apply_selected(
                            eligible,
                            reason=("Adaptive optimization pass" if settings.mode == "adaptive_optimization" else "Automatic maintenance pass"),
                            actor=actor,
                        )
                        if tx is not None:
                            summary["recommendations"]["applied_transactions"].append(tx["id"])
                            summary["recommendations"]["active"] = len(self.db.list_recommendations(status="pending", limit=5000))
                    except (PolicyError, StaleRecommendation, TransactionError) as exc:
                        error_text = safe_error(exc)
                        summary["recommendations"]["apply_errors"].append(error_text)
                        summary["errors"].append(f"auto-apply: {error_text}")
                        self.db.add_event(
                            "error",
                            "transaction",
                            "Automatic update skipped or rolled back",
                            error_text,
                            {"mode": settings.mode},
                            actor=actor,
                        )
                        # Refresh so stale items are superseded/updated.
                        self.refresh_recommendations()
            elif settings.mode != "monitor_only" and not catalog_ok_for_auto:
                summary["errors"].append("automatic apply skipped: no complete fresh live authoritative catalog")
                self.db.add_event(
                    "warning",
                    "maintenance",
                    "Automatic apply skipped",
                    "A complete, fresh, live authoritative catalog is required; cached or failed metadata never triggers automatic changes.",
                    {"catalog_source": catalog.source if catalog else None, "catalog_fresh": bool(catalog.fresh) if catalog else False},
                    actor=actor,
                )

            # Optional retention pruning (never removes the backup created in
            # this pass; backups are pruned to configured limits).
            pruned: dict[str, Any] = {}
            if settings.auto_prune:
                removed_backups = self.backups.prune(
                    retention_count=settings.backup_retention_count,
                    retention_days=settings.backup_retention_days,
                )
                from datetime import timedelta

                now = now_utc()
                event_cutoff = (now - timedelta(days=settings.event_retention_days)).isoformat(timespec="seconds").replace("+00:00", "Z")
                usage_cutoff = (now - timedelta(days=settings.usage_retention_days)).isoformat(timespec="seconds").replace("+00:00", "Z")
                db_pruned = self.db.prune(event_cutoff=event_cutoff, usage_cutoff=usage_cutoff)
                pruned = {"backups_removed": len(removed_backups), "events_removed": db_pruned.get("events", 0), "usage_removed": db_pruned.get("usage_snapshots", 0)}
            summary["pruned"] = pruned

            had_errors = bool(summary["errors"]) or (catalog is not None and catalog.source != "app-server") or (usage_snapshot is not None and not usage_snapshot.ok)
            summary["status"] = "degraded" if had_errors else "ok"
            summary["duration_ms"] = int((time.monotonic() - started) * 1000)
            summary["finished_at"] = now_iso()

            self.db.finish_service_run(run_id, summary["status"], summary, "")
            self.db.set_meta("last_check", summary)
            self.db.set_meta("last_successful_metadata_at", now_iso())
            self.db.add_event(
                "info" if summary["status"] == "ok" else "warning",
                "check",
                "Check completed" if summary["status"] == "ok" else "Check completed with degraded metadata",
                f"catalog {catalog.count if catalog else 0} {catalog.source if catalog else 'unavailable'} · "
                f"{len(recs)} recommendations · {len(summary['recommendations']['applied_transactions'])} auto-applied · {summary['duration_ms']} ms",
                {"status": summary["status"], "trigger": trigger, "errors": summary["errors"]},
                actor=actor,
            )
            return summary
        except Exception as exc:
            error_text = safe_error(exc)
            summary["status"] = "error"
            summary["errors"] = list(summary.get("errors") or []) + [error_text]
            summary["duration_ms"] = int((time.monotonic() - started) * 1000)
            summary["finished_at"] = now_iso()
            self.db.finish_service_run(run_id, "error", summary, error_text)
            self.db.set_meta("last_check", summary)
            self.db.add_event("error", "check", "Check failed", error_text, {"trigger": trigger}, actor=actor)
            return summary
        finally:
            lock.release()

    # -- operational summary / export ------------------------------------
    def ensure_reference_backup(self) -> dict[str, Any] | None:
        """Create a first-run baseline backup once, without touching Codex config."""
        if self.db.get_meta("initial_backup_id"):
            return None
        if not self.codex_home.is_dir():
            return None
        try:
            manifest = self.backups.create("Initial baseline backup", stored=True)
        except Exception as exc:
            self.db.add_event("warning", "backup", "Initial baseline backup failed", safe_error(exc))
            return None
        self.db.set_meta("initial_backup_id", manifest["id"])
        return manifest

    def export_diagnostics(self, target: Path) -> Path:
        """Write a redacted diagnostic JSON bundle (no credentials, no PII)."""
        target = Path(target)
        state = self.load_state()
        catalog = self.latest_catalog()
        settings = self.settings()
        bundle = {
            "generated_at": now_iso(),
            "app_version": __version__,
            "schema_version": self.db.schema_version(),
            "integrity": dict(zip(("ok", "detail"), self.db.integrity_check())),
            "settings": redact_obj(settings.to_dict()),
            "installation": self.installation(settings).to_dict() if self.installation(settings) else None,
            "config": state.public(),
            "catalog": {
                "source": catalog.source if catalog else None,
                "checked_at": catalog.checked_at if catalog else None,
                "complete": catalog.complete if catalog else False,
                "authoritative": catalog.authoritative if catalog else False,
                "fresh": catalog.fresh if catalog else False,
                "models": redact_obj(catalog.models if catalog else []),
                "changes": redact_obj(catalog.changes if catalog else {}),
            },
            "usage": redact_obj(self.db.latest_successful_usage_snapshot()),
            "mcp_status": redact_obj(self.db.get_meta("mcp_status") or {}),
            "requirements": self.db.get_meta("requirements_status") or {},
            "account": redact_obj(self.db.get_meta("account_metadata") or {}),
            "recommendations": redact_obj(self.db.list_recommendations(limit=1000)),
            "transactions": redact_obj(self.db.list_transactions(limit=500)),
            "backups": redact_obj(self.db.list_backups(limit=500)),
            "events": redact_obj(self.db.list_events(limit=1000)),
            "recent_service_runs": redact_obj(self.db.query("SELECT * FROM service_runs ORDER BY id DESC LIMIT 20")),
        }
        atomic_write_json(target, bundle, mode=0o600)
        return target
