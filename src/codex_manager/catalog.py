"""Model catalog acquisition, normalization, freshness and change tracking.

Critical safety rule: a model is reported as *confirmed removed* only when a
complete, authoritative live ``model/list`` catalog no longer contains a model
that was present in the previous authoritative catalog.  Cached, empty,
incomplete or failed catalogs never trigger removal or replacement.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from .db import Database
from .protocol import AppServerClient, AppServerError, call_with_retries
from .util import age_seconds, now_iso, now_utc, parse_iso, read_json

CATALOG_SOURCE_LIVE = "app-server"
CATALOG_SOURCE_CACHE = "models_cache.json"
CATALOG_SOURCE_NONE = "unavailable"


@dataclass
class CatalogSnapshot:
    checked_at: str = field(default_factory=now_iso)
    source: str = CATALOG_SOURCE_NONE
    complete: bool = False
    authoritative: bool = False
    fresh: bool = False
    models: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    error_kind: str = ""
    cache_fetched_at: str | None = None
    changes: dict[str, Any] = field(default_factory=dict)
    run_id: int | None = None
    note: str = ""

    @property
    def count(self) -> int:
        return len(self.models)

    @property
    def by_id(self) -> dict[str, dict[str, Any]]:
        return {m["id"]: m for m in self.models}

    @property
    def authoritative_now(self) -> bool:
        return bool(self.authoritative and self.complete and self.source == CATALOG_SOURCE_LIVE)

    def to_run_dict(self) -> dict[str, Any]:
        return {
            "checked_at": self.checked_at,
            "source": self.source,
            "complete": bool(self.complete),
            "authoritative": bool(self.authoritative),
            "fresh": bool(self.fresh),
            "count": self.count,
            "error": self.error,
            "models": self.models,
            "changes": self.changes,
        }


def _as_str(value: Any, default: str = "") -> str:
    return value if isinstance(value, str) else default


def _normalize_efforts(item: dict[str, Any]) -> list[dict[str, str]]:
    raw = item.get("supportedReasoningEfforts")
    if not isinstance(raw, list):
        raw = item.get("supported_reasoning_efforts")  # already-normalized dicts
    if not isinstance(raw, list):
        raw = item.get("supported_reasoning_levels")
    if not isinstance(raw, list):
        raw = item.get("reasoning_levels")  # list of effort strings
    result: list[dict[str, str]] = []
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict):
                effort = entry.get("reasoningEffort") or entry.get("effort") or entry.get("reasoning_effort")
                if isinstance(effort, str) and effort and all(e["reasoning_effort"] != effort for e in result):
                    result.append(
                        {
                            "reasoning_effort": effort,
                            "description": _as_str(entry.get("description")),
                        }
                    )
            elif isinstance(entry, str) and entry and all(e["reasoning_effort"] != entry for e in result):
                result.append({"reasoning_effort": entry, "description": ""})
    return result


def _normalize_upgrade(item: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
    raw_upgrade = item.get("upgrade")
    raw_info = item.get("upgradeInfo") or item.get("upgrade_info")
    model: str | None = None
    info: dict[str, Any] | None = None
    if isinstance(raw_upgrade, str) and raw_upgrade:
        model = raw_upgrade
    elif isinstance(raw_upgrade, dict):
        if isinstance(raw_upgrade.get("model"), str) and raw_upgrade["model"]:
            model = raw_upgrade["model"]
        info = {
            "model": model or "",
            "migration_markdown": raw_upgrade.get("migration_markdown"),
            "retirement_at": raw_upgrade.get("retirement_at"),
            "upgrade_copy": raw_upgrade.get("upgrade_copy"),
            "model_link": raw_upgrade.get("model_link"),
        }
    if isinstance(raw_info, dict):
        info_model = raw_info.get("model") if isinstance(raw_info.get("model"), str) else None
        if info_model:
            model = info_model
        info = {
            "model": model or "",
            "migration_markdown": raw_info.get("migrationMarkdown", raw_info.get("migration_markdown")),
            "retirement_at": raw_info.get("retirementAt", raw_info.get("retirement_at")),
            "upgrade_copy": raw_info.get("upgradeCopy", raw_info.get("upgrade_copy")),
            "model_link": raw_info.get("modelLink", raw_info.get("model_link")),
        }
    if info is not None and not info.get("model") and model:
        info["model"] = model
    return model, info


def _normalize_tiers(item: dict[str, Any]) -> list[dict[str, str]]:
    raw = item.get("serviceTiers")
    if not isinstance(raw, list):
        raw = item.get("service_tiers")
    tiers: list[dict[str, str]] = []
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict):
                tiers.append(
                    {
                        "id": _as_str(entry.get("id")),
                        "name": _as_str(entry.get("name")),
                        "description": _as_str(entry.get("description")),
                    }
                )
    return tiers


def normalize_model(item: dict[str, Any], *, priority: int | None = None) -> dict[str, Any] | None:
    """Normalize both app-server v2 and cached-catalog model shapes."""
    if not isinstance(item, dict):
        return None
    model_id = item.get("id") or item.get("model") or item.get("slug")
    if not isinstance(model_id, str) or not model_id.strip():
        return None
    model_id = model_id.strip()
    efforts = _normalize_efforts(item)
    upgrade_model, upgrade_info = _normalize_upgrade(item)

    hidden: bool
    if "hidden" in item:
        hidden = bool(item.get("hidden"))
    else:
        visibility = item.get("visibility")
        hidden = visibility not in (None, "list", "visible", "default")
    if "visibility" in item and item.get("visibility") == "hide":
        hidden = True

    default_effort = item.get("defaultReasoningEffort") or item.get("default_reasoning_level") or ""
    display_name = item.get("displayName") or item.get("display_name") or model_id
    default_service_tier = item.get("defaultServiceTier") or item.get("default_service_tier")
    speed_tiers = item.get("additionalSpeedTiers")
    if not isinstance(speed_tiers, list):
        speed_tiers = item.get("additional_speed_tiers")
    modalities = item.get("inputModalities")
    if not isinstance(modalities, list):
        modalities = item.get("input_modalities") or []
    access_programs = item.get("availableAccessPrograms", item.get("available_access_programs"))
    priority_value = priority if priority is not None else item.get("priority")
    support_verbosity = item.get("support_verbosity", item.get("supportsVerbosity", True))

    normalized: dict[str, Any] = {
        "id": model_id,
        "model": _as_str(item.get("model"), model_id),
        "display_name": _as_str(display_name, model_id),
        "description": _as_str(item.get("description")),
        "default_reasoning_effort": _as_str(default_effort),
        "supported_reasoning_efforts": efforts,
        "reasoning_levels": [e["reasoning_effort"] for e in efforts],
        "hidden": hidden,
        "deprecated": bool(hidden and upgrade_model),
        "is_default": bool(item.get("isDefault", item.get("is_default", False))),
        "upgrade": upgrade_model,
        "upgrade_info": upgrade_info,
        "retirement_at": (upgrade_info or {}).get("retirement_at") if upgrade_info else None,
        "migration_markdown": (upgrade_info or {}).get("migration_markdown") if upgrade_info else None,
        "upgrade_copy": (upgrade_info or {}).get("upgrade_copy") if upgrade_info else None,
        "model_link": (upgrade_info or {}).get("model_link") if upgrade_info else None,
        "additional_speed_tiers": [str(x) for x in speed_tiers] if isinstance(speed_tiers, list) else [],
        "service_tiers": _normalize_tiers(item),
        "default_service_tier": default_service_tier if isinstance(default_service_tier, str) else None,
        "input_modalities": [str(x) for x in modalities] if isinstance(modalities, list) else [],
        "multi_agent_version": item.get("multiAgentVersion", item.get("multi_agent_version")),
        "available_access_programs": access_programs if isinstance(access_programs, dict) else None,
        "supports_personality": bool(item.get("supportsPersonality", item.get("supports_personality", False))),
        "supports_verbosity": bool(support_verbosity) if isinstance(support_verbosity, bool) else True,
        "availability_nux": item.get("availabilityNux", item.get("availability_nux")),
        "priority": int(priority_value) if isinstance(priority_value, int) else None,
    }
    return normalized


def normalize_models(raw_models: Iterable[Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Return normalized models (ordered, de-duplicated) and duplicate IDs found."""
    models: list[dict[str, Any]] = []
    seen: set[str] = set()
    duplicates: list[str] = []
    for index, item in enumerate(raw_models):
        normalized = normalize_model(item, priority=index + 1 if isinstance(item, dict) and "priority" not in item else None)
        if normalized is None:
            continue
        model_id = normalized["id"]
        if model_id in seen:
            duplicates.append(model_id)
            continue
        seen.add(model_id)
        models.append(normalized)
    return models, duplicates


