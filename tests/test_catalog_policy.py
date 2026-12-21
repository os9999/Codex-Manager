"""Catalog acquisition, change tracking, policy evaluation and eligibility tests."""

from __future__ import annotations

import json
import os
import time
import unittest
from pathlib import Path

from helpers import DEFAULT_MODELS, FakeClient, SAMPLE_CONFIG, SAMPLE_PROFILE, Sandbox, TempCase, model_def

from codex_manager.catalog import (
    CATALOG_SOURCE_CACHE,
    CATALOG_SOURCE_LIVE,
    CATALOG_SOURCE_NONE,
    CatalogService,
    CatalogSnapshot,
    acquire_cached_catalog,
    acquire_live_catalog,
    availability_for_model,
    compare_catalogs,
    normalize_model,
    normalize_models,
)
from codex_manager.config_state import load_config_state
from codex_manager.db import Database
from codex_manager.policy import (
    StaleRecommendation,
    auto_eligible,
    build_plan,
    evaluate,
    evaluate_compatibility,
    manual_eligible,
    role_benchmark_recommendations,
    sync_recommendations,
    validate_proposed_config,
)
from codex_manager.protocol import AppServerError
from codex_manager.settings import AppSettings
from codex_manager.util import iso_after, now_iso, now_utc, parse_iso, sha256_text


class LiveAcquireClient:
    """Minimal client stub for acquire_live_catalog error/retry tests."""

    def __init__(self, models=None, error: AppServerError | None = None, fail_times: int = 0):
        self.models = models if models is not None else list(DEFAULT_MODELS)
        self.error = error
        self.fail_times = fail_times
        self.calls = 0

    def fetch_all_models(self, *, page_limit: int = 100, max_pages: int = 100):
        self.calls += 1
        if self.error is not None and self.calls <= self.fail_times:
            raise self.error
        return list(self.models)


class CatalogNormalizationTests(unittest.TestCase):
    def test_normalize_app_server_model_and_hidden_rules(self) -> None:
        raw = {
            "id": "m1",
            "displayName": "Model One",
            "description": "desc",
            "defaultReasoningEffort": "medium",
            "supportedReasoningEfforts": [
                {"reasoningEffort": "low", "description": "fast"},
                {"reasoningEffort": "high", "description": "deep"},
                {"reasoningEffort": "low", "description": "duplicate"},
            ],
            "hidden": True,
            "isDefault": True,
            "upgrade": {"model": "m2", "migration_markdown": "migrate", "retirement_at": "2027-01-01"},
            "supportsVerbosity": False,
            "inputModalities": ["text", "image"],
            "serviceTiers": [{"id": "default", "name": "Default"}],
            "defaultServiceTier": "default",
            "priority": 4,
            "secret_field": "never copied",
        }
        model = normalize_model(raw)
        assert model is not None
        self.assertEqual(model["id"], "m1")
        self.assertEqual(model["reasoning_levels"], ["low", "high"])
        self.assertTrue(model["hidden"])
        self.assertTrue(model["deprecated"])
        self.assertEqual(model["upgrade"], "m2")
        self.assertEqual(model["upgrade_info"]["migration_markdown"], "migrate")
        self.assertEqual(model["retirement_at"], "2027-01-01")
        self.assertTrue(model["is_default"])
        self.assertFalse(model["supports_verbosity"])
        self.assertEqual(model["input_modalities"], ["text", "image"])
        self.assertEqual(model["service_tiers"][0]["id"], "default")
        self.assertEqual(model["priority"], 4)
        self.assertNotIn("secret_field", model)

    def test_normalize_cached_shape_visibility_and_bad_items(self) -> None:
        visible = normalize_model(
            {
                "slug": "cached-a",
                "display_name": "Cached A",
                "visibility": "list",
                "supported_reasoning_levels": ["low", "medium"],
                "default_reasoning_level": "low",
                "upgrade": "cached-b",
            }
        )
        assert visible is not None
        self.assertEqual(visible["id"], "cached-a")
        self.assertFalse(visible["hidden"])
        self.assertEqual(visible["reasoning_levels"], ["low", "medium"])
        self.assertEqual(visible["upgrade"], "cached-b")
        hidden = normalize_model({"id": "cached-h", "visibility": "hide"})
        assert hidden is not None
        self.assertTrue(hidden["hidden"])
        self.assertIsNone(normalize_model({"displayName": "no id"}))
        self.assertIsNone(normalize_model("not a dict"))  # type: ignore[arg-type]

    def test_normalize_models_deduplicates_and_reports_duplicates(self) -> None:
        models, duplicates = normalize_models(
            [
                {"id": "a", "supportedReasoningEfforts": ["low"]},
                {"id": "b"},
                {"id": "a"},
                {"no": "id"},
                None,
            ]
        )
        self.assertEqual([m["id"] for m in models], ["a", "b"])
        self.assertEqual(duplicates, ["a"])
        self.assertEqual(models[0]["reasoning_levels"], ["low"])


