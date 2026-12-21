"""Typed application settings persisted in SQLite."""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field
from typing import Any

from .util import CodexManagerError, now_iso

MODES = ("monitor_only", "automatic_maintenance", "adaptive_optimization")
MODE_LABELS = {
    "monitor_only": "Monitor Only",
    "automatic_maintenance": "Automatic Maintenance",
    "adaptive_optimization": "Adaptive Optimization",
}
MODES_DESCRIPTION = {
    "monitor_only": "Detect changes and produce recommendations. Never modifies Codex configuration.",
    "automatic_maintenance": "Applies only validated, low-risk compatibility repairs (confirmed unavailable/removed models with official mappings and unsupported reasoning levels).",
    "adaptive_optimization": "Compatibility maintenance plus role-assignment changes, only when benchmark evidence, thresholds and explicit adaptive authorization are all satisfied.",
}
THEMES = ("system", "light", "dark")
ROLE_CATEGORIES = (
    "lightweight_mechanical",
    "research_exploration",
    "routine_implementation",
    "debugging",
    "review_verification",
    "general_primary_reasoning",
    "complex_specialist_reasoning",
)
ROLE_LABELS = {
    "lightweight_mechanical": "Lightweight mechanical work",
    "research_exploration": "Research & repository exploration",
    "routine_implementation": "Routine implementation",
    "debugging": "Debugging",
    "review_verification": "Review & verification",
    "general_primary_reasoning": "General primary reasoning",
    "complex_specialist_reasoning": "Complex specialist reasoning",
}


class SettingsError(CodexManagerError):
    pass


@dataclass
class AppSettings:
    mode: str = "monitor_only"
    monitor_interval_minutes: int = 60
    catalog_freshness_minutes: int = 1440
    notifications_enabled: bool = True
    notify_on_changes: bool = True
    notify_on_errors: bool = True
    notify_on_applied: bool = True
    theme: str = "system"
    quality_priority: int = 80
    usage_priority: int = 40
    role_map: dict[str, dict[str, str]] = field(default_factory=dict)
    auto_apply_official_upgrades: bool = True
    auto_apply_reasoning_repairs: bool = True
    adaptive_auto_apply: bool = False
    adaptive_min_samples: int = 6
    adaptive_min_quality_gain: float = 0.05
    benchmark_enabled: bool = False
    benchmark_authorized: bool = False
    benchmark_max_runs_per_day: int = 3
    benchmark_budget_tokens: int = 20000
    backup_retention_count: int = 50
    backup_retention_days: int = 90
    usage_retention_days: int = 180
    event_retention_days: int = 365
    codex_bin_override: str = ""
    auto_prune: bool = True

    def validate(self) -> "AppSettings":
        if self.mode not in MODES:
            raise SettingsError(f"Unknown maintenance mode: {self.mode!r}")
        if self.theme not in THEMES:
            raise SettingsError(f"Unknown theme: {self.theme!r}")
        if not (5 <= int(self.monitor_interval_minutes) <= 10080):
            raise SettingsError("Monitoring interval must be between 5 and 10080 minutes")
        if not (5 <= int(self.catalog_freshness_minutes) <= 43200):
            raise SettingsError("Catalog freshness limit must be between 5 and 43200 minutes")
        for name in ("quality_priority", "usage_priority"):
            value = getattr(self, name)
            if not (0 <= int(value) <= 100):
                raise SettingsError(f"{name} must be between 0 and 100")
        if not (1 <= int(self.backup_retention_count) <= 10000):
            raise SettingsError("Backup retention count must be between 1 and 10000")
        for name in ("backup_retention_days", "usage_retention_days", "event_retention_days"):
            value = int(getattr(self, name))
            if not (1 <= value <= 36500):
                raise SettingsError(f"{name} must be between 1 and 36500")
        if not (1 <= int(self.adaptive_min_samples) <= 1000):
            raise SettingsError("Adaptive minimum samples must be between 1 and 1000")
        if not (0.0 <= float(self.adaptive_min_quality_gain) <= 1.0):
            raise SettingsError("Adaptive minimum quality gain must be between 0 and 1")
        if not (0 <= int(self.benchmark_max_runs_per_day) <= 100):
            raise SettingsError("Benchmark runs per day must be between 0 and 100")
        if not (0 <= int(self.benchmark_budget_tokens) <= 10_000_000):
            raise SettingsError("Benchmark token budget must be between 0 and 10,000,000")
        if self.role_map is None:
            self.role_map = {}
        if not isinstance(self.role_map, dict):
            raise SettingsError("role_map must be an object")
        clean_map: dict[str, dict[str, str]] = {}
        for role, value in self.role_map.items():
            if role not in ROLE_CATEGORIES:
                raise SettingsError(f"Unknown role category in role_map: {role!r}")
            if not isinstance(value, dict):
                raise SettingsError(f"role_map[{role!r}] must be an object")
            model = str(value.get("model", "")).strip()
            reasoning = str(value.get("reasoning_effort", "")).strip()
            if model:
                clean_map[role] = {"model": model, "reasoning_effort": reasoning}
        self.role_map = clean_map
        self.codex_bin_override = str(self.codex_bin_override or "").strip()
        return self

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppSettings":
        known = {f.name for f in dataclasses.fields(cls)}
        filtered = {k: v for k, v in (data or {}).items() if k in known}
        settings = cls(**filtered)
        return settings.validate()


class SettingsStore:
    """Key/value settings in the application SQLite database."""

    KEY = "app_settings"

    def __init__(self, db: Any):
        self.db = db

    def load(self) -> AppSettings:
        row = self.db.get_meta(self.KEY)
        if row is None:
            settings = AppSettings()
            self.save(settings)
            return settings
        try:
            data = row if isinstance(row, dict) else json.loads(row)
            return AppSettings.from_dict(data)
        except (ValueError, TypeError, SettingsError):
            # Keep the database usable if settings were corrupted: preserve the
            # bad payload in meta and fall back to safe Monitor Only defaults.
            self.db.set_meta("app_settings_corrupt_backup", row)
            settings = AppSettings()
            self.save(settings)
            return settings

    def save(self, settings: AppSettings) -> AppSettings:
        settings.validate()
        self.db.set_meta(self.KEY, settings.to_dict())
        return settings

    def update(self, changes: dict[str, Any]) -> AppSettings:
        current = self.load().to_dict()
        current.update(changes)
        return self.save(AppSettings.from_dict(current))

    def last_mode_change(self) -> str | None:
        return now_iso() if False else None
