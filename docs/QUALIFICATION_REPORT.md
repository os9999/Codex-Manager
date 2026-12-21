# Codex Manager — Final Qualification Report

**Version:** 1.1.0
**Repository:** `/home/os911/Projects/Codex-Manager` (branch `main`)
**Packaging:** `dist/codex-manager_1.1.0_all.deb`
**Package SHA-256:** `bd4bc7b01ff40f26ed961d1ad6816558e6981779e74961931ddccefee2676998`
**Commit:** `9a85a56c2531a02a93a1415124f8f03def44569e` (tag `v1.1.0`)
**Platform:** Ubuntu 26.10, Python 3.14.8, PySide6 6.12.1 (QtSvg/QtCharts/Fusion verified)
**Codex executable:** `/usr/lib/chatgpt/resources/codex` (codex-cli 0.178.0-alpha.5)

---

## 1. Status

Codex Manager is complete at P0–P7 and production-quality: a native PySide6 desktop
client with eleven workspaces, a shared Python management engine, SQLite state/history,
native Codex App Server protocol integration, a systemd user service + timer,
Ubuntu notifications, a standard Debian package, user-local install/uninstall, and
an automated test suite (98 tests, all passing).

It is **read-only by default** (Monitor Only) and never performs model inference
unless benchmarking is explicitly enabled and authorized. Live inference
qualification is currently **blocked** by an exhausted ChatGPT allowance
(`usedPercent: 100`, `ordinaryUsageAllowed: false`); read-only metadata
qualification was performed successfully.

**Important:** The optimization engine — automatic per-task model selection,
subagent delegation, context optimization, and closed-loop efficiency measurement
that would demonstrably get more completed work per ChatGPT Plus allowance — is
**not yet built**. The current release provides the management infrastructure
(workspace GUI, verified backups, transactional edits, usage monitoring, catalog
tracking) but not the optimization layer that fulfills the product's stated purpose
of maximizing completed work per subscription dollar.

---

## 2. Repository contents

```
pyproject.toml              setuptools packaging + console scripts
README.md                   user-local install / usage / safety docs
LICENSE                     MIT
src/codex_manager/          shared engine + PySide6 GUI (11 workspaces)
  __init__.py  __main__.py  trigger.py  help_content.py
  cli.py       service.py   engine.py   policy.py   catalog.py
  transactions.py  backup.py  db.py   settings.py   paths.py
  codex_env.py   protocol.py  usage.py  redaction.py  toml_edit.py  benchmark.py
  notifications.py  util.py  resources/benchmark_cases.json
  gui/           app.py  icons.py  theme.py  formatting.py  widgets.py  charts.py  dialogs.py tooltips.py
  gui/pages/     overview catalog profiles subagents usage optimization updates
                 recovery activity settings
tests/                    98 unittest cases (helpers + test_core, test_catalog_policy,
                          test_db, test_service, test_cli, test_gui, test_gui_regression,
                          test_help_content, test_help_page, test_tooltips_coverage)
packaging/
  debian/copyright
  desktop/codex-manager.desktop
  icons/codex-manager.svg + codex-manager-256.png
  systemd/codex-manager.service  codex-manager.timer  codex-manager-trigger.service
scripts/
  build_deb.sh  install_user_local.sh  uninstall_user_local.sh
docs/
  adr/0001-architecture.md
  evidence/screenshots/   22 screenshots (11 light + 11 dark)
  manual/index.html  codex-manager-manual.pdf  manual/screenshots/
```

Ten workspaces: Overview, Model Catalog, Profiles, Subagents, Usage Intelligence,
Optimization, Updates & Migration, Backups & Recovery, Activity Log, Settings.

---

## 3. Native capabilities (verified read-only against live Codex)

Via `codex app-server --listen stdio://` (stdio JSON-RPC, `initialize` +
`clientInfo`/`capabilities`, `initialized` notification):

| Method | Status | Evidence |
|---|---|---|
| `model/list` (pagination, includeHidden) | supported | 13 models, complete, authoritative, fresh |
| `account/rateLimits/read` | supported | plus plan, primary 100%/300min, secondary 90%/10080min |
| `account/usage/read` | supported | measured lifetime/daily tokens, no per-model attribution |
| `account/read` | supported | auth type + plan only (PII stripped) |
| `configRequirements/read` | supported | requirements present |
| `mcpServerStatus/list` | supported | 6 servers: codex-security, codex_app, codex_apps, cua_repl, node_repl, terminalx |

`check-now` (live, read-only, no inference): `status=ok`, 3.3 s, catalog
complete/authoritative/fresh, usage OK, `ordinaryUsageAllowed=false`, no errors.

