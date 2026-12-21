"""Compatibility policy, evidence-based optimization and recommendation planning.

Safety invariants:

* Monitor Only never modifies configuration.
* Cached, stale, empty, inconsistent or failed catalogs never trigger model
  removal or replacement.
* Official upgrades apply only for models the *live authoritative* catalog marks
  hidden/deprecated with an official upgrade, when the upgrade target exists.
* Role-assignment optimization requires measured benchmark samples meeting the
  configured minimum; it never runs or fabricates benchmarks implicitly.
"""

from __future__ import annotations

import json
from typing import Any, Iterable

from .catalog import CatalogSnapshot
from .config_state import ConfigState, TargetState, effective_agent_defaults
from .settings import AppSettings, ROLE_LABELS
from .toml_edit import MISSING, TomlEdit, TomlEditError, apply_toml_edits
from .util import CodexManagerError, now_iso, sha256_text

EFFORT_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "persistent")
VALID_VERBOSITY = ("low", "medium", "high")
ALLOWED_PROPOSED_FIELDS = ("model", "reasoning_effort", "verbosity", "service_tier")
TARGET_TYPE_LABELS = {
    "base": "Base config",
    "profile": "Profile",
    "agent": "Subagent",
    "subagent_default": "Subagent default",
}


class PolicyError(CodexManagerError):
    pass


class StaleRecommendation(PolicyError):
    pass


