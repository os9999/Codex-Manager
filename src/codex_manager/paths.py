"""Filesystem locations for Codex Manager.

Normal operation never needs root privileges.  Every writable location is
owner-controlled (XDG user directories by default).  Tests and portable
installations can redirect the whole application tree with
``CODEX_MANAGER_HOME``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name, "").strip()
    return Path(value).expanduser() if value else None


@dataclass(frozen=True)
class AppPaths:
    """Resolved, owner-controlled application paths."""

    data_dir: Path
    config_dir: Path
    state_dir: Path
    runtime_dir: Path
    cache_dir: Path
    codex_home: Path

    @classmethod
    def from_env(
        cls,
        *,
        home: Path | None = None,
        codex_home: Path | None = None,
    ) -> "AppPaths":
        home = Path(home).expanduser() if home is not None else Path.home()
        portable = _env_path("CODEX_MANAGER_HOME")
        if portable is not None:
            root = portable
            data_dir = root / "data"
            config_dir = root / "config"
            state_dir = root / "state"
            runtime_dir = root / "run"
            cache_dir = root / "cache"
        else:
            data_dir = _env_path("XDG_DATA_HOME") or (home / ".local" / "share")
            config_dir = _env_path("XDG_CONFIG_HOME") or (home / ".config")
            state_dir = _env_path("XDG_STATE_HOME") or (home / ".local" / "state")
            runtime_base = _env_path("XDG_RUNTIME_DIR") or (state_dir / "run")
            data_dir = data_dir / "codex-manager"
            config_dir = config_dir / "codex-manager"
            state_dir = state_dir / "codex-manager"
            runtime_dir = runtime_base / "codex-manager"
            cache_dir = (_env_path("XDG_CACHE_HOME") or (home / ".cache")) / "codex-manager"

        resolved_codex_home = codex_home or _env_path("CODEX_HOME") or (home / ".codex")
        return cls(
            data_dir=Path(data_dir),
            config_dir=Path(config_dir),
            state_dir=Path(state_dir),
            runtime_dir=Path(runtime_dir),
            cache_dir=Path(cache_dir),
            codex_home=Path(resolved_codex_home),
        )

    # -- derived locations -------------------------------------------------
    @property
    def db_path(self) -> Path:
        return self.data_dir / "state.sqlite3"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def logs_dir(self) -> Path:
        return self.state_dir / "logs"

    @property
    def cache_dir_models(self) -> Path:
        return self.cache_dir / "catalogs"

    @property
    def lock_path(self) -> Path:
        return self.runtime_dir / "engine.lock"

    @property
    def app_log_path(self) -> Path:
        return self.logs_dir / "codex-manager.log"

    @property
    def service_log_path(self) -> Path:
        return self.logs_dir / "maintenance.log"

    @property
    def desktop_dir(self) -> Path:
        return Path.home() / ".local" / "share" / "applications"

    @property
    def autostart_dir(self) -> Path:
        return Path.home() / ".config" / "autostart"

    def ensure(self) -> None:
        """Create private application directories (never Codex's directory)."""
        for directory in (
            self.data_dir,
            self.config_dir,
            self.state_dir,
            self.runtime_dir,
            self.cache_dir,
            self.backups_dir,
            self.logs_dir,
            self.cache_dir_models,
        ):
            directory.mkdir(parents=True, exist_ok=True)
            try:
                directory.chmod(0o700)
            except OSError:
                pass