def load_model_cache(codex_home: Path) -> dict[str, Any] | None:
    path = Path(codex_home) / "models_cache.json"
    data = read_json(path, default=None)
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        return None
    models, duplicates = normalize_models(data["models"])
    return {
        "models": models,
        "duplicates": duplicates,
        "fetched_at": data.get("fetched_at"),
        "etag": data.get("etag"),
        "client_version": data.get("client_version"),
        "path": str(path),
    }


def _live_fresh(snapshot: CatalogSnapshot, freshness_minutes: int, *, now: Any = None) -> bool:
    age = age_seconds(snapshot.checked_at, now=now)
    return age is not None and age <= max(1, freshness_minutes) * 60


def acquire_live_catalog(
    client: AppServerClient,
    *,
    page_limit: int = 100,
    max_pages: int = 100,
    retry_attempts: int = 2,
    sleep: Callable[[float], None] = time.sleep,
) -> CatalogSnapshot:
    """Fetch a live catalog using model/list pagination.

    Returns an authoritative snapshot only when every page was retrieved and the
    catalog is non-empty.  Errors are classified, never raised to the caller.
    """
    checked_at = now_iso()
    try:
        raw_models = call_with_retries(
            lambda: client.fetch_all_models(page_limit=page_limit, max_pages=max_pages),
            attempts=retry_attempts,
            base_delay=0.15,
            sleep=sleep,
        )
    except AppServerError as exc:
        return CatalogSnapshot(
            checked_at=checked_at,
            source=CATALOG_SOURCE_NONE,
            complete=False,
            authoritative=False,
            fresh=False,
            error=str(exc),
            error_kind=exc.kind,
            note="Live model/list failed; no removal or replacement is inferred.",
        )
    except Exception as exc:  # defensive: malformed responses must not look authoritative
        return CatalogSnapshot(
            checked_at=checked_at,
            source=CATALOG_SOURCE_NONE,
            complete=False,
            authoritative=False,
            fresh=False,
            error=f"{type(exc).__name__}: {exc}",
            error_kind="protocol",
            note="Live model/list failed; no removal or replacement is inferred.",
        )

    models, duplicates = normalize_models(raw_models)
    if not models or duplicates:
        reason = "empty model catalog" if not models else f"duplicate model ids: {', '.join(sorted(set(duplicates)))}"
        return CatalogSnapshot(
            checked_at=checked_at,
            source=CATALOG_SOURCE_NONE,
            complete=False,
            authoritative=False,
            fresh=False,
            models=models,
            error=f"Incomplete live catalog: {reason}",
            error_kind="incomplete",
            note="Incomplete catalog treated as unusable for removal/migration decisions.",
        )
    return CatalogSnapshot(
        checked_at=checked_at,
        source=CATALOG_SOURCE_LIVE,
        complete=True,
        authoritative=True,
        fresh=True,
        models=models,
        note="Complete catalog fetched live with model/list pagination.",
    )


