# Architecture Decision Record 0001 — Codex Manager design

## Status
Accepted

## Context
Codex Manager is a native Ubuntu desktop application for monitoring and maintaining
the local Codex (ChatGPT desktop CLI) environment. It must:

* use only the existing ChatGPT subscription auth and the native Codex App Server
  protocol (no separate API billing, no external AI providers);
* never require root, never open a network listener, never read/copy credentials;
* never modify live Codex config in Monitor Only; transactional edits with verified
  backups and rollback in automatic modes;
* be installable as a standard `.deb` but usable without `sudo` via user-local
  extraction/wrappers;
* run an independent background maintenance service + timer as a systemd user unit.

## Decisions

### 1. Stack
Python 3.14 + stdlib for the shared management engine; PySide6 6.12.1 (QtWidgets,
QtSvg, QtCharts) for the GUI; SQLite for state/history; `unittest` for tests;
`tomllib` + surgical `toml_edit` for comment/layout-preserving config edits.

### 2. App Server transport
`codex app-server --listen stdio://` with JSON-RPC: `initialize` (clientInfo +
capabilities), `initialized` notification, then read-only metadata methods
(`model/list`, `account/rateLimits/read`, `account/usage/read`, `account/read`,
`config/read`, `configRequirements/read`, `mcpServerStatus/list`). Metadata is
separate from inference and consumes no model tokens.

### 3. Installation model (no sudo)
Standard `.deb` built with `dpkg-deb --root-owner-group`. A user-local installer
extracts the payload to `~/.local/share/codex-manager-app`, installs launchers to
`~/.local/bin`, user systemd units to `~/.config/systemd/user`, desktop entry and
icons to `~/.local/share`, and application data to `~/.local/share/codex-manager`.
`~/.codex`, the Codex executable, credentials and unrelated projects are never
touched. Uninstall removes only Codex Manager's own files.

### 4. Modes
* Monitor Only (default): detect + recommend, never write config.
* Automatic Maintenance: apply validated official upgrades + reasoning repairs.
* Adaptive Optimization: compatibility maintenance + benchmark-backed role changes,
  only with explicit adaptive auto-apply and measured samples.

### 5. Safety / removal rule
A model is reported as *confirmed removed* only when a complete, authoritative live
`model/list` no longer contains a model present in a prior authoritative baseline.
Cached/incomplete/failed catalogs never drive removal or replacement. Auto-apply is
gated on a complete, fresh, live, authoritative snapshot.

### 6. TOML editing
Surgical `toml_edit` value replacements verified by parsed semantic comparison.
Unknown keys, comments, table ordering and layout outside touched assignments are
preserved byte-for-byte.

### 7. Benchmarking
Optional, explicitly enabled + authorized, bounded (daily run/token caps), disabled
by default, invoked only through `codex exec --ephemeral --ignore-user-config
--sandbox read-only`. Never retried on exhausted allowance; never triggered by
maintenance, checks or tests.

### 8. Data hygiene
Credentials/PII/secrets never stored in the DB, backups, exports, logs or GUI.
`redaction.py` redacts free-form credential shapes. Backups contain only managed
text files (`config.toml`, profiles, agents, `AGENTS.md`).

## Consequences
* Live inference/benchmark qualification is blocked while the ChatGPT allowance is
  exhausted; read-only metadata qualification still works.
* Packaging targets Python 3.11+ and system `python3-pyside6`; the user-local
  installer can fall back to a project `.venv` with PySide6.