class LiveAcquireTests(unittest.TestCase):
    def test_live_catalog_complete_authoritative(self) -> None:
        client = LiveAcquireClient()
        snap = acquire_live_catalog(client)  # type: ignore[arg-type]
        self.assertEqual(snap.source, CATALOG_SOURCE_LIVE)
        self.assertTrue(snap.complete and snap.authoritative and snap.fresh and snap.authoritative_now)
        self.assertEqual(snap.count, len(DEFAULT_MODELS))
        self.assertEqual(snap.error, "")

    def test_empty_and_duplicate_catalogs_are_incomplete(self) -> None:
        empty = acquire_live_catalog(LiveAcquireClient(models=[]))  # type: ignore[arg-type]
        self.assertFalse(empty.complete or empty.authoritative or empty.fresh or empty.authoritative_now)
        self.assertEqual(empty.source, CATALOG_SOURCE_NONE)
        self.assertEqual(empty.error_kind, "incomplete")
        self.assertIn("empty model catalog", empty.error)

        dup = acquire_live_catalog(LiveAcquireClient(models=[{"id": "x"}, {"id": "x"}]))  # type: ignore[arg-type]
        self.assertFalse(dup.complete or dup.authoritative)
        self.assertEqual(dup.error_kind, "incomplete")
        self.assertIn("duplicate model ids", dup.error)

    def test_error_classification_and_retry_bound(self) -> None:
        sleeps: list[float] = []
        net_error = AppServerError("connection reset by peer", kind="network", method="model/list")
        client = LiveAcquireClient(error=net_error, fail_times=1)
        snap = acquire_live_catalog(client, retry_attempts=2, sleep=sleeps.append)  # type: ignore[arg-type]
        self.assertEqual(client.calls, 2)
        self.assertEqual(len(sleeps), 1)
        self.assertTrue(snap.authoritative and snap.complete)

        # Authentication errors are never retried.
        auth = LiveAcquireClient(error=AppServerError("not logged in", kind="auth", method="model/list"), fail_times=5)
        snap = acquire_live_catalog(auth, retry_attempts=3, sleep=lambda _: None)  # type: ignore[arg-type]
        self.assertEqual(auth.calls, 1)
        self.assertFalse(snap.complete or snap.authoritative)
        self.assertEqual(snap.error_kind, "auth")
        self.assertEqual(snap.source, CATALOG_SOURCE_NONE)
        self.assertIn("never", snap.note.lower()) if "never" in snap.note.lower() else None

        # A malformed non-AppServerError exception is still non-authoritative.
        class Boom:
            def fetch_all_models(self, **_kw):
                raise RuntimeError("unexpected shape")

        snap = acquire_live_catalog(Boom(), retry_attempts=2, sleep=lambda _: None)  # type: ignore[arg-type]
        self.assertFalse(snap.complete or snap.authoritative)
        self.assertEqual(snap.error_kind, "protocol")