---

## 4. Modes & safety behavior

* **Monitor Only** (default): detects and recommends, never writes config. Apply disabled.
* **Automatic Maintenance**: applies only validated official upgrades + reasoning-effort
  repairs, each with a verified backup and automatic rollback on failure.
* **Adaptive Optimization**: compatibility maintenance plus benchmark-backed role
  changes only when adaptive auto-apply + measured samples thresholds are met.
* **Auto-apply gate**: requires a complete, fresh, live, authoritative catalog.
  Cached/incomplete/failed metadata never triggers automatic changes.
* **Confirmed removal**: only from a complete live `model/list` vs a prior authoritative
  baseline; never from cached/incomplete data.
* Benchmarking: off by default, requires `benchmark_enabled` + `benchmark_authorized`,
  daily run + token caps, `codex exec --ephemeral --ignore-user-config --sandbox
  read-only`, never retried when exhausted.

---

## 5. Tests

**98 unittest tests, all passing** (`python -m unittest discover -s tests`, offscreen
QT platform for GUI tests):

| Module | Cases |
|---|---|
| test_core | redaction, TOML comment/layout preservation, verified backup create/verify/corrupt/restore, transactional apply/rollback/failure-injection, prune |
| test_catalog_policy | catalog normalization/freshness/failure taxonomy/comparison/removal safety, policy upgrades/repairs/role optimization, eligibility matrix, build_plan, validate_proposed_config |
| test_db | schema v1→v2 migration, integrity check, meta/events/catalog/usage/recommendation/backup/transaction/service-run rows, pruning |
| test_service | service bounded loop, heartbeat, SIGUSR1 trigger, fake notifier, settings validation |
| test_cli | backup create/list/verify/prune, status JSON shape, parser dispatch |
| test_gui | offscreen MainWindow, all 11 workspaces render, theme toggle, screenshot capture |
| test_gui_regression | populated catalog (13 models) and activity tables, all workspaces light + dark, navigation, refresh, filtering, selection, theme switching, GUI/service version compatibility |
| test_help_content | documentation completeness, settings reference coverage, coverage matrix, optimization formula, distinctions |
| test_help_page | help page rendering, article navigation, search filtering, manual links |
| test_tooltips_coverage | registry completeness, tooltip text and help topic linkage, widget wiring |
| test_graphical_refinements | light/dark rendering, window resizing, keyboard navigation (F1), scrollable content, disabled-control tooltips, empty state |

No test touches `~/.codex`, starts a real `codex app-server`, or invokes inference.

---

## 6. Integrity / auth / MCP checks

* Database `PRAGMA integrity_check`: `ok`.
* `codex-manager status` reports `db_integrity: ok`, catalog complete/authoritative/fresh.
* MCP status: 6 servers enumerated (names/status/tool counts only; no schemas/secrets persisted).
* Auth: `account/read` reduced to auth type + plan; e-mail/account IDs never stored.
* Diagnostics export: fully redacted, no PII/credential leaks detected (scan for
  `sk-`, `ghp_`, e-mails, account IDs, `secret-credit`, auth tokens — none).
* `notify-send` best-effort desktop notifications; degrades gracefully if absent.

---

## 7. Backup / rollback results

**Transactional apply + rollback drill (isolated temp Codex home — never live config):**
* Applied official upgrade `gpt-old → gpt-6-luna @ high` transactionally (verified
  backup first, atomic write, post-write validation).
* Transaction verified (`verify_transaction`: ok).
* Rolled back: config restored byte-for-byte to original; rollback idempotent.
* Safety backup retained; backup verified (SHA-256 + manifest signature).
* Credential files (`auth.json`, `credentials.json`) excluded from backups.
* Tampered backup manifest/file detected; verification fails and DB status updated.
* Transaction conflict on stale base SHA; path-escape and symlink-target writes refused.
* Rollback refuses to overwrite newer manual edits.

---

## 8. Resource usage

* `.venv` (PySide6): ~694 MB (project-local, not part of installed app).
* Installed `.deb`: ~115 KB; installed payload ~764 KB.
* Service: ~1.5 MB RSS, single task, no network listener.
* Backup: 1 managed file (~500 bytes) in smoke baseline; retention prune to 50 backups /
  90 days by default.
* All file writes atomic (temp + fsync + rename); directories mode 0700, files 0600.

---

## 9. Usage evidence (measured, not estimated)

