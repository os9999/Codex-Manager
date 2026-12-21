"""Shared, authoritative tooltip registry for Codex Manager.

This module is the single source of truth for user-facing tooltips. It is
consumed by every GUI page and by the coverage test
``tests/test_tooltips_coverage.py`` which verifies that every user-facing
control has a non-empty tooltip and an associated help topic.

Nothing here invokes inference, reads credentials, or contacts an external
service.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = [
    "Tooltip",
    "REGISTRY",
    "apply_tooltip",
    "apply_tooltips",
    "all_control_ids",
    "tooltip_for",
]


@dataclass(frozen=True)
class Tooltip:
    """A tooltip for one user-facing control.

    ``text`` explains purpose, interpretation and relevant consequences rather
    than merely repeating the label. ``help_topic`` links to a detailed Help
    article (see :mod:`codex_manager.help_content``).
    """

    control_id: str
    workspace: str
    control: str
    text: str
    help_topic: str | None = None


# ---------------------------------------------------------------------------
# Registry: control_id -> Tooltip
# ---------------------------------------------------------------------------
REGISTRY: dict[str, Tooltip] = {}


def _tip(
    control_id: str,
    workspace: str,
    control: str,
    text: str,
    *,
    help_topic: str | None = None,
) -> None:
    REGISTRY[control_id] = Tooltip(
        control_id=control_id,
        workspace=workspace,
        control=control,
        text=text,
        help_topic=help_topic,
    )


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------
_tip(
    "overview.mode_metric",
    "Overview",
    "Maintenance mode metric",
    "Current maintenance mode and whether the GUI and background service versions match. "
    "A version mismatch means the service needs restarting after an upgrade.",
    help_topic="maintenance-modes",
)
_tip(
    "overview.models_metric",
    "Overview",
    "Models in catalog metric",
    "Visible and total model count from the live or cached catalog, with the last-checked age.",
    help_topic="check-now",
)
_tip(
    "overview.recs_metric",
    "Overview",
    "Pending recommendations metric",
    "Number of pending recommendations and whether action is needed. Apply is disabled in Monitor Only.",
    help_topic="optimization",
)
_tip(
    "overview.allowance_metric",
    "Overview",
    "Primary allowance remaining metric",
    "Measured primary rate-limit remaining percent and the server-derived reset countdown. "
    "When ordinary usage is not allowed, allowance is exhausted and no inference runs.",
    help_topic="usage-intelligence",
)
_tip(
    "overview.service_metric",
    "Overview",
    "Maintenance service metric",
    "Service state (running/stopped), GUI vs service version match, PID and heartbeat age. "
    "Restart the service after an upgrade to run current code.",
    help_topic="service",
)
_tip(
    "overview.environment_health",
    "Overview",
    "Environment health rows",
    "Codex executable, managed configuration validity, authentication state, catalog "
    "authority, MCP servers, managed requirements, service compatibility and local "
    "database integrity — all from measured local metadata.",
    help_topic="troubleshooting",
)
_tip(
    "overview.allowance_progress",
    "Overview",
    "Allowance snapshot progress rows",
    "Measured primary and secondary rate-limit window utilization and reset countdowns "
    "from account/rateLimits/read.",
    help_topic="usage-intelligence",
)
_tip(
    "overview.recent_activity",
    "Overview",
    "Recent activity rows",
    "Latest maintenance, safety and transaction events from the local redacted activity log.",
    help_topic="activity-log",
)

# ---------------------------------------------------------------------------
# Model Catalog
# ---------------------------------------------------------------------------
_tip(
    "catalog.source_metric",
    "Model Catalog",
    "Catalog source metric",
    "Whether the catalog came from the live app-server or a cached file, and whether it is fresh.",
    help_topic="check-now",
)
_tip(
    "catalog.visible_metric",
    "Model Catalog",
    "Visible models metric",
    "Count of non-hidden models returned with includeHidden=true, out of the total returned.",
    help_topic="check-now",
)
_tip(
    "catalog.deprecated_metric",
    "Model Catalog",
    "Deprecated/hidden metric",
    "Count of hidden models, and how many carry an official upgrade path.",
    help_topic="updates-migration",
)
_tip(
    "catalog.default_metric",
    "Model Catalog",
    "Default model metric",
    "The model Codex marks as its default in the catalog, with its default reasoning effort. "
    "This may differ from your configured primary model.",
    help_topic="updates-migration",
)
_tip(
    "catalog.model_table",
    "Model Catalog",
    "Model catalog table",
    "Model ID, display name, status, default effort, supported reasoning, modalities, official "
    "upgrade and service tiers. Hover a cell for its full value; select a row for the detail pane.",
    help_topic="check-now",
)
_tip(
    "catalog.search_filter",
    "Model Catalog",
    "Catalog search and filter",
    "Search model IDs, names, descriptions and upgrades, or filter by All models / Available / "
    "Deprecated-hidden / Default only.",
    help_topic="check-now",
)

# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------
_tip(
    "profiles.base_blocks",
    "Profiles",
    "Base configuration value blocks",
    "Model, reasoning effort, verbosity and service tier read from config.toml. "
    "These are the values applied when no profile flag is passed to Codex.",
    help_topic="profiles",
)
_tip(
    "profiles.edit_base_button",
    "Profiles",
    "Edit base configuration button",
    "Open the transactional target editor for config.toml. Disabled in Monitor Only.",
    help_topic="profiles",
)
_tip(
    "profiles.profile_table",
    "Profiles",
    "Profile layers table",
    "Each profile layer's model, reasoning, verbosity, service tier, role category, file and "
    "parse status. Invalid TOML cannot be edited safely.",
    help_topic="profiles",
)
_tip(
    "profiles.edit_profile_button",
    "Profiles",
    "Edit selected profile button",
    "Open the transactional target editor for the selected profile layer. Disabled in Monitor Only.",
    help_topic="profiles",
)

# ---------------------------------------------------------------------------
# Subagents
# ---------------------------------------------------------------------------
_tip(
    "subagents.default_blocks",
    "Subagents",
    "Delegation defaults value blocks",
    "Subagents enabled, max concurrent threads, default subagent model and default reasoning "
    "effort from the [agents] table in config.toml. Agents without their own model inherit "
    "these unless overridden.",
    help_topic="subagents",
)
_tip(
    "subagents.edit_defaults_button",
    "Subagents",
    "Edit default subagent button",
    "Open the transactional target editor for the [agents] defaults. Disabled in Monitor Only.",
    help_topic="subagents",
)
_tip(
    "subagents.agent_table",
    "Subagents",
    "Custom subagents table",
    "Each custom subagent's model, reasoning, verbosity, role category, description, "
    "instruction size and file. Developer instructions are never displayed or exported.",
    help_topic="subagents",
)
_tip(
    "subagents.edit_agent_button",
    "Subagents",
    "Edit selected subagent button",
    "Open the transactional target editor for the selected subagent. Disabled in Monitor Only.",
    help_topic="subagents",
)

# ---------------------------------------------------------------------------
# Usage Intelligence
# ---------------------------------------------------------------------------
_tip(
    "usage.plan_metric",
    "Usage Intelligence",
    "Account plan metric",
    "Measured account plan type from account/read (e.g. plus).",
    help_topic="usage-intelligence",
)
_tip(
    "usage.allowed_metric",
    "Usage Intelligence",
    "Ordinary usage metric",
    "Measured ordinaryUsageAllowed from account/rateLimits/read. When false, allowance is "
    "exhausted or restricted and no inference runs automatically.",
    help_topic="usage-intelligence",
)
_tip(
    "usage.primary_metric",
    "Usage Intelligence",
    "Primary window metric",
    "Measured primary rate-lindow utilization and reset countdown from account/rateLimits/read.",
    help_topic="usage-intelligence",
)
_tip(
    "usage.lifetime_metric",
    "Usage Intelligence",
    "Lifetime tokens metric",
    "Measured lifetime token total from account/usage/read.",
    help_topic="usage-intelligence",
)
_tip(
    "usage.chart",
    "Usage Intelligence",
    "Daily token usage chart",
    "Measured daily token buckets from account/usage/read. Missing dates are not interpolated; "
    "hover a bar for its date and token count.",
    help_topic="usage-intelligence",
)
_tip(
    "usage.windows_rows",
    "Usage Intelligence",
    "Rate-limit window progress rows",
    "Measured primary/secondary window utilization with remaining percent and reset countdowns.",
    help_topic="usage-intelligence",
)
_tip(
    "usage.summary_rows",
    "Usage Intelligence",
    "Summary counters",
    "Measured peak daily tokens, current/longest streak, longest running turn and bucket peak "
    "and average from account/usage/read.",
    help_topic="usage-intelligence",
)
_tip(
    "usage.evidence",
    "Usage Intelligence",
    "Evidence & limitations card",
    "How every metric was obtained (measured vs unavailable) and what is never fabricated "
    "(per-model attribution, forecasts).",
    help_topic="usage-intelligence",
)

# ---------------------------------------------------------------------------
# Optimization
# ---------------------------------------------------------------------------
_tip(
    "optimization.mode_card",
    "Optimization",
    "Maintenance mode card",
    "Current mode and the button to change it (shown with a confirmation dialog). Monitor Only "
    "never writes configuration.",
    help_topic="maintenance-modes",
)
_tip(
    "optimization.recs_table",
    "Optimization",
    "Recommendations table",
    "ID, priority, type, target, current→proposed, risk, status and reason for each "
    "recommendation. Select a row to view its full rationale and evidence.",
    help_topic="optimization",
)
_tip(
    "optimization.status_filter",
    "Optimization",
    "Status filter",
    "Filter recommendations by pending / applied / rejected / deferred / superseded / all.",
    help_topic="optimization",
)
_tip(
    "optimization.search",
    "Optimization",
    "Recommendations search",
    "Search target, type, reason, target file or role category.",
    help_topic="optimization",
)
_tip(
    "optimization.apply_button",
    "Optimization",
    "Apply selected button",
    "Apply the selected pending recommendations transactionally: verified backup first, "
    "validated atomic writes, automatic rollback on failure. Disabled in Monitor Only or when "
    "no selected item has a validated proposal.",
    help_topic="optimization",
)
_tip(
    "optimization.reject_button",
    "Optimization",
    "Reject button",
    "Mark the selected pending recommendation(s) as rejected.",
    help_topic="optimization",
)
_tip(
    "optimization.defer_button",
    "Optimization",
    "Defer button",
    "Mark the selected pending recommendation(s) as deferred.",
    help_topic="optimization",
)
_tip(
    "optimization.reopen_button",
    "Optimization",
    "Reopen button",
    "Move the selected rejected/deferred recommendation(s) back to pending.",
    help_topic="optimization",
)
_tip(
    "optimization.detail_card",
    "Optimization",
    "Selected recommendation detail",
    "Full rationale for the highlighted item: current vs proposed values, risk level, and "
    "evidence including catalog source, checked-at time, authoritative flag and measured "
    "samples/scores where applicable.",
    help_topic="optimization",
)

# ---------------------------------------------------------------------------
# Updates & Migration
# ---------------------------------------------------------------------------
_tip(
    "updates.codex_metric",
    "Updates & Migration",
    "Installed Codex metric",
    "The detected Codex CLI version, source and path.",
    help_topic="updates-migration",
)
_tip(
    "updates.catalog_metric",
    "Updates & Migration",
    "Catalog authority metric",
    "Whether the catalog is live & authoritative, live/complete, or cached/advisory. Only an "
    "authoritative catalog confirms removals or drives automatic changes.",
    help_topic="updates-migration",
)
_tip(
    "updates.issues_metric",
    "Updates & Migration",
    "Compatibility flags metric",
    "Count of targets flagged for review (deprecated, unavailable, removed, unsupported effort "
    "or unknown).",
    help_topic="updates-migration",
)
_tip(
    "updates.actions_metric",
    "Updates & Migration",
    "Upgrade actions pending metric",
    "Count of pending migration recommendations and how many are eligible for automatic "
    "application in the current mode.",
    help_topic="updates-migration",
)
_tip(
    "updates.compat_table",
    "Updates & Migration",
    "Configuration compatibility table",
    "Every managed target checked against the catalog model list and reasoning levels, with "
    "availability status and catalog note.",
    help_topic="updates-migration",
)
_tip(
    "updates.upgrade_table",
    "Updates & Migration",
    "Official upgrade paths table",
    "Hidden/deprecated models that list an official upgrade target, with retirement date and "
    "migration note exactly as reported by Codex.",
    help_topic="updates-migration",
)
_tip(
    "updates.tx_table",
    "Updates & Migration",
    "Recent transactions table",
    "Applied configuration changes relevant to migrations; roll back from Backups & Recovery.",
    help_topic="updates-migration",
)

# ---------------------------------------------------------------------------
# Backups & Recovery
# ---------------------------------------------------------------------------
_tip(
    "recovery.metrics",
    "Backups & Recovery",
    "Backup and database metrics",
    "Verified backup count, storage size, latest backup age/status, and SQLite integrity check.",
    help_topic="backups-recovery",
)
_tip(
    "recovery.create_button",
    "Backups & Recovery",
    "Create Backup Now button",
    "Create a verified, SHA-256 integrity-protected backup of the managed Codex files.",
    help_topic="backups-recovery",
)
_tip(
    "recovery.verify_button",
    "Backups & Recovery",
    "Verify selected button",
    "Confirm the selected backup's manifest signature and every file's SHA-256 still match.",
    help_topic="backups-recovery",
)
_tip(
    "recovery.restore_button",
    "Backups & Recovery",
    "Restore selected button",
    "Restore the selected backup into the Codex configuration. A safety backup of current "
    "managed files is created first; only files recorded in the backup are restored.",
    help_topic="backups-recovery",
)
_tip(
    "recovery.backup_table",
    "Backups & Recovery",
    "Verified backups table",
    "Backup ID, creation time, file count, size, status and reason. Select a row to inspect "
    "its verified manifest.",
    help_topic="backups-recovery",
)
_tip(
    "recovery.tx_table",
    "Backups & Recovery",
    "Configuration transactions table",
    "Transaction ID, time, status, mode, file count, backup reference and reason. Select a "
    "row to view its redacted diff.",
    help_topic="backups-recovery",
)
_tip(
    "recovery.tx_verify_button",
    "Backups & Recovery",
    "Verify selected transaction button",
    "Confirm that the applied files still match the transaction's stored checksums.",
    help_topic="backups-recovery",
)
_tip(
    "recovery.rollback_button",
    "Backups & Recovery",
    "Rollback selected transaction button",
    "Roll back the selected applied transaction from its verified pre-transaction backup. "
    "Refused if any touched file changed after the transaction.",
    help_topic="backups-recovery",
)

# ---------------------------------------------------------------------------
# Activity Log
# ---------------------------------------------------------------------------
_tip(
    "activity.metrics",
    "Activity Log",
    "Activity log metrics",
    "Events stored, warnings & errors, categories and storage integrity from the local "
    "redacted activity log.",
    help_topic="activity-log",
)
_tip(
    "activity.event_table",
    "Activity Log",
    "Event table",
    "Time, level, category, title, detail and actor for every locally recorded check, "
    "recommendation, transaction, notification and service event. Secrets and PII are "
    "redacted at the storage boundary.",
    help_topic="activity-log",
)
_tip(
    "activity.level_filter",
    "Activity Log",
    "Level filter",
    "Filter events by info, warning, error or critical.",
    help_topic="activity-log",
)
_tip(
    "activity.category_filter",
    "Activity Log",
    "Category filter",
    "Filter events by their recorded category.",
    help_topic="activity-log",
)
_tip(
    "activity.search",
    "Activity Log",
    "Activity search",
    "Search event title, detail, category, actor or level.",
    help_topic="activity-log",
)
_tip(
    "activity.reload_button",
    "Activity Log",
    "Reload button",
    "Refresh the activity log from the local database.",
    help_topic="activity-log",
)
_tip(
    "activity.export_button",
    "Activity Log",
    "Export diagnostics button",
    "Export a redacted diagnostic bundle (no credentials, account identifiers, prompts or "
    "project source).",
    help_topic="diagnostics",
)
_tip(
    "activity.event_detail",
    "Activity Log",
    "Selected event detail",
    "Full redacted detail and structured fields for the selected event.",
    help_topic="activity-log",
)

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
_tip(
    "settings.mode_combo",
    "Settings",
    "Maintenance mode combo",
    "Monitor Only (never writes), Automatic Maintenance (validated low-risk repairs only) or "
    "Adaptive Optimization (plus benchmark-backed role changes when authorized).",
    help_topic="maintenance-modes",
)
_tip(
    "settings.interval_spin",
    "Settings",
    "Monitoring interval spin",
    "How often the background service runs a metadata check (5–10080 minutes).",
    help_topic="settings-reference",
)
_tip(
    "settings.freshness_spin",
    "Settings",
    "Catalog freshness limit spin",
    "How recently the catalog must have been fetched to count as fresh (5–43200 minutes).",
    help_topic="settings-reference",
)
_tip(
    "settings.auto_official",
    "Settings",
    "Official upgrades checkbox",
    "Apply confirmed-removal replacements with official mappings automatically in automatic "
    "modes, each with a verified backup and rollback.",
    help_topic="settings-reference",
)
_tip(
    "settings.auto_reasoning",
    "Settings",
    "Reasoning repairs checkbox",
    "Repair unsupported reasoning effort / verbosity automatically in automatic modes.",
    help_topic="settings-reference",
)
_tip(
    "settings.adaptive_auto",
    "Settings",
    "Role optimization checkbox",
    "Auto-apply benchmark-backed role optimization in Adaptive Optimization mode. Requires "
    "measured samples meeting the minimum and a quality/usage win.",
    help_topic="settings-reference",
)
_tip(
    "settings.min_samples_spin",
    "Settings",
    "Minimum benchmark samples spin",
    "Fewer than this many measured samples are ignored for role scoring (1–1000).",
    help_topic="settings-reference",
)
_tip(
    "settings.min_gain_spin",
    "Settings",
    "Minimum quality gain spin",
    "A candidate must improve quality by at least this (or efficiency by 0.15) to be "
    "recommended (0.0–1.0).",
    help_topic="settings-reference",
)
_tip(
    "settings.quality_spin",
    "Settings",
    "Quality priority weight spin",
    "Weight of measured quality in the role score (0–100).",
    help_topic="settings-reference",
)
_tip(
    "settings.usage_spin",
    "Settings",
    "Usage/efficiency priority weight spin",
    "Weight of measured efficiency in the role score (0–100).",
    help_topic="settings-reference",
)
_tip(
    "settings.notify_enabled",
    "Settings",
    "Enable notifications checkbox",
    "Best-effort desktop notifications via notify-send. Summaries never contain secrets or "
    "personal data.",
    help_topic="settings-reference",
)
_tip(
    "settings.notify_changes",
    "Settings",
    "Notify on changes checkbox",
    "Notify when new catalog changes or recommendations are detected.",
    help_topic="settings-reference",
)
_tip(
    "settings.notify_errors",
    "Settings",
    "Notify on errors checkbox",
    "Notify when a check is degraded or fails.",
    help_topic="settings-reference",
)
_tip(
    "settings.notify_applied",
    "Settings",
    "Notify on applied checkbox",
    "Notify when changes are applied automatically.",
    help_topic="settings-reference",
)
_tip(
    "settings.bench_enabled",
    "Settings",
    "Enable benchmark runner checkbox",
    "Gateway for the optional active benchmark runner. Still requires separate authorization "
    "before any benchmark can run.",
    help_topic="benchmarking",
)
_tip(
    "settings.bench_authorized",
    "Settings",
    "Benchmark authorization checkbox",
    "Authorize bounded benchmark inference against your existing ChatGPT allowance. The only "
    "path that can consume allowance; never retries an exhausted allowance.",
    help_topic="benchmarking",
)
_tip(
    "settings.bench_runs_spin",
    "Settings",
    "Daily run cap spin",
    "Maximum benchmark runs per day (0–100).",
    help_topic="benchmarking",
)
_tip(
    "settings.bench_tokens_spin",
    "Settings",
    "Daily token budget spin",
    "Maximum benchmark tokens per day (0–10,000,000).",
    help_topic="benchmarking",
)
_tip(
    "settings.auto_prune",
    "Settings",
    "Automatic pruning checkbox",
    "Automatically prune old backups and history during checks. Newest backups and safety "
    "backups are protected.",
    help_topic="settings-reference",
)
_tip(
    "settings.keep_count_spin",
    "Settings",
    "Keep at least (backups) spin",
    "Minimum number of backups to retain (1–10000).",
    help_topic="settings-reference",
)
_tip(
    "settings.keep_days_spin",
    "Settings",
    "Backup max age spin",
    "Maximum age in days for retained backups (1–36500).",
    help_topic="settings-reference",
)
_tip(
    "settings.usage_days_spin",
    "Settings",
    "Keep usage snapshots spin",
    "Maximum age in days for retained usage snapshots (1–36500).",
    help_topic="settings-reference",
)
_tip(
    "settings.event_days_spin",
    "Settings",
    "Keep activity events spin",
    "Maximum age in days for retained activity events (1–36500).",
    help_topic="settings-reference",
)
_tip(
    "settings.theme_combo",
    "Settings",
    "Theme combo",
    "Application appearance: system (follows the desktop), light or dark.",
    help_topic="settings-reference",
)
_tip(
    "settings.bin_override",
    "Settings",
    "Codex executable override field",
    "Optional path to the Codex CLI. Leave blank for automatic discovery.",
    help_topic="settings-reference",
)
_tip(
    "settings.save_button",
    "Settings",
    "Save settings button",
    "Save validated setting changes. Mode changes show a confirmation dialog first.",
    help_topic="settings-reference",
)
_tip(
    "settings.revert_button",
    "Settings",
    "Revert changes button",
    "Discard unsaved setting changes and reload from the database.",
    help_topic="settings-reference",
)
_tip(
    "settings.diag_button",
    "Settings",
    "Export redacted diagnostics button",
    "Export a redacted diagnostic bundle (no credentials, account identifiers, prompts or "
    "project source).",
    help_topic="diagnostics",
)

# ---------------------------------------------------------------------------
# Help & Documentation
# ---------------------------------------------------------------------------
_tip(
    "help.search",
    "Help & Documentation",
    "Help search field",
    "Search help article titles and content across all categories.",
    help_topic="getting-started",
)
_tip(
    "help.category_list",
    "Help & Documentation",
    "Help category list",
    "Browse help articles by category: Getting Started, Everyday Operation, Configuration "
    "Management, Usage Intelligence, Updates & Migration, Backups & Recovery, Activity Log, "
    "Settings Reference, Troubleshooting & FAQs.",
    help_topic="getting-started",
)
_tip(
    "help.article_view",
    "Help & Documentation",
    "Help article view",
    "The selected help article's full content, including related articles and cross-links to "
    "other topics.",
    help_topic="getting-started",
)
_tip(
    "help.pdf_button",
    "Help & Documentation",
    "Open PDF manual button",
    "Open the illustrated PDF user manual in your default PDF viewer.",
    help_topic="getting-started",
)
_tip(
    "help.html_button",
    "Help & Documentation",
    "Open HTML manual button",
    "Open the offline HTML user manual in your default browser.",
    help_topic="getting-started",
)
_tip(
    "help.f1_button",
    "Help & Documentation",
    "F1 help button",
    "Open context-sensitive help for the currently active workspace (F1).",
    help_topic="getting-started",
)


def tooltip_for(control_id: str) -> Tooltip | None:
    """Look up a tooltip by control id."""
    return REGISTRY.get(control_id)


def all_control_ids() -> list[str]:
    """Return every registered control id (used by coverage tests)."""
    return sorted(REGISTRY)


def apply_tooltip(widget: Any, control_id: str) -> bool:
    """Apply the registered tooltip to a Qt widget if one exists.

    Returns True when a tooltip was applied.
    """
    tip = tooltip_for(control_id)
    if tip is None:
        return False
    try:
        widget.setToolTip(tip.text)
        if tip.help_topic:
            widget.setProperty("helpTopic", tip.help_topic)
        return True
    except Exception:
        return False


def apply_tooltips(mapping: dict[str, Any]) -> dict[str, bool]:
    """Apply tooltips to a ``{control_id: widget}`` mapping.

    Returns ``{control_id: applied}`` for every id in the mapping.
    """
    results: dict[str, bool] = {}
    for control_id, widget in mapping.items():
        results[control_id] = apply_tooltip(widget, control_id)
    return results