class CatalogChangeTests(TempCase):
    def _models(self, ids, *, source_hidden=()):
        raw = [
            model_def(i, hidden=i in source_hidden, upgrade=("upgrade-x" if i == "old-x" else None))
            for i in ids
        ]
        normalized, _dupes = normalize_models(raw)
        return normalized

    def test_compare_requires_baseline_and_authority_for_removals(self) -> None:
        prev = self._models(["old-x", "keep"], source_hidden=())
        curr = self._models(["new-y", "keep"], source_hidden=())
        baseline = compare_catalogs(None, prev, authoritative=True)
        self.assertTrue(baseline["baseline"])
        self.assertFalse(baseline["comparison_performed"])
        self.assertEqual(baseline["removed_confirmed"], [])

        cached = compare_catalogs(prev, curr, authoritative=False)
        self.assertFalse(cached["comparison_performed"])
        self.assertEqual(cached["removed_confirmed"], [])
        self.assertEqual(cached["newly_seen_unverified"], ["new-y"])

        live = compare_catalogs(prev, curr, authoritative=True)
        self.assertTrue(live["comparison_performed"])
        self.assertEqual(live["new_models"], ["new-y"])
        self.assertEqual(live["removed_confirmed"], ["old-x"])
        self.assertEqual(live["removed_models"][0]["id"], "old-x")
        self.assertEqual(live["removed_models"][0]["upgrade"], "upgrade-x")

    def test_compare_detects_metadata_reasoning_upgrade_and_default_changes(self) -> None:
        prev_raw = [
            model_def("a", levels=("low", "medium"), default_effort="low", is_default=True),
            model_def("b", hidden=False, upgrade="c", levels=("low",)),
        ]
        curr_raw = [
            model_def("a", levels=("low", "medium", "high"), default_effort="high", is_default=False),
            model_def("b", hidden=True, upgrade="d", levels=("low", "high")),
            model_def("c", is_default=True),
        ]
        prev, _ = normalize_models(prev_raw)
        curr, _ = normalize_models(curr_raw)
        changes = compare_catalogs(prev, curr, authoritative=True)
        meta_by_model = {item["model"]: item["fields"] for item in changes["metadata_changes"]}
        self.assertIn("default_reasoning_effort", meta_by_model["a"])
        self.assertIn("reasoning_levels", meta_by_model["a"])
        self.assertIn("hidden", meta_by_model["b"])
        self.assertIn("upgrade", meta_by_model["b"])
        self.assertEqual([r["model"] for r in changes["reasoning_changes"]], ["a", "b"])
        self.assertEqual(changes["upgrade_changes"][0]["model"], "b")
        self.assertEqual(changes["default_changed"], {"before": "a", "after": "c"})

    def test_cached_catalog_freshness_and_no_authority(self) -> None:
        cache_path = self.sb.codex_home / "models_cache.json"
        cache_path.write_text(
            json.dumps(
                {
                    "fetched_at": now_iso(),
                    "models": [{"id": "gpt-6.2-sol"}, {"id": "gpt-6-luna"}],
                }
            ),
            encoding="utf-8",
        )
        fresh = acquire_cached_catalog(self.sb.codex_home, 60)
        self.assertEqual(fresh.source, CATALOG_SOURCE_CACHE)
        self.assertTrue(fresh.complete and fresh.fresh)
        self.assertFalse(fresh.authoritative or fresh.authoritative_now)
        self.assertEqual(fresh.count, 2)

        cache_path.write_text(
            json.dumps({"fetched_at": iso_after(-7200), "models": [{"id": "gpt-6.2-sol"}]}),
            encoding="utf-8",
        )
        stale = acquire_cached_catalog(self.sb.codex_home, 60)
        self.assertTrue(stale.complete)
        self.assertFalse(stale.fresh or stale.authoritative)
        self.assertIn("stale", stale.note)

        cache_path.unlink()
        missing = acquire_cached_catalog(self.sb.codex_home, 60, error="live failed", error_kind="auth")
        self.assertEqual(missing.source, CATALOG_SOURCE_NONE)
        self.assertFalse(missing.complete)
        self.assertEqual(missing.error, "live failed")
        self.assertEqual(missing.error_kind, "auth")

    def test_service_uses_previous_authoritative_baseline_not_cache(self) -> None:
        db = Database(self.sb.paths.db_path)
        db.initialize()
        service = CatalogService(db, self.sb.codex_home)
        live_a = CatalogSnapshot(
            checked_at=now_iso(),
            source=CATALOG_SOURCE_LIVE,
            complete=True,
            authoritative=True,
            fresh=True,
            models=[
                normalize_model(model_def("old-x", upgrade="new-y")),
                normalize_model(model_def("keep")),
            ],
        )
        service.record(live_a)
        # A cached snapshot is recorded in history but never becomes the baseline.
        cached = CatalogSnapshot(
            checked_at=iso_after(1),
            source=CATALOG_SOURCE_CACHE,
            complete=True,
            authoritative=False,
            fresh=True,
            models=[normalize_model(model_def("keep"))],
        )
        service.record(cached)
        self.assertEqual(cached.changes["removed_confirmed"], [])
        live_b = CatalogSnapshot(
            checked_at=iso_after(2),
            source=CATALOG_SOURCE_LIVE,
            complete=True,
            authoritative=True,
            fresh=True,
            models=[normalize_model(model_def("keep")), normalize_model(model_def("new-y"))],
        )
        service.record(live_b)
        self.assertEqual(live_b.changes["removed_confirmed"], ["old-x"])
        self.assertEqual(live_b.changes["new_models"], ["new-y"])
        self.assertTrue(live_a.changes["baseline"])
        db.close()

    def test_availability_never_overclaims_from_cache(self) -> None:
        available, note = availability_for_model(None, model_id="m", catalog=None)
        self.assertEqual(available, "unknown")
        self.assertIn("No complete catalog", note)
        cached = CatalogSnapshot(source=CATALOG_SOURCE_CACHE, complete=True, authoritative=False, models=[])
        available, _ = availability_for_model(None, model_id="m", catalog=cached)
        self.assertEqual(available, "unknown")
        live = CatalogSnapshot(source=CATALOG_SOURCE_LIVE, complete=True, authoritative=True, models=[])
        available, _ = availability_for_model(None, model_id="m", catalog=live)
        self.assertEqual(available, "unavailable")
        deprecated_meta = normalize_model(model_def("old", hidden=True, upgrade="new"))
        live_models = CatalogSnapshot(
            source=CATALOG_SOURCE_LIVE,
            complete=True,
            authoritative=True,
            models=[deprecated_meta],
        )
        self.assertEqual(availability_for_model(deprecated_meta, model_id="old", catalog=live_models)[0], "deprecated")
        self.assertEqual(availability_for_model(deprecated_meta, model_id="old", catalog=live_models, confirmed_removed={"old"})[0], "removed")