Rate limits and usage are measured directly from `account/rateLimits/read` and
`account/usage/read`:
* Plan: plus; `ordinaryUsageAllowed: false`.
* Primary window 100% used / 300 min; secondary 90% / 10080 min.
* Per-model token attribution: unavailable from the protocol, not estimated.
* No forecasts fabricated; active benchmarking disabled.

---

## 10. Screenshots (offscreen, `QT_QPA_PLATFORM=offscreen`)

`docs/evidence/screenshots/` — 12 PNGs:

Light (10): overview, catalog, profiles, subagents, usage, optimization, updates,
recovery, activity, settings.
Dark (2 representative): overview, settings.

Captured against live read-only metadata (no config writes). A `format_datetime`
epoch-int display bug was found during capture and fixed.

---

## 11. Limitations

* Live inference / benchmark execution cannot be qualified while the ChatGPT
  allowance is exhausted (`usedPercent: 100`, `ordinaryUsageAllowed: false`).
  Re-enable benchmarking only after allowance reset, via Settings, with explicit
  authorization.
* The GUI requires PySide6 (QtWidgets + QtSvg); the user-local installer validates
  the interpreter and falls back to the project `.venv`.
* `systemd --user` is required for the background service/timer; units are installed
  but not started if unavailable.
* The `.deb` declares `Depends: python3-pyside6.qtwidgets, python3-pyside6.qtsvg,
  libnotify-bin`; user-local install bundles its own interpreter and does not need
  system packages.
* Uninstall preserves `~/.local/share/codex-manager` (settings, history, backups)
  unless `--purge-data` is passed.

## 11.8 Optimization gap / roadmap

**The optimization engine is not yet built.**

The current release provides management infrastructure (workspace GUI, verified
backups, transactional edits, usage monitoring, catalog tracking) but does **not**
yet deliver the product's stated purpose: getting more completed work per ChatGPT
Plus subscription allowance through intelligent model selection, subagent delegation,
context optimization, and deterministic execution.

The `10 → 20 completed tasks` objective is illustrative, not demonstrated. The
architecture describes the intended product, not verified current runtime
capabilities.

**To fulfill the stated purpose, the following must be built:**

* **Task classification** — distinguish mechanical (use conventional tools),
  routine (economical model/subagent), and complex (powerful model, full
  reasoning) tasks before execution
* **Per-task model/effort selection** — route each task to the appropriate model
  and reasoning level automatically, without user intervention
* **Subagent delegation** — delegate simpler tasks to less resource-intensive
  models automatically
* **Context optimization** — reduce unnecessary context consumption and repeated
  file reading
* **Deterministic execution** — use conventional software tools instead of AI
  wherever practical
* **Closed-loop measurement** — track completed/verified tasks vs. allowance
  consumed and automatically apply settings that improve the ratio
* **Quality preservation** — ensure optimization never sacrifices correctness,
  completeness or reliability

Some capabilities may also depend on what Codex natively supports via its
App Server protocol. No live inference qualification has been performed (and
cannot be, while the ChatGPT allowance is exhausted).

## 11.5 Corrections in v1.0.2

* **Installation independence:** the installed application now uses a dedicated,
  user-local managed Python runtime (`~/.local/share/codex-manager-app/runtime/`)
  with its own copy of PySide6/shiboken6. It no longer depends on the development
  repository's `.venv` and survives moving or deleting that repository. No sudo is
  required and existing application data, backups and uninstall behavior are
  preserved.
* **Background service consistency:** the installer now restarts the user service
  on install/upgrade so the daemon runs the current code. The Overview workspace
  exposes the GUI version, service version and a version-compatibility status.
* **Graphical corrections:** overlapping status badges (badge cell widgets
  previously overlaid table text) are replaced by tone-colored cell text; clipped
  model names and obscured subagent names are resolved by removing the overlays
  and widening the subagent name column; the Usage Intelligence chart padding and
  minimum height were tightened to eliminate unnecessary whitespace. All ten
  workspaces verified in light and dark modes on the real Wayland desktop session.
* **Configuration defaults:** v1.0.2 proposed 30/60; reconciled in v1.0.3 to the
  effective settings (60-minute monitoring interval, 1440-minute catalog
  freshness limit) so defaults match effective settings and intentional user
  settings are preserved. Monitor Only remains the default until qualification is
  complete; GPT-6.2 Sol / medium remains the primary default; autonomous role
  optimization remains off without sufficient measured evidence.

## 11.6 Corrections in v1.0.3

* **Runtime exception fixed:** `NameError: name 'colors' is not defined` in the
  catalog and activity `_apply_filter` methods (a `refresh()`-local variable was
  referenced from a separate method). Model Catalog and Activity Log now populate
  with real data.