def recommendation_fingerprint(
    kind: str,
    target_file: str,
    target_id: str,
    current: dict[str, Any],
    proposed: dict[str, Any],
) -> str:
    payload = json.dumps(
        {
            "kind": kind,
            "target_file": target_file,
            "target_id": target_id,
            "current": current,
            "proposed": proposed,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256_text(payload)[:32]


def display_target(target: TargetState) -> str:
    if target.target_type == "base":
        return "Base configuration (config.toml)"
    if target.target_type == "profile":
        return f"Profile · {target.display_name} ({target.name}.config.toml)"
    if target.target_type == "subagent_default":
        return "Subagent defaults ([agents] in config.toml)"
    if target.target_type == "agent":
        return f"Subagent · {target.name} (agents/{target.name}.toml)"
    return target.display_name


def _supported_levels(model: dict[str, Any] | None) -> list[str]:
    if not model:
        return []
    levels = model.get("reasoning_levels")
    if isinstance(levels, list):
        return [str(level) for level in levels if isinstance(level, str)]
    return []


def _nearest_supported_effort(current: str, model: dict[str, Any]) -> str:
    levels = _supported_levels(model)
    if not levels:
        return ""
    if current in levels:
        return current
    if current in EFFORT_ORDER:
        current_index = EFFORT_ORDER.index(current)
        lower = [level for level in levels if level in EFFORT_ORDER and EFFORT_ORDER.index(level) <= current_index]
        if lower:
            return max(lower, key=lambda level: EFFORT_ORDER.index(level))
        return min(levels, key=lambda level: EFFORT_ORDER.index(level) if level in EFFORT_ORDER else 999)
    default = model.get("default_reasoning_effort")
    if isinstance(default, str) and default in levels:
        return default
    return levels[0]


def _with_valid_effort(model: dict[str, Any], current_effort: str) -> tuple[str | None, str]:
    """Return (new_effort_or_None, explanation) when moving to ``model``."""
    levels = _supported_levels(model)
    if not levels:
        return None, "target model exposes no reasoning levels in the catalog; reasoning effort left unchanged"
    if not current_effort:
        return None, "reasoning effort inherits the default; left unchanged"
    if current_effort in levels:
        return None, f"current effort '{current_effort}' is supported by {model.get('id')}"
    replacement = _nearest_supported_effort(current_effort, model)
    if not replacement:
        return None, "no supported replacement effort could be derived; reasoning effort left unchanged"
    return replacement, f"effort '{current_effort}' is unsupported by {model.get('id')}; nearest supported level '{replacement}' selected"


def _score_candidates(
    benchmarks: Iterable[dict[str, Any]],
    *,
    role_category: str,
    settings: AppSettings,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Aggregate measured benchmarks by (model, effort) with a transparent score."""
    rows: list[dict[str, Any]] = []
    for row in benchmarks:
        if row.get("role_category") != role_category:
            continue
        samples = int(row.get("samples") or 0)
        if samples <= 0:
            continue
        rows.append(
            {
                "model": str(row.get("model") or ""),
                "reasoning_effort": str(row.get("reasoning_effort") or ""),
                "samples": samples,
                "avg_quality": float(row.get("avg_quality") or 0.0),
                "avg_duration_ms": float(row.get("avg_duration_ms") or 0.0),
                "avg_credits_micros": float(row.get("avg_credits_micros") or 0.0),
                "avg_tokens": (float(row.get("total_tokens") or 0.0) / samples) if samples else 0.0,
            }
        )
    if not rows:
        return {}
    # Measured cost proxy: credits if present and positive, else tokens, else time.
    for row in rows:
        if row["avg_credits_micros"] > 0:
            row["cost_value"] = row["avg_credits_micros"] / 1_000_000.0
            row["cost_basis"] = "credits"
        elif row["avg_tokens"] > 0:
            row["cost_value"] = row["avg_tokens"] / 1000.0
            row["cost_basis"] = "tokens (thousands)"
        else:
            row["cost_value"] = row["avg_duration_ms"] / 60_000.0
            row["cost_basis"] = "duration (minutes)"
    max_cost = max(row["cost_value"] for row in rows) or 1.0
    q_weight = max(0.0, float(settings.quality_priority))
    u_weight = max(0.0, float(settings.usage_priority))
    total_weight = q_weight + u_weight
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        efficiency = 1.0 / (1.0 + (row["cost_value"] / max_cost))
        if total_weight > 0:
            score = (q_weight * row["avg_quality"] + u_weight * efficiency) / total_weight
        else:
            score = row["avg_quality"]
        key = (row["model"], row["reasoning_effort"])
        # Duplicate aggregate rows cannot occur with SQL grouping, but keep the
        # strongest measured sample defensively.
        if key not in result or row["samples"] > result[key]["samples"]:
            result[key] = {**row, "efficiency": round(efficiency, 6), "score": round(score, 6)}
    return result


def role_benchmark_recommendations(
    state: ConfigState,
    catalog: CatalogSnapshot | None,
    benchmarks: Iterable[dict[str, Any]],
    settings: AppSettings,
) -> list[dict[str, Any]]:
    if catalog is None or not catalog.complete or not catalog.models:
        return []
    by_model = catalog.by_id
    summaries_by_role: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
    for target in state.targets.values():
        role = target.role_category
        if role in summaries_by_role:
            continue
        rows = _score_candidates(benchmarks, role_category=role, settings=settings)
        # Keep only candidates currently available in the catalog and valid effort.
        eligible: dict[tuple[str, str], dict[str, Any]] = {}
        for (model_id, effort), row in rows.items():
            meta = by_model.get(model_id)
            if meta is None or meta.get("hidden"):
                continue
            levels = _supported_levels(meta)
            if levels and effort not in levels:
                continue
            eligible[(model_id, effort)] = row
        summaries_by_role[role] = eligible

    recs: list[dict[str, Any]] = []
    min_samples = int(settings.adaptive_min_samples)
    min_gain = float(settings.adaptive_min_quality_gain)
    for target in state.targets.values():
        if not target.model or target.target_type == "subagent_default" and not target.model:
            continue
        eligible = summaries_by_role.get(target.role_category, {})
        if not eligible:
            continue
        meta = by_model.get(target.model)
        effective_effort = target.reasoning_effort
        if not effective_effort and meta:
            effective_effort = str(meta.get("default_reasoning_effort") or "")
        current_key = (target.model, effective_effort)
        current = eligible.get(current_key)
        if current is None or current["samples"] < min_samples:
            continue
        best_key: tuple[str, str] | None = None
        best: dict[str, Any] | None = None
        for key, row in eligible.items():
            if key == current_key or row["samples"] < min_samples:
                continue
            # Candidate must not fail quality floor and must improve the chosen
            # weighted objective, while also showing a real quality or usage win.
            quality_ok = row["avg_quality"] >= current["avg_quality"] - 0.02
            usage_win = row["efficiency"] >= current["efficiency"] + 0.15
            quality_win = row["avg_quality"] >= current["avg_quality"] + min_gain
            if not quality_ok or not (quality_win or usage_win):
                continue
            if row["score"] <= current["score"] + 0.01:
                continue
            if best is None or row["score"] > best["score"]:
                best, best_key = row, key
        if best is None or best_key is None:
            continue
        new_model, new_effort = best_key
        proposed = {"model": new_model}
        if new_effort and new_effort != target.reasoning_effort:
            proposed["reasoning_effort"] = new_effort
        if proposed == {"model": target.model}:
            continue
        evidence = {
            "basis": "measured_benchmarks",
            "role_category": target.role_category,
            "role_label": ROLE_LABELS.get(target.role_category, target.role_category),
            "min_samples": min_samples,
            "min_quality_gain": min_gain,
            "current": {
                "model": target.model,
                "reasoning_effort": effective_effort,
                "samples": current["samples"],
                "avg_quality": round(current["avg_quality"], 4),
                "avg_duration_ms": round(current["avg_duration_ms"], 1),
                "avg_tokens": round(current["avg_tokens"], 1),
                "avg_credits": current["avg_credits_micros"],
                "efficiency": current["efficiency"],
                "score": current["score"],
            },
            "candidate": {
                "model": new_model,
                "reasoning_effort": new_effort,
                "samples": best["samples"],
                "avg_quality": round(best["avg_quality"], 4),
                "avg_duration_ms": round(best["avg_duration_ms"], 1),
                "avg_tokens": round(best["avg_tokens"], 1),
                "avg_credits": best["avg_credits_micros"],
                "efficiency": best["efficiency"],
                "score": best["score"],
                "cost_basis": best["cost_basis"],
            },
            "measured_not_estimated": True,
            "inference_invoked": False,
        }
        recs.append(
            _make_rec(
                kind="role_optimization",
                target=target,
                current=target.current,
                proposed=proposed,
                reason=(
                    f"Measured {ROLE_LABELS.get(target.role_category, target.role_category)} benchmark evidence "
                    f"({current['samples']}→{best['samples']} samples; quality {current['avg_quality']:.3f}→{best['avg_quality']:.3f}; "
                    f"weighted score {current['score']:.3f}→{best['score']:.3f}) favors {new_model} @ {new_effort}."
                ),
                risk="medium",
                evidence=evidence,
                priority=40,
            )
        )
    return recs


def _make_rec(
    *,
    kind: str,
    target: TargetState,
    current: dict[str, Any],
    proposed: dict[str, Any],
    reason: str,
    risk: str,
    evidence: dict[str, Any],
    priority: int,
) -> dict[str, Any]:
    current_display = {k: v for k, v in current.items() if v != ""}
    proposed_display = {k: v for k, v in proposed.items() if k in ALLOWED_PROPOSED_FIELDS and v != ""}
    return {
        "fingerprint": recommendation_fingerprint(kind, target.relative_path, target.target_id, current, proposed_display),
        "kind": kind,
        "target_type": target.target_type,
        "target_id": target.target_id,
        "target_name": display_target(target),
        "target_file": target.relative_path,
        "role_category": target.role_category,
        "current": current_display,
        "proposed": proposed_display,
        "reason": reason,
        "risk_level": risk,
        "status": "pending",
        "evidence": evidence,
        "priority": priority,
    }


def evaluate_compatibility(
    state: ConfigState,
    catalog: CatalogSnapshot | None,
    settings: AppSettings,
) -> list[dict[str, Any]]:
    """Evaluate model availability, official upgrades and reasoning validity."""
    recs: list[dict[str, Any]] = []
    if catalog is None or not catalog.complete or not catalog.models:
        return recs
    by_id = catalog.by_id
    removed_meta: dict[str, dict[str, Any]] = {}
    for item in (catalog.changes or {}).get("removed_models", []) or []:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            removed_meta[item["id"]] = item
    confirmed_removed = set((catalog.changes or {}).get("removed_confirmed", []) or [])
    authoritative = catalog.authoritative_now

    for target in state.targets.values():
        if not target.model:
            # Inherits a default/base model; no direct compatibility change.
            continue
        model_id = target.model
        meta = by_id.get(model_id)

        # 1. Confirmed removed model with an official mapping in the previous
        # authoritative catalog.
        if authoritative and model_id in confirmed_removed:
            removed = removed_meta.get(model_id, {})
            upgrade_id = removed.get("upgrade") if isinstance(removed.get("upgrade"), str) else None
            upgraded = by_id.get(upgrade_id) if upgrade_id else None
            if upgraded is not None:
                effort_change, effort_note = _with_valid_effort(upgraded, target.reasoning_effort)
                proposed = {"model": upgraded["id"]}
                if effort_change:
                    proposed["reasoning_effort"] = effort_change
                recs.append(
                    _make_rec(
                        kind="removed_model_upgrade",
                        target=target,
                        current=target.current,
                        proposed=proposed,
                        reason=(
                            f"{model_id} was confirmed removed by a complete live catalog; "
                            f"official upgrade {upgraded['id']} is present. {effort_note}."
                        ),
                        risk="low",
                        evidence={
                            "model": model_id,
                            "catalog_source": catalog.source,
                            "catalog_checked_at": catalog.checked_at,
                            "catalog_authoritative": True,
                            "upgrade_target": upgraded["id"],
                            "upgrade_info": removed.get("upgrade_info"),
                            "removed_confirmed_by_live_catalog": True,
                            "effort_note": effort_note,
                        },
                        priority=10,
                    )
                )
            else:
                recs.append(
                    _make_rec(
                        kind="manual_model_review",
                        target=target,
                        current=target.current,
                        proposed={},
                        reason=(
                            f"{model_id} was confirmed removed by a complete live catalog and no available official upgrade "
                            "target could be validated. Choose a replacement manually."
                        ),
                        risk="manual",
                        evidence={
                            "model": model_id,
                            "catalog_checked_at": catalog.checked_at,
                            "upgrade_target": upgrade_id,
                            "upgrade_target_available": False,
                            "catalog_authoritative": True,
                        },
                        priority=5,
                    )
                )
            continue

        if meta is None:
            # A live authoritative catalog lacking this model would have placed
            # it in removed_confirmed.  Absence without a prior authoritative
            # baseline is never treated as confirmed removal: request review
            # only, with no automatic or proposed replacement.
            if authoritative and model_id not in confirmed_removed:
                recs.append(
                    _make_rec(
                        kind="manual_model_review",
                        target=target,
                        current=target.current,
                        proposed={},
                        reason=(
                            f"{model_id} is not present in the complete live authoritative catalog, but no prior authoritative "
                            "baseline confirms its removal. No replacement is proposed automatically; review manually."
                        ),
                        risk="manual",
                        evidence={
                            "model": model_id,
                            "catalog_source": catalog.source,
                            "catalog_checked_at": catalog.checked_at,
                            "catalog_authoritative": True,
                            "confirmed_removed": False,
                            "replacement_proposed": False,
                        },
                        priority=5,
                    )
                )
            continue

        # 2. Deprecated/hidden model with an official upgrade, validated against
        # the complete live authoritative catalog only.
        if meta.get("hidden") and meta.get("upgrade"):
            upgrade_id = meta["upgrade"]
            if upgrade_id == model_id:
                continue
            upgraded = by_id.get(upgrade_id)
            if authoritative and upgraded is not None:
                effort_change, effort_note = _with_valid_effort(upgraded, target.reasoning_effort)
                proposed = {"model": upgraded["id"]}
                if effort_change:
                    proposed["reasoning_effort"] = effort_change
                recs.append(
                    _make_rec(
                        kind="official_upgrade",
                        target=target,
                        current=target.current,
                        proposed=proposed,
                        reason=(
                            f"{model_id} is marked deprecated by the live authoritative catalog with official upgrade "
                            f"{upgraded['id']}. {effort_note}."
                        ),
                        risk="low",
                        evidence={
                            "model": model_id,
                            "deprecated": True,
                            "catalog_source": catalog.source,
                            "catalog_checked_at": catalog.checked_at,
                            "catalog_authoritative": True,
                            "upgrade_target": upgraded["id"],
                            "upgrade_info": meta.get("upgrade_info"),
                            "retirement_at": meta.get("retirement_at"),
                            "effort_note": effort_note,
                        },
                        priority=20,
                    )
                )
            elif authoritative:
                recs.append(
                    _make_rec(
                        kind="manual_model_review",
                        target=target,
                        current=target.current,
                        proposed={},
                        reason=(
                            f"{model_id} is deprecated and lists upgrade {upgrade_id}, but that target is not present "
                            "in the live authoritative catalog. Choose a replacement manually."
                        ),
                        risk="manual",
                        evidence={
                            "model": model_id,
                            "catalog_checked_at": catalog.checked_at,
                            "upgrade_target": upgrade_id,
                            "upgrade_target_available": False,
                            "catalog_authoritative": True,
                        },
                        priority=5,
                    )
                )
            # Non-authoritative catalog: deliberately no replacement suggestion.
            continue

        # 3. Unsupported reasoning effort repair for a model in the catalog.
        levels = _supported_levels(meta)
        if target.reasoning_effort and levels and target.reasoning_effort not in levels:
            replacement = _nearest_supported_effort(target.reasoning_effort, meta)
            if replacement and replacement != target.reasoning_effort:
                recs.append(
                    _make_rec(
                        kind="reasoning_repair",
                        target=target,
                        current=target.current,
                        proposed={"reasoning_effort": replacement},
                        reason=(
                            f"{model_id} does not support reasoning effort '{target.reasoning_effort}'. "
                            f"The nearest supported level is '{replacement}'."
                        ),
                        risk="low",
                        evidence={
                            "model": model_id,
                            "unsupported_effort": target.reasoning_effort,
                            "supported_efforts": levels,
                            "replacement_effort": replacement,
                            "catalog_checked_at": catalog.checked_at,
                            "catalog_source": catalog.source,
                            "catalog_fresh": bool(catalog.fresh or authoritative),
                        },
                        priority=15,
                    )
                )

        # 4. Verbosity repair (Codex supports low/medium/high).
        if target.verbosity and target.verbosity.lower() not in VALID_VERBOSITY:
            recs.append(
                _make_rec(
                    kind="verbosity_repair",
                    target=target,
                    current=target.current,
                    proposed={"verbosity": "low"},
                    reason=f"Verbosity '{target.verbosity}' is not one of low/medium/high; reset to 'low'.",
                    risk="low",
                    evidence={"unsupported_verbosity": target.verbosity, "allowed": list(VALID_VERBOSITY)},
                    priority=16,
                )
            )
    return recs


def evaluate(
    state: ConfigState,
    catalog: CatalogSnapshot | None,
    settings: AppSettings,
    benchmarks: Iterable[dict[str, Any]] = (),
) -> list[dict[str, Any]]:
    recs = evaluate_compatibility(state, catalog, settings)
    recs.extend(role_benchmark_recommendations(state, catalog, benchmarks, settings))
    # De-duplicate by fingerprint, keeping first (highest-priority source).
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for rec in recs:
        if rec["fingerprint"] in seen:
            continue
        seen.add(rec["fingerprint"])
        unique.append(rec)
    return unique


def sync_recommendations(db: Any, recs: list[dict[str, Any]]) -> dict[str, Any]:
    """Upsert current recommendations and supersede resolved pending ones."""
    db.ensure_schema() if hasattr(db, "ensure_schema") else None
    ids: dict[str, int] = {}
    current_fps = {r["fingerprint"] for r in recs}
    for rec in recs:
        ids[rec["fingerprint"]] = db.upsert_recommendation(rec)
    superseded = 0
    for existing in db.list_recommendations(status="pending", limit=5000):
        if existing["fingerprint"] not in current_fps:
            db.update_recommendation_status(int(existing["id"]), "superseded")
            superseded += 1
    return {"active": len(recs), "superseded": superseded, "ids": ids}


def auto_eligible(rec: dict[str, Any], settings: AppSettings) -> bool:
    if rec.get("status") != "pending":
        return False
    if not rec.get("proposed"):
        return False
    kind = rec.get("kind")
    mode = settings.mode
    if mode == "monitor_only":
        return False
    if mode == "automatic_maintenance":
        if kind in ("official_upgrade", "removed_model_upgrade"):
            return bool(settings.auto_apply_official_upgrades)
        if kind in ("reasoning_repair", "verbosity_repair"):
            return bool(settings.auto_apply_reasoning_repairs)
        return False
    if mode == "adaptive_optimization":
        if kind in ("official_upgrade", "removed_model_upgrade"):
            return bool(settings.auto_apply_official_upgrades)
        if kind in ("reasoning_repair", "verbosity_repair"):
            return bool(settings.auto_apply_reasoning_repairs)
        if kind == "role_optimization":
            return bool(settings.adaptive_auto_apply)
        return False
    return False


def manual_eligible(rec: dict[str, Any], settings: AppSettings) -> tuple[bool, str]:
    kind = rec.get("kind")
    if rec.get("status") != "pending":
        return False, "Only pending recommendations can be applied."
    if not rec.get("proposed"):
        return False, "This item requires manual review; no validated replacement is proposed."
    if settings.mode == "monitor_only":
        return False, "Monitor Only never modifies configuration. Switch to Automatic Maintenance or Adaptive Optimization."
    if kind == "role_optimization" and settings.mode != "adaptive_optimization":
        return False, "Role optimization changes require Adaptive Optimization mode."
    return True, ""


def target_for_rec(state: ConfigState, rec: dict[str, Any]) -> TargetState:
    target = state.targets.get(str(rec.get("target_id") or ""))
    if target is None:
        # Backward-compatible lookup if target_id was not persisted (older rows).
        for candidate in state.targets.values():
            if candidate.relative_path == rec.get("target_file") and display_target(candidate) == rec.get("target_name"):
                return candidate
        raise StaleRecommendation("Target no longer exists in the current Codex configuration.")
    if target.relative_path != rec.get("target_file"):
        raise StaleRecommendation("Target moved to a different file since the recommendation was created.")
    return target


def _field_to_path(target: TargetState, field: str) -> tuple[tuple[str, ...], bool]:
    if field == "model":
        return target.model_path, False
    if field == "reasoning_effort":
        return target.effort_path, False
    if field == "verbosity":
        if target.verbosity_path is None:
            raise PolicyError("Target does not support verbosity edits.")
        return target.verbosity_path, False
    if field == "service_tier":
        if target.service_tier_path is None:
            raise PolicyError("Target does not support service tier edits.")
        return target.service_tier_path, False
    raise PolicyError(f"Unsupported field in recommendation: {field}")


def validate_recommendation_current(state: ConfigState, rec: dict[str, Any]) -> TargetState:
    target = target_for_rec(state, rec)
    current = target.current
    proposed = rec.get("proposed") or {}
    if not isinstance(proposed, dict) or not proposed:
        raise StaleRecommendation("Recommendation has no validated proposed values.")
    for field, expected_current in (rec.get("current") or {}).items():
        if field not in ALLOWED_PROPOSED_FIELDS:
            continue
        actual = current.get(field, "")
        if actual != expected_current:
            raise StaleRecommendation(
                f"{target.display_name}: {field} is now '{actual}', expected '{expected_current}'. Re-run Check Now."
            )
    if not any(proposed.get(field) not in (None, "", current.get(field)) for field in proposed):
        raise StaleRecommendation("Proposed values already match the current configuration.")
    for field in proposed:
        if field not in ALLOWED_PROPOSED_FIELDS:
            raise PolicyError(f"Recommendation contains unsupported field {field!r}.")
    return target


def build_plan(state: ConfigState, recs: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """Build a validated file plan from persisted recommendations.

    Raises :class:`StaleRecommendation` if any recommendation no longer matches
    the configuration state.  Comment/layout preservation and semantic equality
    verification are delegated to :mod:`toml_edit`.
    """
    if not recs:
        raise PolicyError("No recommendations selected.")
    edits_by_file: dict[str, list[TomlEdit]] = {}
    for rec in recs:
        target = validate_recommendation_current(state, rec)
        proposed = rec.get("proposed") or {}
        current = target.current
        for field, value in proposed.items():
            if not isinstance(value, str):
                raise PolicyError(f"Proposed {field} must be a string.")
            if value == current.get(field, ""):
                continue
            path, _ = _field_to_path(target, field)
            edits_by_file.setdefault(target.relative_path, []).append(TomlEdit(path, value))
    plan: dict[str, dict[str, str]] = {}
    for rel, edits in edits_by_file.items():
        file_state = state.files.get(rel)
        if file_state is None or not file_state.exists:
            raise StaleRecommendation(f"Managed file {rel} no longer exists.")
        if not file_state.parse_ok:
            raise PolicyError(f"Managed file {rel} is not valid TOML and cannot be edited safely.")
        try:
            new_text = apply_toml_edits(file_state.text, edits)
        except TomlEditError as exc:
            raise PolicyError(f"Safe edit of {rel} failed: {exc}") from exc
        if new_text == file_state.text:
            continue
        plan[rel] = {"proposed": new_text, "base_sha256": file_state.sha256}
    if not plan:
        raise PolicyError("Selected recommendations would make no changes.")
    return plan


def validate_proposed_config(
    proposed_map: dict[str, str],
    state: ConfigState,
    catalog: CatalogSnapshot | None,
) -> None:
    """Semantic validation used by the transaction engine before/after writes."""
    import tomllib

    by_id = catalog.by_id if catalog and catalog.complete else {}
    authoritative = bool(catalog and catalog.authoritative_now)
    proposed_models: set[str] = set()
    for rel, text in proposed_map.items():
        if not rel.endswith(".toml"):
            continue
        try:
            parsed = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise PolicyError(f"{rel} is not valid TOML: {exc}") from exc
        if not isinstance(parsed, dict):
            raise PolicyError(f"{rel} is not a TOML table")
        # Ensure all proposed models are present in a complete live catalog when
        # available; cached/incomplete catalog data must not block a safe repair.
        model_candidates: list[Any] = [parsed.get("model")]
        agents = parsed.get("agents")
        if isinstance(agents, dict):
            model_candidates.append(agents.get("default_subagent_model"))
        for model in model_candidates:
            if isinstance(model, str) and model:
                if by_id and model not in by_id:
                    raise PolicyError(f"{rel}: proposed model {model!r} is not in the validated live catalog")
                if not by_id and not authoritative:
                    raise PolicyError(f"{rel}: cannot validate model {model!r} without a complete live catalog")
                proposed_models.add(model)
    # Effective targets after the plan: verify every known model/effort pairing.
    for target in state.targets.values():
        new_model = target.model
        if target.model_path[0] == "model" and len(target.model_path) == 1:
            for rel, text in proposed_map.items():
                if rel == target.relative_path:
                    parsed = tomllib.loads(text)
                    value = parsed.get("model")
                    if isinstance(value, str):
                        new_model = value
        elif target.target_type == "subagent_default":
            for rel, text in proposed_map.items():
                if rel == target.relative_path:
                    parsed = tomllib.loads(text)
                    agents = parsed.get("agents")
                    if isinstance(agents, dict) and isinstance(agents.get("default_subagent_model"), str):
                        new_model = agents["default_subagent_model"]
        meta = by_id.get(new_model)
        if meta is not None:
            levels = _supported_levels(meta)
            new_effort = target.reasoning_effort
            # Determine proposed effort for the edited target.
            for rel, text in proposed_map.items():
                if rel != target.relative_path or not rel.endswith(".toml"):
                    continue
                parsed = tomllib.loads(text)
                if target.target_type == "subagent_default":
                    agents = parsed.get("agents")
                    if isinstance(agents, dict) and isinstance(agents.get("default_subagent_reasoning_effort"), str):
                        new_effort = agents["default_subagent_reasoning_effort"]
                elif target.target_type in ("profile", "agent", "base"):
                    if isinstance(parsed.get("model_reasoning_effort"), str):
                        new_effort = parsed["model_reasoning_effort"]
            if levels and new_effort and new_effort not in levels:
                raise PolicyError(
                    f"{target.display_name}: effort {new_effort!r} is not supported by {new_model} ({', '.join(levels)})"
                )