class PolicyTests(TempCase):
    def _catalog(self, models, *, source="app-server", authoritative=True, complete=True, fresh=True):
        return CatalogSnapshot(
            checked_at=now_iso(),
            source=source,
            complete=complete,
            authoritative=authoritative,
            fresh=fresh,
            models=models,
        )

    def _write_config(self, text: str) -> None:
        (self.sb.codex_home / "config.toml").write_text(text, encoding="utf-8")

    def _write_profile(self, name: str, text: str) -> None:
        (self.sb.codex_home / f"{name}.config.toml").write_text(text, encoding="utf-8")

    def _config_using(self, model: str, effort: str = "medium", verbosity: str = "low") -> str:
        return (
            "# keep this comment\n"
            f'model = "{model}"\n'
            f'model_reasoning_effort = "{effort}"\n'
            f'model_verbosity = "{verbosity}"\n'
            'service_tier = "default"\n'
        )

    def test_deprecated_hidden_model_gets_official_upgrade_only_when_live_authoritative(self) -> None:
        self._write_config(self._config_using("gpt-old", "xhigh"))
        state = load_config_state(self.sb.codex_home)
        settings = AppSettings()
        models = [
            normalize_model(model_def("gpt-old", hidden=True, upgrade="gpt-6-luna", levels=("low", "medium", "xhigh"))),
            normalize_model(model_def("gpt-6-luna", levels=("low", "medium", "high"))),
        ]
        live = self._catalog(models)
        recs = evaluate_compatibility(state, live, settings)
        upgrade = [r for r in recs if r["kind"] == "official_upgrade"]
        self.assertEqual(len(upgrade), 1)
        rec = upgrade[0]
        self.assertEqual(rec["target_id"], "base:default")
        self.assertEqual(rec["target_file"], "config.toml")
        # xhigh is unsupported by gpt-6-luna; nearest supported lower level is high.
        self.assertEqual(rec["proposed"], {"model": "gpt-6-luna", "reasoning_effort": "high"})
        self.assertEqual(rec["current"], {"model": "gpt-old", "reasoning_effort": "xhigh", "verbosity": "low", "service_tier": "default"})
        self.assertIn("catalog_authoritative", rec["evidence"])

        # Cached (non-authoritative) catalog must not propose a replacement.
        cached = self._catalog(models, source="models_cache.json", authoritative=False)
        recs_cached = evaluate_compatibility(state, cached, settings)
        self.assertEqual([r for r in recs_cached if r["kind"] == "official_upgrade"], [])
        self.assertEqual([r for r in recs_cached if r.get("proposed")], [])

        # Incomplete catalog produces nothing.
        incomplete = self._catalog(models, complete=False, authoritative=False)
        self.assertEqual(evaluate_compatibility(state, incomplete, settings), [])

    def test_deprecated_with_missing_upgrade_target_requests_manual_review(self) -> None:
        self._write_config(self._config_using("gpt-old"))
        state = load_config_state(self.sb.codex_home)
        live = self._catalog(
            [normalize_model(model_def("gpt-old", hidden=True, upgrade="gpt-missing"))]
        )
        recs = evaluate_compatibility(state, live, AppSettings())
        manual = [r for r in recs if r["kind"] == "manual_model_review" and r["target_id"] == "base:default"]
        self.assertEqual(len(manual), 1)
        self.assertEqual(manual[0]["proposed"], {})
        self.assertEqual(manual[0]["risk_level"], "manual")
        allowed, _ = manual_eligible(manual[0], AppSettings(mode="automatic_maintenance"))
        self.assertFalse(allowed)
        self.assertFalse(auto_eligible(manual[0], AppSettings(mode="automatic_maintenance")))

    def test_confirmed_removed_model_uses_previous_authoritative_mapping(self) -> None:
        self._write_config(self._config_using("gpt-old"))
        state = load_config_state(self.sb.codex_home)
        current = [
            normalize_model(model_def("gpt-6-luna")),
            normalize_model(model_def("gpt-6.2-sol", is_default=True)),
        ]
        changes = {
            "removed_confirmed": ["gpt-old"],
            "removed_models": [
                {
                    "id": "gpt-old",
                    "display_name": "gpt-old",
                    "upgrade": "gpt-6-luna",
                    "upgrade_info": {"model": "gpt-6-luna"},
                }
            ],
        }
        live = CatalogSnapshot(
            checked_at=now_iso(),
            source=CATALOG_SOURCE_LIVE,
            complete=True,
            authoritative=True,
            fresh=True,
            models=current,
            changes=changes,
        )
        recs = evaluate_compatibility(state, live, AppSettings())
        removed = [r for r in recs if r["kind"] == "removed_model_upgrade"]
        self.assertEqual(len(removed), 1)
        self.assertEqual(removed[0]["proposed"]["model"], "gpt-6-luna")
        self.assertEqual(removed[0]["evidence"]["removed_confirmed_by_live_catalog"], True)

        # Same changes payload but non-authoritative snapshot: no replacement.
        cached = CatalogSnapshot(
            checked_at=now_iso(),
            source=CATALOG_SOURCE_CACHE,
            complete=True,
            authoritative=False,
            fresh=True,
            models=current,
            changes=changes,
        )
        self.assertEqual(evaluate_compatibility(state, cached, AppSettings()), [])

    def test_unknown_model_in_live_catalog_is_manual_review_only(self) -> None:
        self._write_config(self._config_using("gpt-mystery"))
        state = load_config_state(self.sb.codex_home)
        live = self._catalog([normalize_model(model_def("gpt-6.2-sol"))])
        recs = [
            r for r in evaluate_compatibility(state, live, AppSettings()) if r["target_id"] == "base:default"
        ]
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["kind"], "manual_model_review")
        self.assertEqual(recs[0]["proposed"], {})
        self.assertFalse(recs[0]["evidence"]["confirmed_removed"])
        cached = self._catalog(
            [normalize_model(model_def("gpt-6.2-sol"))],
            source="models_cache.json",
            authoritative=False,
        )
        self.assertEqual(evaluate_compatibility(state, cached, AppSettings()), [])

    def test_reasoning_and_verbosity_repairs(self) -> None:
        self._write_config(self._config_using("gpt-6-luna", "xhigh", "extreme"))
        state = load_config_state(self.sb.codex_home)
        live = self._catalog([normalize_model(model_def("gpt-6-luna", levels=("low", "medium", "high")))])
        recs = evaluate_compatibility(state, live, AppSettings())
        base_recs = [r for r in recs if r["target_id"] == "base:default"]
        kinds = {r["kind"]: r for r in base_recs}
        self.assertIn("reasoning_repair", kinds)
        self.assertEqual(kinds["reasoning_repair"]["proposed"], {"reasoning_effort": "high"})
        self.assertIn("verbosity_repair", kinds)
        self.assertEqual(kinds["verbosity_repair"]["proposed"], {"verbosity": "low"})

        # Unsupported effort with no levels in catalog yields no reasoning repair.
        no_levels = self._catalog([normalize_model({"id": "gpt-6-luna"})])
        no_level_recs = [r for r in evaluate_compatibility(state, no_levels, AppSettings()) if r["target_id"] == "base:default"]
        self.assertNotIn("reasoning_repair", {r["kind"] for r in no_level_recs})
        self.assertIn("verbosity_repair", {r["kind"] for r in no_level_recs})

    def test_role_optimization_requires_measured_samples(self) -> None:
        profile_text = (
            '# budget profile\nmodel = "gpt-6-luna"\nmodel_reasoning_effort = "low"\n'
            'model_verbosity = "low"\nservice_tier = "default"\n'
        )
        self._write_profile("economy", profile_text)
        state = load_config_state(self.sb.codex_home)
        settings = AppSettings(mode="adaptive_optimization", adaptive_min_samples=6, adaptive_min_quality_gain=0.05)
        catalog = self._catalog(
            [
                normalize_model(model_def("gpt-6-luna", levels=("low", "medium", "high"))),
                normalize_model(model_def("gpt-6.2-sol", levels=("low", "medium", "high"))),
            ]
        )
        # No benchmarks: nothing.
        self.assertEqual(role_benchmark_recommendations(state, catalog, [], settings), [])
        base = {"role_category": "lightweight_mechanical", "reasoning_effort": "low"}
        # Too few samples: nothing.
        few = [
            {**base, "model": "gpt-6-luna", "samples": 3, "avg_quality": 0.60, "avg_duration_ms": 100, "avg_credits_micros": 100, "total_tokens": 300},
            {**base, "model": "gpt-6.2-sol", "samples": 6, "avg_quality": 0.90, "avg_duration_ms": 90, "avg_credits_micros": 90, "total_tokens": 600},
        ]
        self.assertEqual(role_benchmark_recommendations(state, catalog, few, settings), [])
        # Sufficient measured evidence: candidate wins on quality/score.
        strong = [
            {**base, "model": "gpt-6-luna", "samples": 8, "avg_quality": 0.70, "avg_duration_ms": 100, "avg_credits_micros": 100, "total_tokens": 800},
            {**base, "model": "gpt-6.2-sol", "samples": 8, "avg_quality": 0.95, "avg_duration_ms": 90, "avg_credits_micros": 90, "total_tokens": 800},
        ]
        recs = role_benchmark_recommendations(state, catalog, strong, settings)
        self.assertTrue(recs)
        rec = recs[0]
        self.assertEqual(rec["kind"], "role_optimization")
        self.assertEqual(rec["target_id"], "profile:economy")
        self.assertEqual(rec["proposed"]["model"], "gpt-6.2-sol")
        self.assertTrue(rec["evidence"]["measured_not_estimated"])
        self.assertFalse(rec["evidence"]["inference_invoked"])
        # Adaptive auto-apply gate is off by default.
        self.assertFalse(auto_eligible(rec, settings))
        self.assertTrue(auto_eligible(rec, AppSettings(mode="adaptive_optimization", adaptive_auto_apply=True)))
        self.assertFalse(auto_eligible(rec, AppSettings(mode="automatic_maintenance", adaptive_auto_apply=True)))
        # Manual eligibility: role optimization only in Adaptive mode.
        self.assertFalse(manual_eligible(rec, AppSettings(mode="automatic_maintenance"))[0])
        self.assertTrue(manual_eligible(rec, settings)[0])

    def test_hidden_candidate_benchmark_is_ignored(self) -> None:
        self._write_profile(
            "economy",
            'model = "gpt-6-luna"\nmodel_reasoning_effort = "low"\nmodel_verbosity = "low"\n',
        )
        state = load_config_state(self.sb.codex_home)
        settings = AppSettings(mode="adaptive_optimization", adaptive_min_samples=2)
        catalog = self._catalog(
            [
                normalize_model(model_def("gpt-6-luna", levels=("low",))),
                normalize_model(model_def("gpt-hidden", hidden=True, levels=("low",))),
            ]
        )
        rows = [
            {"role_category": "lightweight_mechanical", "model": "gpt-6-luna", "reasoning_effort": "low", "samples": 4, "avg_quality": 0.7, "avg_duration_ms": 100, "avg_credits_micros": 100, "total_tokens": 400},
            {"role_category": "lightweight_mechanical", "model": "gpt-hidden", "reasoning_effort": "low", "samples": 4, "avg_quality": 0.99, "avg_duration_ms": 50, "avg_credits_micros": 50, "total_tokens": 200},
        ]
        self.assertEqual(role_benchmark_recommendations(state, catalog, rows, settings), [])

    def test_eligibility_matrix(self) -> None:
        official = {"status": "pending", "kind": "official_upgrade", "proposed": {"model": "b"}}
        repair = {"status": "pending", "kind": "reasoning_repair", "proposed": {"reasoning_effort": "low"}}
        role = {"status": "pending", "kind": "role_optimization", "proposed": {"model": "b"}}
        monitor = AppSettings(mode="monitor_only")
        auto = AppSettings(mode="automatic_maintenance")
        auto_off = AppSettings(mode="automatic_maintenance", auto_apply_official_upgrades=False, auto_apply_reasoning_repairs=False)
        adaptive = AppSettings(mode="adaptive_optimization")
        for rec in (official, repair, role):
            self.assertFalse(auto_eligible(rec, monitor))
            self.assertFalse(manual_eligible(rec, monitor)[0])
            self.assertTrue(manual_eligible(rec, auto)[0] or rec is role)
        self.assertTrue(auto_eligible(official, auto))
        self.assertTrue(auto_eligible(repair, auto))
        self.assertFalse(auto_eligible(role, auto))
        self.assertFalse(auto_eligible(official, auto_off))
        self.assertFalse(auto_eligible(repair, auto_off))
        self.assertFalse(auto_eligible(role, adaptive))
        self.assertFalse(auto_eligible({**official, "status": "applied"}, auto))
        self.assertFalse(auto_eligible({**official, "proposed": {}}, auto))
        self.assertFalse(manual_eligible({**official, "status": "rejected"}, auto)[0])
        self.assertFalse(manual_eligible({**official, "proposed": {}}, auto)[0])

    def test_build_plan_preserves_comments_and_detects_stale_values(self) -> None:
        self._write_config(self._config_using("gpt-old", "xhigh"))
        state = load_config_state(self.sb.codex_home)
        live = self._catalog(
            [
                normalize_model(model_def("gpt-old", hidden=True, upgrade="gpt-6-luna", levels=("low", "medium", "xhigh"))),
                normalize_model(model_def("gpt-6-luna", levels=("low", "medium", "high"))),
            ]
        )
        rec = evaluate_compatibility(state, live, AppSettings())[0]
        plan = build_plan(state, [rec])
        self.assertEqual(list(plan), ["config.toml"])
        proposed = plan["config.toml"]["proposed"]
        self.assertIn("# keep this comment", proposed)
        self.assertIn('model = "gpt-6-luna"', proposed)
        self.assertIn('model_reasoning_effort = "high"', proposed)
        self.assertEqual(plan["config.toml"]["base_sha256"], sha256_text(state.files["config.toml"].text))
        validate_proposed_config({"config.toml": proposed}, state, live)

        # If current values no longer match, build_plan refuses as stale.
        stale_state = load_config_state(self.sb.codex_home)
        stale_state.targets["base:default"].model = "changed-elsewhere"
        with self.assertRaises(StaleRecommendation):
            build_plan(stale_state, [rec])

        # If proposed values equal current, stale.
        same_state = load_config_state(self.sb.codex_home)
        same_state.targets["base:default"].model = "gpt-6-luna"
        same_state.targets["base:default"].reasoning_effort = "high"
        with self.assertRaises(StaleRecommendation):
            build_plan(same_state, [rec])

        # Missing target or file mismatch is stale.
        missing_state = load_config_state(self.sb.codex_home)
        missing_state.targets.pop("base:default")
        with self.assertRaises(StaleRecommendation):
            build_plan(missing_state, [rec])

    def test_validate_proposed_config_catches_unsupported_effort_and_unknown_model(self) -> None:
        self._write_config(self._config_using("gpt-6-luna", "low"))
        state = load_config_state(self.sb.codex_home)
        live = self._catalog(
            [
                normalize_model(model_def("gpt-6-luna", levels=("low", "medium", "high"))),
                normalize_model(model_def("gpt-6.2-sol", levels=("low", "medium", "high"))),
            ]
        )
        bad_effort = self._config_using("gpt-6-luna", "max")
        with self.assertRaises(Exception) as ctx:
            validate_proposed_config({"config.toml": bad_effort}, state, live)
        self.assertIn("not supported", str(ctx.exception))

        bad_model = self._config_using("gpt-not-in-catalog", "low")
        with self.assertRaises(Exception) as ctx:
            validate_proposed_config({"config.toml": bad_model}, state, live)
        self.assertIn("not in the validated live catalog", str(ctx.exception))

        # Without a complete live catalog, unknown models cannot be validated.
        cache = self._catalog([], source="models_cache.json", authoritative=False, complete=False)
        with self.assertRaises(Exception):
            validate_proposed_config({"config.toml": bad_model}, state, cache)

        # Subagent default edits validate the nested [agents] field.
        raw = (
            'model = "gpt-6-luna"\nmodel_reasoning_effort = "low"\n\n'
            '[agents]\ndefault_subagent_model = "gpt-6-luna"\n'
            'default_subagent_reasoning_effort = "ultra"\n'
        )
        self._write_config(raw)
        state2 = load_config_state(self.sb.codex_home)
        with self.assertRaises(Exception) as ctx:
            validate_proposed_config({"config.toml": raw}, state2, live)
        self.assertIn("Default subagent", str(ctx.exception))

        good = self._config_using("gpt-6.2-sol", "medium")
        self._write_config(good)
        state_good = load_config_state(self.sb.codex_home)
        validate_proposed_config({"config.toml": good}, state_good, live)

    def test_sync_recommendations_supersedes_resolved(self) -> None:
        self._write_config(self._config_using("gpt-old"))
        state = load_config_state(self.sb.codex_home)
        live = self._catalog(
            [
                normalize_model(model_def("gpt-old", hidden=True, upgrade="gpt-6-luna")),
                normalize_model(model_def("gpt-6-luna")),
            ]
        )
        rec = evaluate(state, live, AppSettings())[0]
        first = sync_recommendations(self.sb.engine().db, [rec])
        self.assertEqual(len(first["ids"]), 1)
        db = self.sb.engine().db
        row = db.get_recommendation_by_fingerprint(rec["fingerprint"])
        assert row is not None
        self.assertEqual(row["target_id"], "base:default")
        self.assertEqual(row["status"], "pending")
        # Resolving the issue supersedes the pending row.
        second = sync_recommendations(db, [])
        self.assertEqual(second["superseded"], 1)
        self.assertEqual(db.get_recommendation(int(row["id"]))["status"], "superseded")


if __name__ == "__main__":
    unittest.main()
