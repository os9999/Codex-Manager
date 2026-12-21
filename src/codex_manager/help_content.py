"""Shared, authoritative documentation source for Codex Manager.

This module is the *single source of truth* for user-facing help content. It is
consumed by:

* the integrated Help & Documentation workspace (``gui/pages/help.py``),
* the offline HTML manual (``docs/manual/index.html``),
* the illustrated PDF manual (``docs/manual/codex-manager-manual.pdf``).

Nothing in this module invokes model inference, reads credentials, or contacts
an external service.  All behaviour described here is implemented in the
application source; nothing is invented, estimated, or over-claimed.

Structure
---------
``ARTICLES``        ordered list of help articles (id, category, title, lead,
                    sections, see_also, help_topic).
``SETTINGS_REFERENCE`` every user-configurable setting: purpose, default,
                    permitted range, units, dependencies, consequences and
                    recommended usage.
``COVERAGE_MATRIX``   every user-facing control -> explanation + help topic.
``OPTIMIZATION_FORMULA`` the measured role-optimization scoring formula and
                    threshold semantics, in the application's own terms.
``DISTINCTIONS``      commonly confused concept pairs, explained precisely.
``article_by_id``     look up an article by id.
``articles_by_category`` list articles grouped by category.
``all_help_topics``     every help topic id (used for coverage testing).
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "ARTICLES",
    "SETTINGS_REFERENCE",
    "COVERAGE_MATRIX",
    "OPTIMIZATION_FORMULA",
    "DISTINCTIONS",
    "article_by_id",
    "articles_by_category",
    "all_help_topics",
]


def _article(
    *,
    id: str,
    category: str,
    title: str,
    lead: str,
    sections: list[tuple[str, list[str]]],
    see_also: list[str] | None = None,
    help_topic: str | None = None,
) -> dict[str, Any]:
    return {
        "id": id,
        "category": category,
        "title": title,
        "lead": lead,
        "sections": sections,
        "see_also": see_also or [],
        "help_topic": help_topic or id,
    }


# ---------------------------------------------------------------------------
# Articles
# ---------------------------------------------------------------------------
ARTICLES: list[dict[str, Any]] = [
    _article(
        id="getting-started",
        category="Getting Started",
        title="Getting Started with Codex Manager",
        lead=(
            "Codex Manager is a native Ubuntu desktop application that monitors "
            "and maintains your local Codex (ChatGPT desktop CLI) environment. "
            "It queries Codex through its native App Server protocol, never runs "
            "model inference unless you explicitly authorize optional benchmarking, "
            "and never modifies Codex configuration in Monitor Only mode."
        ),
        sections=[
            (
                "What Codex Manager does",
                [
                    "Queries the native Codex app-server (``codex app-server --listen "
                    "stdio://``) for the model catalog, rate limits, usage, account "
                    "metadata, MCP server status and configuration requirements. "
                    "These are read-only metadata calls; they consume no model tokens.",
                    "Evaluates your ``config.toml``, profile layers and subagent "
                    "overlays against the live, authoritative model catalog and "
                    "produces evidence-backed recommendations (official upgrades, "
                    "confirmed removals, reasoning-effort and verbosity repairs).",
                    "Applies changes only through verified, transactional backups "
                    "with automatic rollback on any failure. Monitor Only never "
                    "writes configuration.",
                    "Provides eleven workspaces: Overview, Model Catalog, Profiles, "
                    "Subagents, Usage Intelligence, Optimization, Updates & Migration, "
                    "Backups & Recovery, Activity Log, Settings and Help & Documentation.",
                ],
            ),
            (
                "First launch",
                [
                    "Install Codex Manager (see :help:`installation`) and open it from "
                    "your application launcher or with ``codex-manager gui``.",
                    "The first run creates a verified baseline backup of your managed "
                    "Codex files without changing anything, then opens the Overview "
                    "workspace.",
                    "Run Check Now to query Codex's native metadata and populate the "
                    "catalog, rate limits and usage views.",
                    "Review any recommendations in the Optimization workspace before "
                    "switching out of Monitor Only.",
                ],
            ),
        ],
        see_also=["installation", "maintenance-modes", "check-now"],
        help_topic="getting-started",
    ),
    _article(
        id="installation",
        category="Getting Started",
        title="Installation",
        lead=(
            "Codex Manager installs for the current user without ``sudo``. It never "
            "touches ``~/.codex``, the Codex executable, credentials or unrelated "
            "projects."
        ),
        sections=[
            (
                "Install from the Debian package",
                [
                    "Build the package: ``./scripts/build_deb.sh`` produces "
                    "``dist/codex-manager_<version>_all.deb``.",
                    "Install for the current user: "
                    "``./scripts/install_user_local.sh --deb dist/codex-manager_<version>_all.deb``.",
                    "The installer extracts application code under "
                    "``~/.local/share/codex-manager-app``, creates a dedicated, "
                    "user-local Python runtime with PySide6 (so the app does not "
                    "depend on a development virtualenv), installs launchers to "
                    "``~/.local/bin``, user systemd units to "
                    "``~/.config/systemd/user``, and a desktop entry to "
                    "``~/.local/share/applications``.",
                ],
            ),
            (
                "Launch and verify",
                [
                    "Open the app: ``codex-manager gui`` or click the Codex Manager "
                    "icon in your application launcher.",
                    "Check the service: ``codex-manager status`` shows mode, catalog, "
                    "service state and database integrity.",
                    "Run a metadata check: ``codex-manager check-now --json``.",
                ],
            ),
            (
                "Uninstall",
                [
                    "``./scripts/uninstall_user_local.sh`` removes only Codex "
                    "Manager's own launchers, units, desktop entry and code. "
                    "Application data (settings, history, verified backups) under "
                    "``~/.local/share/codex-manager`` is preserved unless you pass "
                    "``--purge-data``.",
                ],
            ),
        ],
        see_also=["settings-reference", "service"],
        help_topic="installation",
    ),
    _article(
        id="check-now",
        category="Everyday Operation",
        title="Check Now",
        lead=(
            "Check Now is the one-off metadata pass that queries Codex's native "
            "app-server, evaluates the configuration against policy, records "
            "recommendations and, in automatic modes, applies validated changes."
        ),
        sections=[
            (
                "What it does",
                [
                    "Starts a short-lived ``codex app-server`` over stdio with your "
                    "existing ChatGPT authentication (no credentials are read or "
                    "copied).",
                    "Calls read-only methods: ``model/list`` (with pagination and "
                    "includeHidden), ``account/rateLimits/read``, "
                    "``account/usage/read``, ``account/read``, "
                    "``configRequirements/read`` and ``mcpServerStatus/list``.",
                    "Compares the live catalog against the previous authoritative "
                    "catalog to confirm model removals only; cached or incomplete "
                    "catalogs never trigger removal or replacement.",
                    "Records a service run, usage snapshot and any recommendations "
                    "in the local SQLite database.",
                ],
            ),
            (
                "Run it",
                [
                    "Desktop: open any workspace and click Check Now in the top bar, "
                    "or press F1 for help.",
                    "Command line: ``codex-manager check-now --json``.",
                    "A check takes a few seconds and never invokes model inference.",
                ],
            ),
        ],
        see_also=["maintenance-modes", "optimization"],
        help_topic="check-now",
    ),
    _article(
        id="maintenance-modes",
        category="Everyday Operation",
        title="Maintenance Modes",
        lead=(
            "Codex Manager has three modes that control how much authority checks "
            "have. The default is Monitor Only, which never modifies configuration."
        ),
        sections=[
            (
                "Monitor Only (default)",
                [
                    "Detects changes and produces recommendations only.",
                    "Never modifies ``config.toml``, profiles, subagents or "
                    "``AGENTS.md``.",
                    "Apply is disabled in the Optimization workspace.",
                    "Use this mode while you are learning the tool or until you have "
                    "reviewed its recommendations.",
                ],
            ),
            (
                "Automatic Maintenance",
                [
                    "Applies only validated, low-risk compatibility repairs: "
                    "confirmed-removal model replacements with official mappings, "
                    "and unsupported reasoning-effort / verbosity repairs.",
                    "Each change creates a verified backup first and is applied "
                    "atomically with automatic rollback on failure.",
                    "Role optimization (benchmark-backed changes) is not applied.",
                ],
            ),
            (
                "Adaptive Optimization",
                [
                    "Includes Automatic Maintenance repairs plus benchmark-backed "
                    "role-assignment changes.",
                    "Role changes apply only when adaptive auto-apply is enabled, "
                    "measured samples meet the minimum, and the quality/usage "
                    "thresholds are satisfied.",
                    "Active benchmarking remains disabled unless separately enabled "
                    "and authorized; it is never triggered automatically.",
                ],
            ),
            (
                "Switching modes",
                [
                    "Change mode in the Settings or Optimization workspace. "
                    "Switching away from Monitor Only shows a confirmation dialog.",
                    "Changes are logged as settings events.",
                ],
            ),
        ],
        see_also=["optimization", "benchmarking"],
        help_topic="maintenance-modes",
    ),
    _article(
        id="optimization",
        category="Everyday Operation",
        title="Optimization",
        lead=(
            "The Optimization workspace lists evidence-backed recommendations and "
            "lets you apply them transactionally. Monitor Only never edits "
            "configuration; Apply is disabled there."
        ),
        sections=[
            (
                "Recommendation kinds",
                [
                    "Official model upgrade — a hidden/deprecated model with an "
                    "official upgrade target present in the live catalog.",
                    "Removed model upgrade — a confirmed-removed model with an "
                    "official upgrade target.",
                    "Reasoning effort repair — an assigned reasoning effort not "
                    "supported by the model, repaired to the nearest supported level.",
                    "Verbosity repair — an invalid verbosity reset to ``low``.",
                    "Role optimization — a measured, benchmark-backed reassignment "
                    "for a role category (Adaptive Optimization only).",
                    "Manual model review — a model not in the live catalog with no "
                    "validated replacement; no change is proposed automatically.",
                ],
            ),
            (
                "Applying a recommendation",
                [
                    "Select one or more pending recommendations in the table.",
                    "Click Apply selected. A verified backup is created first, files "
                    "are validated before and after atomic writes, and any failure "
                    "triggers automatic rollback.",
                    "Apply is disabled in Monitor Only and for items with no "
                    "validated proposal.",
                ],
            ),
            (
                "Reviewing a recommendation",
                [
                    "Select a row to see its full rationale: current vs proposed "
                    "values, risk level, and the evidence stored with it (catalog "
                    "source, checked-at timestamp, authoritative flag, measured "
                    "samples and scores where applicable).",
                    "Recommendations are re-evaluated on every Check Now; stale "
                    "items are superseded safely and never applied against outdated "
                    "configuration.",
                ],
            ),
        ],
        see_also=["maintenance-modes", "settings-reference"],
        help_topic="optimization",
    ),
    _article(
        id="profiles",
        category="Configuration Management",
        title="Profiles",
        lead=(
            "Profiles are reusable layer files (``<name>.config.toml``) applied on "
            "top of the base configuration when you pass ``--profile <name>`` to "
            "Codex. Codex Manager lets you view and edit them transactionally."
        ),
        sections=[
            (
                "What is shown",
                [
                    "The base configuration (``config.toml`` top-level model, "
                    "reasoning effort, verbosity, service tier).",
                    "Each profile layer with its model, reasoning effort, verbosity, "
                    "service tier, role category and file.",
                    "Parse status: invalid TOML cannot be edited safely and is "
                    "flagged Invalid.",
                ],
            ),
            (
                "Editing",
                [
                    "Double-click a profile row, or select it and click Edit, to "
                    "open the target editor.",
                    "Edits are validated against the live catalog, create a "
                    "verified backup, and are applied atomically with rollback on "
                    "failure.",
                    "Comments, formatting and unknown TOML fields outside the "
                    "edited value are preserved byte-for-byte.",
                ],
            ),
        ],
        see_also=["subagents", "settings-reference"],
        help_topic="profiles",
    ),
    _article(
        id="subagents",
        category="Configuration Management",
        title="Subagents",
        lead=(
            "Subagents are custom role workers defined in ``agents/<name>.toml``. "
            "Codex Manager shows their model, reasoning effort, verbosity, role "
            "category, description, instruction size and file, and lets you edit "
            "them transactionally."
        ),
        sections=[
            (
                "Defaults",
                [
                    "The ``[agents]`` table in ``config.toml`` governs subagent "
                    "enablement, max concurrent threads and the default subagent "
                    "model / reasoning effort.",
                    "Custom agents without their own model inherit the base model "
                    "unless the ``[agents]`` defaults override them.",
                ],
            ),
            (
                "Editing",
                [
                    "Double-click a subagent row, or select it and click Edit.",
                    "The developer instructions are never displayed or exported; "
                    "only their size and configuration metadata are shown.",
                    "Edits follow the same verified backup + atomic apply + "
                    "rollback path as all other changes.",
                ],
            ),
        ],
        see_also=["profiles", "settings-reference"],
        help_topic="subagents",
    ),
    _article(
        id="usage-intelligence",
        category="Usage Intelligence",
        title="Usage Intelligence",
        lead=(
            "Usage Intelligence shows measured allowance windows and token usage "
            "reported by Codex. All figures are measured from "
            "``account/rateLimits/read`` and ``account/usage/read``; per-model "
            "attribution is not provided by the protocol and is never estimated or "
            "fabricated."
        ),
        sections=[
            (
                "Rate-limit windows",
                [
                    "Primary and secondary rolling windows show used percent, "
                    "remaining percent, window duration and the server-reported "
                    "reset time, converted to a local countdown.",
                    "Utilization is measured directly; the countdown is derived "
                    "from the server ``resetsAt`` timestamp and the local clock.",
                ],
            ),
            (
                "Token usage",
                [
                    "Lifetime tokens, peak daily tokens, longest running turn and "
                    "streak counters come from ``account/usage/read``.",
                    "Daily token buckets are charted; missing dates are not "
                    "interpolated.",
                    "Per-model attribution, spend forecasts and future allowance "
                    "projections are unavailable and are never fabricated.",
                ],
            ),
            (
                "Allowance exhaustion",
                [
                    "When the server reports ``ordinaryUsageAllowed: false``, "
                    "ordinary inference is exhausted or restricted. Codex Manager "
                    "never retries exhausted allowance and never runs inference "
                    "automatically.",
                    "Do not authorize optional benchmarking while allowance is "
                    "exhausted.",
                ],
            ),
        ],
        see_also=["settings-reference", "benchmarking"],
        help_topic="usage-intelligence",
    ),
    _article(
        id="updates-migration",
        category="Updates & Migration",
        title="Updates & Migration",
        lead=(
            "Updates & Migration checks every managed target against the live "
            "catalog and shows official upgrade paths reported by Codex. Migration "
            "notes are shown exactly as Codex provides them; they are never "
            "generated or embellished."
        ),
        sections=[
            (
                "Compatibility table",
                [
                    "Each target (base config, profile, subagent default, agent) "
                    "is shown with its model, reasoning effort, availability "
                    "(available / deprecated / hidden / unknown / unavailable / "
                    "removed) and a catalog note.",
                    "Availability reflects the live catalog only; cached data never "
                    "confirms removal.",
                ],
            ),
            (
                "Official upgrade paths",
                [
                    "Hidden/deprecated models that list an official upgrade target "
                    "are listed with the upgrade target, retirement date and any "
                    "migration note from Codex.",
                    "An automatic upgrade is proposed only when both the deprecated "
                    "model and its target are present in the live authoritative "
                    "catalog.",
                ],
            ),
            (
                "What this is not",
                [
                    "Codex Manager does not download or install Codex binaries. It "
                    "monitors catalog metadata and reports the Codex version you "
                    "have installed.",
                    "It does not perform software updates of Codex itself.",
                ],
            ),
        ],
        see_also=["optimization", "catalog"],
        help_topic="updates-migration",
    ),
    _article(
        id="backups-recovery",
        category="Backups & Recovery",
        title="Backups & Recovery",
        lead=(
            "Every applied change creates a verified, SHA-256 integrity-protected "
            "backup of the managed Codex files it touches. You can inspect, verify, "
            "restore and roll back from this workspace."
        ),
        sections=[
            (
                "What is backed up",
                [
                    "Only managed text files: ``config.toml``, profile layers "
                    "(``*.config.toml``), custom agents (``agents/*.toml``) and "
                    "``AGENTS.md``.",
                    "Credential stores (``auth.json``, ``credentials.json``), "
                    "prompts, project source and unrelated files are never copied.",
                    "Backups are private copies; backups of symlinked files are "
                    "refused.",
                ],
            ),
            (
                "Verify and restore",
                [
                    "Verify a backup to confirm its manifest signature and every "
                    "file's SHA-256 still match.",
                    "Restore creates a safety backup of the current managed files "
                    "first, then restores only the files recorded in the chosen "
                    "backup.",
                ],
            ),
            (
                "Rollback",
                [
                    "Every applied transaction has a redacted diff and can be "
                    "rolled back from its verified backup.",
                    "Rollback is refused if any touched file changed after the "
                    "transaction, protecting manual edits.",
                    "A failed transaction is rolled back automatically.",
                ],
            ),
        ],
        see_also=["settings-reference", "optimization"],
        help_topic="backups-recovery",
    ),
    _article(
        id="activity-log",
        category="Activity Log",
        title="Activity Log",
        lead=(
            "The Activity Log records every check, recommendation, transaction, "
            "notification and service event locally, with secrets and PII redacted "
            "at the storage boundary."
        ),
        sections=[
            (
                "What is recorded",
                [
                    "Check runs (status, catalog source, errors, duration).",
                    "Recommendations created, applied, rejected, deferred or "
                    "superseded.",
                    "Transactions applied or rolled back, with backup references.",
                    "Backups created, verified, restored or pruned.",
                    "Service start/stop and heartbeat events.",
                    "Settings changes and maintenance-mode switches.",
                ],
            ),
            (
                "Filtering and detail",
                [
                    "Filter by level (info, warning, error, critical), category and "
                    "search text.",
                    "Select a row to inspect the full redacted detail and structured "
                    "fields.",
                    "Workspace refresh failures are recorded here too, so a blank "
                    "workspace always has an explanation in the log.",
                ],
            ),
        ],
        see_also=["settings-reference", "backups-recovery"],
        help_topic="activity-log",
    ),
    _article(
        id="diagnostics",
        category="Everyday Operation",
        title="Redacted Diagnostics",
        lead=(
            "Export a redacted diagnostic bundle for support or troubleshooting. It "
            "contains no credentials, account identifiers, prompts or project "
            "source code."
        ),
        sections=[
            (
                "Contents",
                [
                    "Application version, schema version and database integrity.",
                    "Redacted settings (no secrets).",
                    "Installation summary (version, source, path — no secrets).",
                    "Configuration structure (file parse state, not file contents "
                    "containing secrets).",
                    "Catalog summary (source, counts, changes — model IDs only, "
                    "no credentials).",
                    "Usage snapshot (measured totals only).",
                    "MCP server names/status/tool counts only.",
                    "Redacted recommendations, transactions, backups and events.",
                ],
            ),
            (
                "Export",
                [
                    "Desktop: Settings workspace → Export redacted diagnostics, or "
                    "Activity Log → Export diagnostics.",
                    "Command line: ``codex-manager diagnostics ~/diagnostics.json``.",
                ],
            ),
        ],
        see_also=["activity-log", "settings-reference"],
        help_topic="diagnostics",
    ),
    _article(
        id="settings-reference",
        category="Settings Reference",
        title="Settings Reference",
        lead=(
            "Every user-configurable setting, its purpose, default, permitted "
            "range, units, dependencies, practical consequences and recommended "
            "usage. Settings live in the application SQLite database, not in "
            "Codex's config."
        ),
        sections=[
            (
                "Maintenance & schedule",
                [
                    "**Maintenance mode** — ``monitor_only`` | "
                    "``automatic_maintenance`` | ``adaptive_optimization``. "
                    "Default ``monitor_only``. Controls whether checks may modify "
                    "configuration. Never switch away from Monitor Only until you "
                    "have reviewed recommendations.",
                    "**Monitoring interval** — 5 to 10080 minutes, default 60, "
                    "minutes. How often the background service runs a metadata "
                    "check. Shorter intervals detect changes sooner but query "
                    "metadata more frequently.",
                    "**Catalog freshness limit** — 5 to 43200 minutes, default "
                    "1440 (24 hours), minutes. How recently the catalog must have "
                    "been fetched to count as fresh. Automatic changes require a "
                    "complete, fresh, live, authoritative catalog.",
                ],
            ),
            (
                "Automatic maintenance policy",
                [
                    "**Apply validated official upgrades automatically** — default "
                    "on. In Automatic Maintenance or Adaptive Optimization, "
                    "confirmed-removal replacements with official mappings may be "
                    "applied without asking.",
                    "**Repair unsupported reasoning effort / verbosity automatically** — "
                    "default on. Invalid reasoning levels or verbosity values are "
                    "repaired to the nearest supported / ``low`` value.",
                    "**Auto-apply benchmark-backed role optimization** — default "
                    "off. Requires Adaptive Optimization mode, adaptive auto-apply, "
                    "measured samples at the minimum and a quality/usage win.",
                    "**Minimum benchmark samples** — 1 to 1000, default 6. Fewer "
                    "samples are ignored for role scoring.",
                    "**Minimum quality gain** — 0.0 to 1.0, default 0.05. A "
                    "candidate must improve quality by at least this (or improve "
                    "efficiency by 0.15) to be recommended.",
                    "**Quality priority weight** — 0 to 100, default 80. Weight of "
                    "measured quality in the role score.",
                    "**Usage/efficiency priority weight** — 0 to 100, default 40. "
                    "Weight of measured efficiency in the role score.",
                ],
            ),
            (
                "Desktop notifications",
                [
                    "**Enable desktop notifications** — default on. Best-effort "
                    "via ``notify-send``; summaries never contain secrets or "
                    "personal data.",
                    "**Notify when new catalog changes or recommendations are "
                    "detected** — default on.",
                    "**Notify when a check is degraded or fails** — default on.",
                    "**Notify when changes are applied automatically** — default on.",
                ],
            ),
            (
                "Active benchmarking (optional, disabled by default)",
                [
                    "**Enable active benchmark runner** — default off. Still "
                    "requires separate authorization.",
                    "**I authorize bounded benchmark inference against my ChatGPT "
                    "allowance** — default off. Required before any benchmark can "
                    "run.",
                    "**Daily run cap** — 0 to 100, default 3 runs/day.",
                    "**Daily token budget** — 0 to 10,000,000 tokens, default "
                    "20,000 tokens/day.",
                    "Benchmarking uses the existing Codex login through "
                    "``codex exec --ephemeral --ignore-user-config --sandbox "
                    "read-only`` in a temporary directory. It is disabled by "
                    "default, never triggered by Check Now, maintenance, startup or "
                    "tests, and never retries an exhausted allowance.",
                ],
            ),
            (
                "Storage & retention",
                [
                    "**Automatically prune old backups and history** — default on. "
                    "The newest backups and safety backups are protected.",
                    "**Keep at least** — 1 to 10000 backups, default 50.",
                    "**Backup max age** — 1 to 36500 days, default 90.",
                    "**Keep usage snapshots** — 1 to 36500 days, default 180.",
                    "**Keep activity events** — 1 to 36500 days, default 365.",
                ],
            ),
            (
                "Appearance & Codex executable",
                [
                    "**Theme** — ``system`` | ``light`` | ``dark``, default "
                    "``system``. Follows the desktop when set to system.",
                    "**Codex executable override** — optional path to a Codex CLI. "
                    "Leave blank for automatic discovery.",
                ],
            ),
        ],
        see_also=["maintenance-modes", "optimization", "benchmarking"],
        help_topic="settings-reference",
    ),
    _article(
        id="benchmarking",
        category="Usage Intelligence",
        title="Optional Active Benchmarking",
        lead=(
            "Active benchmarking is disabled by default. It is the only code path "
            "that can consume your ChatGPT allowance, and it runs only when you "
            "explicitly enable and authorize it and then invoke it manually."
        ),
        sections=[
            (
                "Guardrails",
                [
                    "Requires both ``benchmark_enabled`` and "
                    "``benchmark_authorized`` in Settings.",
                    "Daily run cap and daily token budget are enforced before and "
                    "after every call.",
                    "Runs ``codex exec --ephemeral --ignore-user-config --sandbox "
                    "read-only`` against tiny deterministic local cases in a "
                    "temporary directory with no user config and no persisted "
                    "session.",
                    "Never triggered by Check Now, the maintenance service, "
                    "startup or tests.",
                    "If ordinary usage is not allowed (allowance exhausted), do not "
                    "authorize or run benchmarks; the allowance is not retried.",
                ],
            ),
            (
                "What is measured",
                [
                    "Completion, verification against a case regex, duration and "
                    "token count where reported by Codex.",
                    "Results are stored as measured samples used by Adaptive "
                    "Optimization role scoring. Zero runs means role optimization "
                    "has no measured evidence.",
                ],
            ),
        ],
        see_also=["usage-intelligence", "settings-reference"],
        help_topic="benchmarking",
    ),
    _article(
        id="troubleshooting",
        category="Troubleshooting & FAQs",
        title="Troubleshooting & FAQs",
        lead="Common questions and how to resolve them.",
        sections=[
            (
                "Why are no recommendations shown?",
                [
                    "Run Check Now first. Recommendations require a live catalog "
                    "and a parsed configuration. In Monitor Only, recommendations "
                    "are recorded but Apply is disabled.",
                ],
            ),
            (
                "Why is a model shown as unknown/unavailable?",
                [
                    "A model is reported as confirmed removed only when a complete, "
                    "authoritative live catalog omits a model that was present in "
                    "the previous authoritative catalog. Cached or incomplete "
                    "catalogs never confirm removal; an unconfirmed absence yields "
                    "a manual review with no automatic replacement.",
                ],
            ),
            (
                "Why did Apply do nothing?",
                [
                    "Apply is disabled in Monitor Only, and for recommendations "
                    "with no validated proposal. Switch mode or review the item "
                    "manually.",
                ],
            ),
            (
                "Why is the service not running?",
                [
                    "Enable and start the user units: ``systemctl --user enable "
                    "--now codex-manager.service codex-manager.timer``. The service "
                    "is user-level and never requires root.",
                ],
            ),
            (
                "Can this damage my Codex configuration?",
                [
                    "No. Monitor Only never writes. Every other change is validated "
                    "before and after atomic writes, preceded by a verified backup, "
                    "and rolled back automatically on failure. Credentials are "
                    "never read or stored.",
                ],
            ),
        ],
        see_also=["activity-log", "backups-recovery"],
        help_topic="troubleshooting",
    ),
    _article(
        id="glossary",
        category="Troubleshooting & FAQs",
        title="Technical Glossary",
        lead="Terms used throughout Codex Manager, in the application's own terms.",
        sections=[
            (
                "Catalog",
                [
                    "The list of models returned by Codex's ``model/list`` app-server "
                    "method, including hidden models when ``includeHidden=true`` is "
                    "requested.",
                ],
            ),
            (
                "Authoritative catalog",
                [
                    "A complete, non-empty, live catalog fetched from app-server "
                    "with successful pagination. Only an authoritative catalog can "
                    "confirm model removals or drive automatic changes.",
                ],
            ),
            (
                "Confirmed removal",
                [
                    "A model present in a previous authoritative catalog but absent "
                    "from the current complete live catalog. Never inferred from "
                    "cached or incomplete data.",
                ],
            ),
            (
                "Transaction",
                [
                    "The only path by which Codex Manager modifies user files: "
                    "validate, back up, write atomically, re-validate, roll back on "
                    "failure.",
                ],
            ),
            (
                "Fingerprint",
                [
                    "A hash of a recommendation's kind, target and current/proposed "
                    "values, used to detect and supersede stale items.",
                ],
            ),
        ],
        see_also=["settings-reference", "troubleshooting"],
        help_topic="glossary",
    ),
    _article(
        id="service",
        category="Everyday Operation",
        title="Background Service and Timer",
        lead=(
            "Codex Manager includes an optional user-level systemd service and "
            "timer for scheduled background metadata checks. Neither requires root "
            "and neither opens a network listener."
        ),
        sections=[
            (
                "Operation",
                [
                    "The service holds a single-instance lock, evaluates "
                    "maintenance on the configured interval and on timer wake-ups, "
                    "and sends best-effort desktop notifications.",
                    "The timer wakes the service; if the daemon is not running, the "
                    "trigger performs a bounded one-shot check.",
                    "The service never calls model inference.",
                ],
            ),
            (
                "Version compatibility",
                [
                    "The Overview workspace reports the GUI version, service "
                    "version and whether they match. After an upgrade, restart the "
                    "service so it runs the current code.",
                ],
            ),
        ],
        see_also=["installation", "settings-reference"],
        help_topic="service",
    ),
]


# ---------------------------------------------------------------------------
# Settings reference (structured, used by the manuals and Help workspace)
# ---------------------------------------------------------------------------
# (name, purpose, default, permitted range, units, dependencies, consequences,
#  recommended usage)
SETTINGS_REFERENCE: list[dict[str, Any]] = [
    {
        "id": "mode",
        "title": "Maintenance mode",
        "section": "Maintenance & schedule",
        "purpose": "Controls whether checks may modify Codex configuration.",
        "default": "monitor_only",
        "values": "monitor_only | automatic_maintenance | adaptive_optimization",
        "dependencies": "Automatic changes require a complete, fresh, live, authoritative catalog.",
        "consequences": (
            "Monitor Only: detect and recommend only, never write. "
            "Automatic Maintenance: apply validated low-risk compatibility repairs. "
            "Adaptive Optimization: plus benchmark-backed role changes when authorized."
        ),
        "recommended": "Keep Monitor Only until you have reviewed recommendations.",
    },
    {
        "id": "monitor_interval_minutes",
        "title": "Monitoring interval",
        "section": "Maintenance & schedule",
        "purpose": "How often the background service runs a metadata check.",
        "default": 60,
        "range": "5–10080 minutes",
        "units": "minutes",
        "consequences": "Shorter intervals detect changes sooner but query Codex metadata more frequently.",
        "recommended": "60 minutes is suitable for most users.",
    },
    {
        "id": "catalog_freshness_minutes",
        "title": "Catalog freshness limit",
        "section": "Maintenance & schedule",
        "purpose": "How recently the catalog must have been fetched to count as fresh.",
        "default": 1440,
        "range": "5–43200 minutes",
        "units": "minutes",
        "dependencies": "Automatic changes require a fresh catalog.",
        "consequences": "A stale catalog blocks automatic changes but not recommendations.",
        "recommended": "1440 minutes (24 hours).",
    },
    {
        "id": "auto_apply_official_upgrades",
        "title": "Apply validated official upgrades automatically",
        "section": "Automatic maintenance policy",
        "purpose": "Allow automatic confirmed-removal replacements with official mappings.",
        "default": True,
        "values": "on / off",
        "dependencies": "Requires Automatic Maintenance or Adaptive Optimization mode and a fresh authoritative catalog.",
        "consequences": "Changes are applied with a verified backup and automatic rollback on failure.",
        "recommended": "On once you trust the catalog source.",
    },
    {
        "id": "auto_apply_reasoning_repairs",
        "title": "Repair unsupported reasoning effort / verbosity automatically",
        "section": "Automatic maintenance policy",
        "purpose": "Allow automatic repair of invalid reasoning levels and verbosity values.",
        "default": True,
        "values": "on / off",
        "consequences": "Repairs use the nearest supported level or ``low`` verbosity, with a verified backup and rollback.",
        "recommended": "On.",
    },
    {
        "id": "adaptive_auto_apply",
        "title": "Auto-apply benchmark-backed role optimization",
        "section": "Automatic maintenance policy",
        "purpose": "Allow automatic role-assignment changes based on measured benchmarks.",
        "default": False,
        "values": "on / off",
        "dependencies": "Requires Adaptive Optimization mode, adaptive_min_samples, adaptive_min_quality_gain and measured evidence.",
        "consequences": "Only applied when quality/efficiency thresholds are met; never automatic unless authorized.",
        "recommended": "Off until you have measured evidence and have reviewed the scoring formula.",
    },
    {
        "id": "adaptive_min_samples",
        "title": "Minimum benchmark samples",
        "section": "Automatic maintenance policy",
        "purpose": "Fewer samples are ignored for role scoring.",
        "default": 6,
        "range": "1–1000",
        "units": "samples",
        "recommended": "6.",
    },
    {
        "id": "adaptive_min_quality_gain",
        "title": "Minimum quality gain",
        "section": "Automatic maintenance policy",
        "purpose": "A candidate must improve quality by at least this (or improve efficiency by 0.15) to be recommended.",
        "default": 0.05,
        "range": "0.0–1.0",
        "units": "quality points",
        "recommended": "0.05.",
    },
    {
        "id": "quality_priority",
        "title": "Quality priority weight",
        "section": "Automatic maintenance policy",
        "purpose": "Weight of measured quality in the role score.",
        "default": 80,
        "range": "0–100",
        "recommended": "80.",
    },
    {
        "id": "usage_priority",
        "title": "Usage/efficiency priority weight",
        "section": "Automatic maintenance policy",
        "purpose": "Weight of measured efficiency in the role score.",
        "default": 40,
        "range": "0–100",
        "recommended": "40.",
    },
    {
        "id": "notifications_enabled",
        "title": "Enable desktop notifications",
        "section": "Desktop notifications",
        "purpose": "Send best-effort notifications via notify-send.",
        "default": True,
        "values": "on / off",
        "consequences": "Summaries never contain secrets or personal data.",
        "recommended": "On.",
    },
    {
        "id": "notify_on_changes",
        "title": "Notify when new catalog changes or recommendations are detected",
        "purpose": 'Alert the user when a check finds new catalog changes or pending recommendations.',
        "section": "Desktop notifications",
        "purpose": "Alert the user when a check finds new catalog changes or pending recommendations.",
        "default": True,
        "values": "on / off",
        "recommended": "On.",
    },
    {
        "id": "notify_on_errors",
        "title": "Notify when a check is degraded or fails",
        "purpose": 'Alert the user when a metadata check finishes degraded or errors.',
        "section": "Desktop notifications",
        "purpose": "Alert the user when a metadata check finishes degraded or errors.",
        "default": True,
        "values": "on / off",
        "recommended": "On.",
    },
    {
        "id": "notify_on_applied",
        "title": "Notify when changes are applied automatically",
        "purpose": 'Alert the user when an automatic transaction applies configuration changes.',
        "section": "Desktop notifications",
        "purpose": "Alert the user when an automatic transaction applies configuration changes.",
        "default": True,
        "values": "on / off",
        "recommended": "On.",
    },
    {
        "id": "benchmark_enabled",
        "title": "Enable active benchmark runner",
        "purpose": 'Gateway for the optional active benchmark runner; still requires separate authorization.',
        "section": "Active benchmarking",
        "default": False,
        "values": "on / off",
        "dependencies": "Still requires ``benchmark_authorized`` before any run.",
        "consequences": "Only the gateway; benchmarking is otherwise disabled.",
        "recommended": "Off unless you plan to benchmark.",
    },
    {
        "id": "benchmark_authorized",
        "title": "Authorize bounded benchmark inference against my ChatGPT allowance",
        "purpose": 'Authorize bounded benchmark inference against your existing ChatGPT allowance; never retries an exhausted allowance.',
        "section": "Active benchmarking",
        "default": False,
        "values": "on / off",
        "dependencies": "Requires ``benchmark_enabled``. Consumes allowance.",
        "consequences": "The only path that can consume your ChatGPT allowance. Never retries an exhausted allowance.",
        "recommended": "Off unless you explicitly intend to benchmark and have allowance.",
    },
    {
        "id": "benchmark_max_runs_per_day",
        "title": "Daily run cap",
        "purpose": 'Maximum benchmark runs per day, enforced before and after each call.',
        "section": "Active benchmarking",
        "default": 3,
        "range": "0–100",
        "units": "runs/day",
        "recommended": "3.",
    },
    {
        "id": "benchmark_budget_tokens",
        "title": "Daily token budget",
        "purpose": 'Maximum benchmark tokens per day, enforced before and after each call.',
        "section": "Active benchmarking",
        "default": 20000,
        "range": "0–10,000,000",
        "units": "tokens/day",
        "recommended": "20,000.",
    },
    {
        "id": "auto_prune",
        "title": "Automatically prune old backups and history",
        "purpose": 'Automatically prune old backups and history during checks (newest and safety backups protected).',
        "section": "Storage & retention",
        "default": True,
        "values": "on / off",
        "consequences": "Newest backups and safety backups are protected.",
        "recommended": "On.",
    },
    {
        "id": "backup_retention_count",
        "title": "Keep at least (backups)",
        "purpose": 'Minimum number of backups to retain.',
        "section": "Storage & retention",
        "default": 50,
        "range": "1–10000",
        "units": "backups",
        "recommended": "50.",
    },
    {
        "id": "backup_retention_days",
        "title": "Backup max age",
        "purpose": 'Maximum age in days for retained backups.',
        "section": "Storage & retention",
        "default": 90,
        "range": "1–36500",
        "units": "days",
        "recommended": "90.",
    },
    {
        "id": "usage_retention_days",
        "title": "Keep usage snapshots",
        "purpose": 'Maximum age in days for retained usage snapshots.',
        "section": "Storage & retention",
        "default": 180,
        "range": "1–36500",
        "units": "days",
        "recommended": "180.",
    },
    {
        "id": "event_retention_days",
        "title": "Keep activity events",
        "purpose": 'Maximum age in days for retained activity events.',
        "section": "Storage & retention",
        "default": 365,
        "range": "1–36500",
        "units": "days",
        "recommended": "365.",
    },
    {
        "id": "theme",
        "title": "Theme",
        "purpose": 'Application appearance: system, light or dark.',
        "section": "Appearance & Codex executable",
        "default": "system",
        "values": "system | light | dark",
        "consequences": "System follows the desktop theme.",
        "recommended": "system.",
    },
    {
        "id": "codex_bin_override",
        "title": "Codex executable override",
        "purpose": 'Optional path to the Codex CLI; blank for automatic discovery.',
        "section": "Appearance & Codex executable",
        "default": "",
        "units": "filesystem path",
        "consequences": "Leave blank for automatic discovery of the Codex CLI.",
        "recommended": "Leave blank unless automatic discovery fails.",
    },
    {
        "id": "role_map",
        "title": "Role model overrides",
        "purpose": 'Per-role preferred model and reasoning effort used as a reference in role optimization.',
        "section": "Automatic maintenance policy",
        "purpose": "Per-role-category preferred model and reasoning effort used as a reference in role optimization.",
        "default": {},
        "values": "JSON object mapping role category to {model, reasoning_effort}",
        "dependencies": "Only consulted by Adaptive Optimization role scoring.",
        "consequences": "Provides a preferred starting point; measured benchmark evidence still governs whether a change is recommended.",
        "recommended": "Leave empty unless you have a specific role-to-model preference.",
    },
]


# ---------------------------------------------------------------------------
# Coverage matrix: every user-facing control -> explanation + help topic
# ---------------------------------------------------------------------------
COVERAGE_MATRIX: list[dict[str, Any]] = [
    {"workspace": "Overview", "control": "Maintenance mode metric", "explanation": "Current mode and whether GUI/service versions match.", "help": "maintenance-modes"},
    {"workspace": "Overview", "control": "Models in catalog metric", "explanation": "Visible/total models from the live or cached catalog.", "help": "check-now"},
    {"workspace": "Overview", "control": "Pending recommendations metric", "explanation": "Count of pending recommendations and whether action is needed.", "help": "optimization"},
    {"workspace": "Overview", "control": "Primary allowance remaining metric", "explanation": "Measured primary rate-limit remaining percent and reset countdown.", "help": "usage-intelligence"},
    {"workspace": "Overview", "control": "Maintenance service metric", "explanation": "Service state, GUI/service version match, PID and heartbeat.", "help": "service"},
    {"workspace": "Overview", "control": "Environment health rows", "explanation": "Codex executable, managed configuration, authentication, catalog, MCP servers, requirements, service compatibility, database integrity.", "help": "troubleshooting"},
    {"workspace": "Overview", "control": "Allowance snapshot progress rows", "explanation": "Measured primary/secondary window utilization and reset countdowns.", "help": "usage-intelligence"},
    {"workspace": "Overview", "control": "Recent activity rows", "explanation": "Latest maintenance, safety and transaction events.", "help": "activity-log"},
    {"workspace": "Model Catalog", "control": "Catalog source metric", "explanation": "Live app-server vs cached file and freshness.", "help": "check-now"},
    {"workspace": "Model Catalog", "control": "Visible / Deprecated-hidden / Default model metrics", "explanation": "Counts of visible models, hidden/deprecated models with upgrades, and the Codex default model.", "help": "check-now"},
    {"workspace": "Model Catalog", "control": "Model table", "explanation": "Model ID, display name, status, default effort, supported reasoning, modalities, official upgrade, service tiers. Click a row for detail.", "help": "updates-migration"},
    {"workspace": "Model Catalog", "control": "Search / filter", "explanation": "Filter by All models / Available / Deprecated-hidden / Default only, or search IDs, names and upgrades.", "help": "check-now"},
    {"workspace": "Profiles", "control": "Base configuration value blocks", "explanation": "Model, reasoning effort, verbosity, service tier from config.toml.", "help": "profiles"},
    {"workspace": "Profiles", "control": "Profile table", "explanation": "Each profile layer's model, reasoning, verbosity, tier, role, file and parse status.", "help": "profiles"},
    {"workspace": "Profiles", "control": "Edit base / Edit selected profile", "explanation": "Open the transactional target editor for a configuration target.", "help": "profiles"},
    {"workspace": "Subagents", "control": "Delegation defaults value blocks", "explanation": "Subagents enabled, max concurrent threads, default model and effort from the [agents] table.", "help": "subagents"},
    {"workspace": "Subagents", "control": "Custom subagents table", "explanation": "Each agent's model, reasoning, verbosity, role, description, instruction size and file.", "help": "subagents"},
    {"workspace": "Subagents", "control": "Edit default subagent / Edit selected subagent", "explanation": "Open the transactional target editor.", "help": "subagents"},
    {"workspace": "Usage Intelligence", "control": "Account plan / Ordinary usage / Primary window / Lifetime tokens metrics", "explanation": "Measured plan, ordinary-usage flag, primary-window utilization and lifetime token total.", "help": "usage-intelligence"},
    {"workspace": "Usage Intelligence", "control": "Daily token usage chart", "explanation": "Measured daily token buckets; missing dates are not interpolated.", "help": "usage-intelligence"},
    {"workspace": "Usage Intelligence", "control": "Rate-limit windows progress rows", "explanation": "Measured primary/secondary utilization with remaining percent and reset countdowns.", "help": "usage-intelligence"},
    {"workspace": "Usage Intelligence", "control": "Summary counters", "explanation": "Measured peak daily tokens, streaks, longest turn and bucket stats.", "help": "usage-intelligence"},
    {"workspace": "Usage Intelligence", "control": "Evidence & limitations", "explanation": "How every metric was obtained and what is unavailable (per-model attribution, forecasts).", "help": "usage-intelligence"},
    {"workspace": "Optimization", "control": "Maintenance mode card", "explanation": "Current mode and a button to change it (with confirmation).", "help": "maintenance-modes"},
    {"workspace": "Optimization", "control": "Recommendations table", "explanation": "ID, priority, type, target, current→proposed, risk, status and reason for each recommendation.", "help": "optimization"},
    {"workspace": "Optimization", "control": "Status / search / filter", "explanation": "Filter by pending/applied/rejected/deferred/superseded/all, or search target, type or reason.", "help": "optimization"},
    {"workspace": "Optimization", "control": "Apply / Reject / Defer / Reopen", "explanation": "Transactional apply (disabled in Monitor Only or without a proposal), and status changes.", "help": "optimization"},
    {"workspace": "Optimization", "control": "Selected recommendation detail", "explanation": "Full rationale, current vs proposed values, evidence (samples, scores, catalog source), file and fingerprint.", "help": "optimization"},
    {"workspace": "Updates & Migration", "control": "Installed Codex / Catalog authority / Compatibility flags / Upgrade actions pending", "explanation": "Codex version, catalog authority, number of compatibility flags, and pending upgrade actions.", "help": "updates-migration"},
    {"workspace": "Updates & Migration", "control": "Configuration compatibility table", "explanation": "Each target's model, reasoning, availability and catalog note.", "help": "updates-migration"},
    {"workspace": "Updates & Migration", "control": "Official upgrade paths table", "explanation": "Hidden/deprecated models with official upgrade targets, retirement dates and migration notes from Codex.", "help": "updates-migration"},
    {"workspace": "Updates & Migration", "control": "Recent transactions", "explanation": "Applied migration-relevant transactions; roll back from Backups & Recovery.", "help": "backups-recovery"},
    {"workspace": "Updates & Migration", "control": "How updates are qualified rules", "explanation": "Safety rules applied by the policy engine.", "help": "updates-migration"},
    {"workspace": "Backups & Recovery", "control": "Verified backups / Backup storage / Latest backup / State database metrics", "explanation": "Counts, storage, latest backup age/status and SQLite integrity.", "help": "backups-recovery"},
    {"workspace": "Backups & Recovery", "control": "Create Backup Now / Verify selected / Restore selected", "explanation": "Create, verify (SHA-256 + manifest) or restore a verified backup (safety backup first).", "help": "backups-recovery"},
    {"workspace": "Backups & Recovery", "control": "Backup table / Transaction table / Redacted diff", "explanation": "Inspect backups and transactions; view the stored redacted diff.", "help": "backups-recovery"},
    {"workspace": "Backups & Recovery", "control": "Verify selected / Rollback selected", "explanation": "Verify transaction checksums or roll back an applied transaction (refused if files changed after).", "help": "backups-recovery"},
    {"workspace": "Activity Log", "control": "Events stored / Warnings & errors / Categories / Storage integrity metrics", "explanation": "Event counts and database integrity.", "help": "activity-log"},
    {"workspace": "Activity Log", "control": "Event table", "explanation": "Time, level, category, title, detail and actor; filterable and searchable.", "help": "activity-log"},
    {"workspace": "Activity Log", "control": "Selected event detail", "explanation": "Full redacted detail and structured fields for the selected event.", "help": "activity-log"},
    {"workspace": "Activity Log", "control": "Reload / Export diagnostics", "explanation": "Refresh the log or export a redacted diagnostic bundle.", "help": "diagnostics"},
    {"workspace": "Settings", "control": "All settings form fields", "explanation": "Every configurable parameter with purpose, default, range and consequences.", "help": "settings-reference"},
    {"workspace": "Settings", "control": "Save settings / Revert changes / Export redacted diagnostics", "explanation": "Persist validated settings, discard unsaved changes, or export diagnostics.", "help": "settings-reference"},
    {"workspace": "Help & Documentation", "control": "Search / category / article list", "explanation": "Searchable, categorized offline help drawn from the shared documentation source.", "help": "getting-started"},
    {"workspace": "Help & Documentation", "control": "Open PDF manual / Open HTML manual", "explanation": "Launch the illustrated PDF or offline HTML manual.", "help": "getting-started"},
]


# ---------------------------------------------------------------------------
# Optimization formula (expressed in the application's own terms)
# ---------------------------------------------------------------------------
OPTIMIZATION_FORMULA = {
    "title": "Role-optimization scoring formula (measured, not estimated)",
    "lead": (
        "Role optimization compares measured samples for the current "
        "model/effort against measured candidates within the same role category "
        "and recommends a change only when a candidate clears every gate below."
    ),
    "steps": [
        "Cost proxy per (model, effort): credits per 1e6 when credits are present "
        "and positive, else tokens per 1000 when tokens are positive, else "
        "duration minutes per 60000.",
        "Efficiency = 1 / (1 + cost_value / max_cost) across the role's candidates.",
        "Score = (quality_priority × avg_quality + usage_priority × efficiency) / "
        "(quality_priority + usage_priority).",
    ],
    "gates": [
        "Both current and candidate must have at least adaptive_min_samples "
        "measured samples.",
        "Candidate average quality must be within 0.02 of current (quality_ok).",
        "Candidate must improve quality by at least adaptive_min_quality_gain OR "
        "improve efficiency by at least 0.15.",
        "Candidate score must exceed current score by more than 0.01.",
        "The candidate must be available in the live catalog, not hidden, and "
        "support the candidate effort level.",
    ],
    "note": (
        "With zero measured samples, role optimization has no evidence and "
        "recommends nothing. The formula never fabricates quality scores, usage "
        "attribution or savings estimates."
    ),
}


# ---------------------------------------------------------------------------
# Commonly confused distinctions
# ---------------------------------------------------------------------------
DISTINCTIONS: list[dict[str, str]] = [
    {
        "pair": "Catalog default model vs configured primary model",
        "explanation": (
            "The catalog default model is the model Codex marks ``isDefault`` in "
            "its ``model/list`` response. The configured primary model is the "
            "``model`` value in your ``config.toml`` (or profile/agent overlay). "
            "They can differ; Codex Manager reports both and never assumes the "
            "catalog default should be your configured model."
        ),
    },
    {
        "pair": "Supported service tier vs active service tier",
        "explanation": (
            "Supported service tiers are the tiers a model lists in the catalog. "
            "The active service tier is the ``service_tier`` value configured in "
            "your config.toml (or overlay). A configured tier that a model does "
            "not support is flagged for review, not silently changed."
        ),
    },
    {
        "pair": "Token consumption vs subscription allowance consumption",
        "explanation": (
            "Token consumption is a measured usage total from "
            "``account/usage/read``. Subscription allowance consumption is the "
            "rate-limit used-percent from ``account/rateLimits/read``. They are "
            "different signals from different endpoints and are never equated."
        ),
    },
    {
        "pair": "Parsed configuration vs verified runtime behavior",
        "explanation": (
            "Parsed configuration is what Codex Manager reads from your TOML "
            "files (structure only). Verified runtime behavior is what Codex "
            "reports through its app-server. The tool validates edits against "
            "the catalog but does not observe live inference behavior."
        ),
    },
    {
        "pair": "Configured subagent delegation vs observed execution",
        "explanation": (
            "Configured delegation is the model/effort in your ``[agents]`` "
            "table or agent overlay. Observed execution (which model actually "
            "ran a turn) is not reported by the Codex protocol and is never "
            "estimated by Codex Manager."
        ),
    },
    {
        "pair": "Monitor Only vs automatic maintenance vs adaptive optimization",
        "explanation": (
            "Monitor Only never writes. Automatic Maintenance writes only "
            "validated low-risk compatibility repairs. Adaptive Optimization "
            "adds benchmark-backed role changes when authorized and evidenced. "
            "Each is strictly more permissive than the last; none runs inference "
            "by itself."
        ),
    },
    {
        "pair": "Model migration vs application software updates",
        "explanation": (
            "Model migration is replacing one Codex model with another according "
            "to catalog metadata. Application software updates are updates to the "
            "Codex CLI binary itself, which Codex Manager does not download or "
            "install; it only reports the installed version."
        ),
    },
    {
        "pair": "Relative optimization weights vs percentages",
        "explanation": (
            "Quality priority (default 80) and usage priority (default 40) are "
            "relative weights in a weighted score, not percentages of anything. "
            "Their ratio, not their absolute values, drives the score."
        ),
    },
]


def article_by_id(article_id: str) -> dict[str, Any] | None:
    for article in ARTICLES:
        if article["id"] == article_id:
            return article
    return None


def articles_by_category() -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for article in ARTICLES:
        grouped.setdefault(article["category"], []).append(article)
    return grouped


def all_help_topics() -> list[str]:
    return [article["help_topic"] for article in ARTICLES]