def acquire_cached_catalog(
    codex_home: Path,
    freshness_minutes: int,
    *,
    error: str = "",
    error_kind: str = "",
    now: Any = None,
) -> CatalogSnapshot:
    checked_at = now_iso()
    cache = load_model_cache(codex_home)
    if cache is None or not cache["models"]:
        return CatalogSnapshot(
            checked_at=checked_at,
            source=CATALOG_SOURCE_NONE,
            complete=False,
            authoritative=False,
            fresh=False,
            error=error or "No live or cached model catalog available",
            error_kind=error_kind or "unavailable",
            note="No catalog; compatibility checks requiring a catalog are unavailable.",
        )
    fetched_at = cache.get("fetched_at")
    fresh = bool(_live_fresh(CatalogSnapshot(checked_at=fetched_at or ""), freshness_minutes, now=now))
    age_note = "stale" if not fresh else "within freshness window"
    return CatalogSnapshot(
        checked_at=checked_at,
        source=CATALOG_SOURCE_CACHE,
        complete=True,
        authoritative=False,
        fresh=fresh,
        models=cache["models"],
        cache_fetched_at=fetched_at,
        error=error,
        error_kind=error_kind,
        note=(
            f"Using Codex's cached catalog ({age_note}); not authoritative for confirmed model removal. "
            "No replacement is applied from cached data."
        ),
    )


