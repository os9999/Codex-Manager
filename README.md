# Codex Manager

Native desktop manager for monitoring and maintaining the local Codex (ChatGPT
desktop CLI) environment on Ubuntu.

## What it does

Codex Manager is a read-first, user-level application that:

* Queries the native Codex App Server protocol (`codex app-server --listen
  stdio://`) for model catalog, rate limits, usage, account, MCP server
  status and configuration requirements — **no model inference**.
* Evaluates your `config.toml`, profiles and subagents against the live,
  authoritative model catalog and produces evidence-backed recommendations
  (official upgrades, confirmed removals, reasoning-effort repairs).
* Applies changes **only** through verified, transactional backups with
  automatic rollback on failure. **Monitor Only never writes config.**
* Provides ten PySide6 workspaces: Overview, Model Catalog, Profiles,
  Subagents, Usage Intelligence, Optimization, Updates & Migration, Backups
  & Recovery, Activity Log and Settings.
* Runs an optional user-level systemd service and timer for scheduled
  background checks (never root, never a network listener).
* Exports redacted diagnostics (no credentials, PII, prompts or source code).

## Installation (user-local, no sudo)

From this repository:

```bash
./scripts/build_deb.sh
./scripts/install_user_local.sh
```

This installs:

* Application code under `~/.local/share/codex-manager-app/lib/src`
* Launchers under `~/.local/bin/`: `codex-manager`, `codex-manager-gui`,
  `codex-manager-service`, `codex-manager-trigger`
* User systemd units under `~/.config/systemd/user/`
* Desktop entry under `~/.local/share/applications/`
* Application data (settings, history, verified backups) under
  `~/.local/share/codex-manager/`

The installer never touches `~/.codex`, the Codex executable, credentials or
unrelated projects.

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
* **Automatic Maintenance**: apply validated official upgrades and
  reasoning-effort repairs automatically.
* **Adaptive Optimization**: compatibility maintenance plus benchmark-backed
  role changes, only with explicit adaptive auto-apply and measured samples.

Active benchmarking is **disabled by default** and never runs unless you
explicitly enable and authorize it. It consumes your ChatGPT allowance and is
never retried when exhausted.

## Safety

* Credential files (`auth.json`, `credentials.json`) are never read, copied or
  stored.
* Backups contain only managed text files (`config.toml`, profiles, agents,
  `AGENTS.md`).
* Every file edit is validated before and after write, atomically replaced,
  and rolled back on any failure.
* Model removals are reported as confirmed only from a complete, authoritative
  live catalog compared against a prior authoritative baseline.
* Uninstall removes only Codex Manager's own files; application data and
  backups are preserved unless you pass `--purge-data`.

```bash
./scripts/uninstall_user_local.sh
```

## Packaging

The repository builds a standard, architecture-independent Debian package
(`codex-manager_1.0.0_all.deb`) via `scripts/build_deb.sh` using
`dpkg-deb`, without root. The user-local installer extracts that payload
under `~/.local/share/codex-manager-app`.

## License

MIT. See `LICENSE`.
