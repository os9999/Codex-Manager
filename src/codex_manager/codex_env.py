"""Discovery of the installed Codex application, CLI and managed files."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .util import CommandResult, read_json, run_command

DEFAULT_DESKTOP_CODEX = Path("/usr/lib/chatgpt/resources/codex")
_VERSION_RE = re.compile(r"([0-9]+\.[0-9]+(?:\.[0-9]+)?(?:[-+][0-9A-Za-z.\-]+)?)")
PROFILE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
AGENT_FILENAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}\.toml$")


class CodexEnvironmentError(Exception):
    pass


@dataclass(frozen=True)
class CodexInstallation:
    path: Path
    resolved_path: Path
    version: str
    raw_version: str
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "resolved_path": str(self.resolved_path),
            "version": self.version,
            "raw_version": self.raw_version,
            "source": self.source,
        }


@dataclass(frozen=True)
class ManagedFile:
    relative_path: str
    kind: str  # config | profile | agent | instructions
    name: str = ""

    def absolute(self, codex_home: Path) -> Path:
        return codex_home / self.relative_path


def parse_version(output: str) -> str:
    match = _VERSION_RE.search(output or "")
    return match.group(1) if match else (output.strip().splitlines()[0] if output.strip() else "unknown")


def codex_environment(codex_home: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["CODEX_HOME"] = str(codex_home)
    # Avoid inheriting a debug shell variable that might alter output format.
    env.pop("RUST_LOG", None)
    if extra:
        env.update(extra)
    return env


def _candidate_paths(override: str = "") -> list[tuple[Path, str]]:
    candidates: list[tuple[Path, str]] = []

    def add(value: str | os.PathLike[str] | None, source: str) -> None:
        if not value:
            return
        path = Path(str(value)).expanduser()
        if any(existing == path for existing, _ in candidates):
            return
        candidates.append((path, source))

    add(override, "settings override")
    add(os.environ.get("CODEX_MANAGER_CODEX_BIN"), "CODEX_MANAGER_CODEX_BIN")
    add(os.environ.get("CODEX_BIN"), "CODEX_BIN")
    add(shutil.which("codex"), "PATH")
    add(DEFAULT_DESKTOP_CODEX, "ChatGPT desktop bundle")
    add(Path.home() / ".local" / "bin" / "codex", "user-local symlink")
    add("/usr/bin/codex", "system")
    add("/usr/local/bin/codex", "system")
    add(Path.home() / ".codex" / "bin" / "codex", "CODEX_HOME bin")
    return candidates


def version_for(executable: Path, *, timeout: float = 10.0, codex_home: Path | None = None) -> CommandResult:
    env = codex_environment(codex_home) if codex_home else None
    return run_command([str(executable), "--version"], timeout=timeout, env=env)


def discover_installation(
    override: str = "",
    *,
    codex_home: Path | None = None,
    timeout: float = 10.0,
) -> CodexInstallation | None:
    """Find a working Codex CLI/app-server executable without inference."""
    for path, source in _candidate_paths(override):
        if not path.exists() or not os.access(path, os.X_OK):
            continue
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        result = version_for(path, timeout=timeout, codex_home=codex_home)
        if result.returncode != 0:
            continue
        text = (result.stdout + "\n" + result.stderr).strip()
        return CodexInstallation(
            path=path,
            resolved_path=resolved,
            version=parse_version(text),
            raw_version=text.splitlines()[0] if text else "unknown",
            source=source,
        )
    return None


def read_codex_install_metadata(codex_home: Path) -> dict[str, Any]:
    """Read non-secret install metadata maintained by Codex itself."""
    data = read_json(codex_home / "version.json", default={}) or {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, (str, int, float, bool))}


def managed_files(codex_home: Path) -> list[ManagedFile]:
    """List the only Codex files this application may back up or edit."""
    files: list[ManagedFile] = []
    config = codex_home / "config.toml"
    if config.exists():
        files.append(ManagedFile("config.toml", "config", "default"))
    instructions = codex_home / "AGENTS.md"
    if instructions.exists():
        files.append(ManagedFile("AGENTS.md", "instructions", "AGENTS.md"))
    try:
        entries = sorted(codex_home.iterdir(), key=lambda p: p.name)
    except OSError:
        entries = []
    for entry in entries:
        if entry.is_file() and entry.name.endswith(".config.toml"):
            name = entry.name[: -len(".config.toml")]
            if PROFILE_NAME_RE.match(name):
                files.append(ManagedFile(entry.name, "profile", name))
    agents_dir = codex_home / "agents"
    try:
        agent_entries = sorted(agents_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        agent_entries = []
    for entry in agent_entries:
        if entry.is_file() and entry.name.endswith(".toml") and AGENT_FILENAME_RE.match(entry.name):
            files.append(ManagedFile(f"agents/{entry.name}", "agent", entry.stem))
    return files


def profile_path(codex_home: Path, name: str) -> Path:
    if not PROFILE_NAME_RE.match(name):
        raise CodexEnvironmentError(
            "Profile names may contain only letters, numbers, hyphens and underscores (1-64 characters)."
        )
    if name == "default":
        raise CodexEnvironmentError("'default' is reserved for the base config.toml configuration.")
    return codex_home / f"{name}.config.toml"


def agent_path(codex_home: Path, filename: str) -> Path:
    filename = filename if filename.endswith(".toml") else f"{filename}.toml"
    if not AGENT_FILENAME_RE.match(filename):
        raise CodexEnvironmentError(
            "Agent file names may contain only letters, numbers, hyphens and underscores, with a .toml suffix."
        )
    return codex_home / "agents" / filename


def validate_profile_name(name: str) -> str:
    name = name.strip()
    if name == "default":
        raise CodexEnvironmentError("'default' is reserved for the base config.toml configuration.")
    if not PROFILE_NAME_RE.match(name):
        raise CodexEnvironmentError(
            "Profile names may contain only letters, numbers, hyphens and underscores (1-64 characters)."
        )
    return name


def validate_agent_name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > 64 or not re.match(r"^[A-Za-z0-9_-]+$", name):
        raise CodexEnvironmentError("Agent names may contain only letters, numbers, hyphens and underscores (1-64 characters).")
    return name