def _public_model_comparable(model: dict[str, Any]) -> dict[str, Any]:
    return {
        "display_name": model.get("display_name"),
        "description": model.get("description"),
        "default_reasoning_effort": model.get("default_reasoning_effort"),
        "reasoning_levels": list(model.get("reasoning_levels", [])),
        "hidden": bool(model.get("hidden")),
        "deprecated": bool(model.get("deprecated")),
        "upgrade": model.get("upgrade"),
        "is_default": bool(model.get("is_default")),
        "input_modalities": list(model.get("input_modalities", [])),
        "service_tiers": [t.get("id") for t in model.get("service_tiers", [])],
        "supports_verbosity": bool(model.get("supports_verbosity", True)),
        "multi_agent_version": model.get("multi_agent_version"),
    }


def compare_catalogs(
    previous_models: list[dict[str, Any]] | None,
    current_models: list[dict[str, Any]],
    *,
    authoritative: bool,
) -> dict[str, Any]:
    """Compute catalog changes.  Removals only when ``authoritative`` and a baseline exists."""
    changes: dict[str, Any] = {
        "baseline": False,
        "comparison_performed": False,
        "authoritative": bool(authoritative),
        "new_models": [],
        "removed_confirmed": [],
        "removed_models": [],
        "metadata_changes": [],
        "reasoning_changes": [],
        "upgrade_changes": [],
        "default_changed": None,
    }
    if previous_models is None:
        changes["baseline"] = True
        return changes
    if not authoritative:
        # Cached/incomplete catalogs can note newly seen IDs but never removals.
        prev_ids = {m["id"] for m in previous_models}
        newly_seen = sorted(m["id"] for m in current_models if m["id"] not in prev_ids)
        changes["newly_seen_unverified"] = newly_seen
        return changes
    changes["comparison_performed"] = True
    prev = {m["id"]: m for m in previous_models}
    curr = {m["id"]: m for m in current_models}
    changes["new_models"] = sorted(curr.keys() - prev.keys())
    changes["removed_confirmed"] = sorted(prev.keys() - curr.keys())
    changes["removed_models"] = [
        {
            "id": model_id,
            "display_name": prev[model_id].get("display_name"),
            "upgrade": prev[model_id].get("upgrade"),
            "upgrade_info": prev[model_id].get("upgrade_info"),
        }
        for model_id in changes["removed_confirmed"]
    ]
    for model_id in sorted(prev.keys() & curr.keys()):
        before = _public_model_comparable(prev[model_id])
        after = _public_model_comparable(curr[model_id])
        if before == after:
            continue
        fields = sorted(k for k in before if before[k] != after.get(k))
        changes["metadata_changes"].append({"model": model_id, "fields": fields})
        if before["reasoning_levels"] != after["reasoning_levels"]:
            changes["reasoning_changes"].append(
                {
                    "model": model_id,
                    "before": before["reasoning_levels"],
                    "after": after["reasoning_levels"],
                }
            )
        if before["upgrade"] != after["upgrade"] or before["deprecated"] != after["deprecated"]:
            changes["upgrade_changes"].append(
                {
                    "model": model_id,
                    "before_upgrade": before["upgrade"],
                    "after_upgrade": after["upgrade"],
                    "before_deprecated": before["deprecated"],
                    "after_deprecated": after["deprecated"],
                }
            )
    prev_default = next((m["id"] for m in previous_models if m.get("is_default")), None)
    curr_default = next((m["id"] for m in current_models if m.get("is_default")), None)
    if prev_default != curr_default:
        changes["default_changed"] = {"before": prev_default, "after": curr_default}
    return changes


