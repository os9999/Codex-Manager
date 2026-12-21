# Codex Manager

Native desktop optimizer for the **Codex (ChatGPT desktop CLI) environment** on Ubuntu.

## Purpose

Codex Manager helps you get the **maximum amount of high-quality, completed work from your existing ChatGPT Plus subscription** — without paying anything extra, without separate API billing, and without manually selecting models for every task.

It applies globally to everything you use Codex for — not just specific projects.

## What it does

Codex Manager sits between you and Codex and optimizes execution according to task requirements:

| Function | Purpose |
|----------|---------|
| **Intelligent model selection** | Use the most economical capable model for each task |
| **Reasoning optimization** | Reserve high reasoning effort for genuinely complex problems |
| **Subagent delegation** | Delegate simpler tasks to less resource-intensive models |
| **Context optimization** | Reduce unnecessary context consumption and repeated file reading |
| **Deterministic execution** | Use conventional software tools instead of AI wherever practical |
| **Usage monitoring** | Track consumption and identify inefficient execution |
| **Quality preservation** | Maintain correctness, completeness and reliability |
| **Automatic optimization** | Apply proven efficiency improvements without manual intervention |
| **Configuration management** | Maintain optimal settings across all Codex projects |
| **Lifecycle management** | Adapt to new Codex releases and model availability |

## How it works

**You give Codex a task** — no change to your normal workflow.

**Codex Manager** optimizes execution according to task requirements — routing complex reasoning to powerful models, routine tasks to economical models, and mechanical operations to conventional software tools. The result is a completed and verified task with highest practical quality at minimum allowance consumption.

## The goal

For illustration, suppose your existing subscription allowance supports 10 equivalent tasks:

| Approach | Completed tasks |
|----------|-----------------|
| Native Codex | 10 |
| Optimized Codex | 20 (illustrative objective, not yet demonstrated) |

Same subscription, equivalent task complexity and quality. This is the target — not a claim that it's already achieved.

## What Codex Manager is NOT

- Merely a graphical configuration editor
- Merely a usage monitoring dashboard
- An additional paid AI service
- A system that sacrifices quality to save tokens
- A tool that requires you to manually select models for every task

## What exists today

The current release provides the **management infrastructure**: eleven workspaces, verified backups, transactional config edits with rollback, usage monitoring, native catalog tracking, and a background service — all without touching your credentials or requiring sudo.

**The automatic optimization engine** (intelligent per-task model selection, subagent delegation, context optimization, and closed-loop efficiency measurement) is the next phase of development — not yet demonstrated.

## Screenshots

All screenshots captured from the real desktop session (Ubuntu, GNOME/Wayland).

### Overview
Environment health, maintenance posture, and measured allowance at a glance.

<img src="docs/manual/screenshots/overview-light.png" alt="Overview workspace — light mode" width="700"/>

### Model Catalog
Model IDs, display names, availability status, reasoning levels, modalities, official upgrades, and service tiers.

<img src="docs/manual/screenshots/catalog-light.png" alt="Model Catalog workspace — light mode" width="700"/>

### Usage Intelligence
Measured rate-limit windows, daily token usage buckets, summary counters, and evidence/limitations.

<img src="docs/manual/screenshots/usage-light.png" alt="Usage Intelligence workspace — light mode" width="700"/>

### Optimization
Recommendations table with current vs proposed values, risk levels, status, and full evidence details.

<img src="docs/manual/screenshots/optimization-light.png" alt="Optimization workspace — light mode" width="700"/>

### Settings
Maintenance mode, automatic policy thresholds, benchmark authorization, notifications, retention, and theme.

<img src="docs/manual/screenshots/settings-light.png" alt="Settings workspace — light mode" width="700"/>

<details>
<summary>Dark mode screenshots</summary>

### Overview (dark)

<img src="docs/manual/screenshots/overview-dark.png" alt="Overview workspace — dark mode" width="700"/>

### Model Catalog (dark)

<img src="docs/manual/screenshots/catalog-dark.png" alt="Model Catalog workspace — dark mode" width="700"/>

### Usage Intelligence (dark)

<img src="docs/manual/screenshots/usage-dark.png" alt="Usage Intelligence workspace — dark mode" width="700"/>

### Optimization (dark)

<img src="docs/manual/screenshots/optimization-dark.png" alt="Optimization workspace — dark mode" width="700"/>

### Settings (dark)

<img src="docs/manual/screenshots/settings-dark.png" alt="Settings workspace — dark mode" width="700"/>

</details>

## Installation (user-local, no sudo)

From this repository:

```bash
./scripts/build_deb.sh
./scripts/install_user_local.sh
```

This installs application code under `~/.local/share/codex-manager-app`, launchers under `~/.local/bin/`, user systemd units under `~/.config/systemd/user/`, and a desktop entry under `~/.local/share/applications/`.

The installer never touches `~/.codex`, the Codex executable, credentials, or unrelated projects.

## Usage

Launch the desktop app:

```bash
codex-manager gui
```

Run a one-off metadata check (read-only, no inference):

```bash
codex-manager check-now --json
```

Show status:

```bash
codex-manager status
```

List/apply/rollback recommendations:

```bash
codex-manager recommendations
codex-manager apply <id>
codex-manager transactions list
codex-manager transactions rollback <id>
```

Create/verify a backup:

```bash
codex-manager backup create
codex-manager backup verify <id>
```

Export redacted diagnostics:

```bash
codex-manager diagnostics ~/codex-manager-diagnostics.json
```

## Modes

* **Monitor Only** (default): detect and recommend, never modify.
* **Automatic Maintenance**: apply validated official upgrades and reasoning-effort repairs automatically.
* **Adaptive Optimization**: compatibility maintenance plus benchmark-backed role changes, only with explicit adaptive auto-apply and measured samples.

Active benchmarking is **disabled by default** and never runs unless you explicitly enable and authorize it. It consumes your ChatGPT allowance and is never retried when exhausted.

## Safety

* Credential files (`auth.json`, `credentials.json`) are never read, copied or stored.
* Backups contain only managed text files (`config.toml`, profiles, agents, `AGENTS.md`).
* Every file edit is validated before and after write, atomically replaced, and rolled back on any failure.
* Model removals are reported as confirmed only from a complete, authoritative live catalog compared against a prior authoritative baseline.
* Uninstall removes only Codex Manager's own files; application data and backups are preserved unless you pass `--purge-data`.

```bash
./scripts/uninstall_user_local.sh
```

## Packaging

The repository builds a standard, architecture-independent Debian package (`codex-manager_1.1.0_all.deb`) via `scripts/build_deb.sh` using `dpkg-deb`, without root. The user-local installer extracts that payload under `~/.local/share/codex-manager-app`.

## License

MIT. See `LICENSE`.