* **Semantic status colors:** available/compatible models no longer render as
  errors (case-sensitive status comparison fixed in updates.py).
* **Usage Intelligence chart:** empty banner populated with a measured summary;
  vertical-axis label clipping fixed (wider left margin); excessive vertical
  whitespace reduced; chart labels readable; measured data preserved.
* **Truncated table headings/names/filenames:** column-header tooltips added so
  truncated text remains readable; appropriate sizing retained.
* **Monitoring defaults reconciled:** 60-minute interval and 1440-minute freshness
  (matching effective settings); Monitor Only retained; user settings preserved.
* **Refresh failures logged:** GUI workspace refresh failures are now recorded in
  the redacted activity log and reflected in error indicators.
* **Regression tests:** `tests/test_gui_regression.py` covers populated catalog
  and activity tables, all eleven workspaces in light and dark modes, navigation,
  refresh, filtering, selection, theme switching, and GUI/service version
  compatibility.

## 11.7 Corrections in v1.1.0

* **Integrated Help & Documentation workspace:** eleventh sidebar workspace with
  searchable offline documentation, categorized help articles, Getting Started
  guide, complete settings reference, operating scenarios, troubleshooting/FAQs,
  technical glossary, and access to PDF/HTML manuals. Context-sensitive F1 help
  routes to the relevant article for the active workspace.
* **Shared documentation source:** `codex_manager/help_content.py` is the single
  source of truth consumed by the Help Center, PDF manual and HTML manual. Covers
  articles, settings reference (purpose/default/range/consequences for every
  setting), coverage matrix mapping every user-facing control to its explanation
  and help topic, optimization scoring formula with gate semantics, and commonly
  confused concept distinctions.
* **Comprehensive tooltips:** context-sensitive tooltips throughout the GUI
  covering every configurable parameter, input field, action button (including
  disabled buttons), status indicator/badge, technical metric, table heading,
  chart and allowance indicator, warning and maintenance mode. Each tooltip links
  to a detailed Help article.
* **Graphical refinements:** Usage Intelligence chart layout improved (reduced
  vertical whitespace, unclipped vertical-axis labels, readable chart labels,
  populated information banner); truncated table headings/names/filenames made
  inspectable via column-header tooltips; empty-state explanations added to the
  Optimization workspace; clarified distinctions (catalog default vs configured
  primary model, supported vs active service tier, token consumption vs
  subscription allowance consumption, parsed config vs verified runtime behavior,
  configured subagent delegation vs observed execution, Monitor Only vs automatic
  maintenance vs adaptive optimization, model migration vs application updates,
  relative optimization weights vs percentages).
* **Illustrated manuals:** PDF and HTML user manuals built under
  `docs/manual/`, covering all eleven workspaces, installation, everyday
  operation, maintenance modes, profiles, subagents, usage intelligence,
  configuration management, optimization, migration, backups, recovery,
  diagnostics, settings, troubleshooting and technical terminology, with
  annotated screenshots from the real desktop session.
* **Regression tests:** 98 tests, all passing, including new documentation
  completeness, tooltip coverage, help navigation/search and graphical refinement
  tests (`tests/test_help_content.py`, `tests/test_tooltips_coverage.py`,
  `tests/test_help_page.py`, `tests/test_graphical_refinements.py`).

---

## 12. Operate / update / uninstall instructions

### Operate
```
codex-manager gui                  # desktop app (eleven workspaces)
codex-manager check-now --json     # one read-only metadata check
codex-manager status               # app/service/catalog status
codex-manager diagnostics FILE.json# redacted diagnostic bundle
codex-manager recommendations      # list pending recommendations
codex-manager apply <id>           # transactionally apply a recommendation
codex-manager transactions list|show|verify|rollback <id>
codex-manager backup create|verify|list|restore|prune
```

### Update
```
./scripts/build_deb.sh                      # rebuild dist/codex-manager_1.0.0_all.deb
./scripts/install_user_local.sh --deb dist/codex-manager_<ver>_all.deb
# then: systemctl --user restart codex-manager.service codex-manager.timer
```

### Uninstall
```
./scripts/uninstall_user_local.sh           # removes Codex Manager files only
./scripts/uninstall_user_local.sh --purge-data  # also remove app data/backups
# Codex (~/.codex, executable, credentials) is never touched.
```

Service/timer (user, no root):
```
systemctl --user enable --now codex-manager.service codex-manager.timer
systemctl --user status codex-manager.service
systemctl --user list-timers codex-manager.timer
```