class CatalogService:
    """Acquires catalogs and records runs/changes in application state."""

    def __init__(self, db: Database, codex_home: Path, *, freshness_minutes: int = 1440):
        self.db = db
        self.codex_home = Path(codex_home)
        self.freshness_minutes = int(freshness_minutes)

    def acquire_live(self, client: AppServerClient, *, retry_attempts: int = 2, sleep: Callable[[float], None] = time.sleep) -> CatalogSnapshot:
        return acquire_live_catalog(client, retry_attempts=retry_attempts, sleep=sleep)

    def record(self, snapshot: CatalogSnapshot) -> CatalogSnapshot:
        """Persist a catalog run and attach computed changes."""
        previous_models: list[dict[str, Any]] | None = None
        if snapshot.authoritative_now:
            previous = self.db.latest_authoritative_catalog_run(with_models=True)
            if previous is not None:
                previous_models = previous.get("models", [])
        snapshot.changes = compare_catalogs(
            previous_models,
            snapshot.models,
            authoritative=snapshot.authoritative_now,
        )
        snapshot.run_id = self.db.add_catalog_run(snapshot.to_run_dict())
        return snapshot

    def fallback(self, *, error: str = "", error_kind: str = "") -> CatalogSnapshot:
        return acquire_cached_catalog(
            self.codex_home,
            self.freshness_minutes,
            error=error,
            error_kind=error_kind,
        )

    def latest_snapshot(self) -> CatalogSnapshot | None:
        row = self.db.latest_catalog_run(with_models=True)
        if row is None:
            return None
        return snapshot_from_row(row)

    def fresh_authoritative_snapshot(self) -> CatalogSnapshot | None:
        row = self.db.latest_authoritative_catalog_run(with_models=True)
        if row is None:
            return None
        snap = snapshot_from_row(row)
        if snap.fresh or _live_fresh(snap, self.freshness_minutes):
            return snap
        return None


def snapshot_from_row(row: dict[str, Any]) -> CatalogSnapshot:
    return CatalogSnapshot(
        checked_at=row.get("checked_at") or now_iso(),
        source=row.get("source") or CATALOG_SOURCE_NONE,
        complete=bool(row.get("complete")),
        authoritative=bool(row.get("authoritative")),
        fresh=bool(row.get("fresh")),
        models=row.get("models") or [],
        error=row.get("error") or "",
        changes=row.get("changes") or {},
        run_id=row.get("id"),
    )


def availability_for_model(
    model: dict[str, Any] | None,
    *,
    model_id: str,
    catalog: CatalogSnapshot | None,
    confirmed_removed: set[str] | None = None,
) -> tuple[str, str]:
    """Return (availability, explanation) without over-claiming from stale data."""
    confirmed_removed = confirmed_removed or set()
    if model_id in confirmed_removed:
        return "removed", "Confirmed removed: absent from a complete live catalog after being present previously."
    if catalog is None or catalog.source == CATALOG_SOURCE_NONE or not catalog.complete:
        return "unknown", "No complete catalog is available; availability cannot be confirmed."
    if model is None:
        if catalog.authoritative_now:
            return "unavailable", "Not present in the complete live catalog returned by app-server."
        return "unknown", "Not present in the cached catalog; cached data cannot confirm removal."
    if model.get("hidden") and model.get("upgrade"):
        return "deprecated", "Hidden/deprecated in the catalog with official upgrade metadata."
    if model.get("hidden"):
        return "hidden", "Hidden from the default Codex picker (includeHidden=true)."
    return "available", "Listed in the current catalog."
