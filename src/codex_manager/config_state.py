"""Read-only model of the managed Codex configuration surface.

This module parses the base ``config.toml``, profile layer files
(``<name>.config.toml``), custom subagent files (``agents/<name>.toml``) and
known subagent defaults.  It never writes files; edits go through the
transaction engine.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .codex_env import ManagedFile, managed_files
from .util import now_iso, read_json, sha256_text


# Sensible default classification of the managed targets into role categories.
# Unknown user profiles/agents are classified by name heuristics below and can
# be overridden by the caller.
ROLE_CATEGORY_BY_TARGET: dict[str, str] = {
    "base:default": "general_primary_reasoning",
    "profile:economy": "lightweight_mechanical",
    "profile:efficient": "routine_implementation",
    "profile:balanced": "general_primary_reasoning",
    "profile:precision": "complex_specialist_reasoning",
    "profile:maximum-quality": "complex_specialist_reasoning",
    "agent:mechanical": "lightweight_mechanical",
    "agent:researcher": "research_exploration",
    "agent:implementer": "routine_implementation",
    "agent:debugger": "debugging",
    "agent:reviewer": "review_verification",
    "agent:specialist": "complex_specialist_reasoning",
    "subagent:default": "research_exploration",
}

_ROLE_HINTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"econom|cheap|fast|mechanical|lint|format"), "lightweight_mechanical"),
    (re.compile(r"research|explor|search|read|scan|gather|summary"), "research_exploration"),
    (re.compile(r"implement|routine|coder|coding|builder|worker"), "routine_implementation"),
    (re.compile(r"debug|fix|triage|diagnos"), "debugging"),
    (re.compile(r"review|verif|audit|test|qa|security"), "review_verification"),
    (re.compile(r"max|precis|expert|special|architect|complex|deep"), "complex_specialist_reasoning"),
    (re.compile(r"balance|general|default|base"), "general_primary_reasoning"),
)


def classify_target(target_id: str, name: str = "") -> str:
    if target_id in ROLE_CATEGORY_BY_TARGET:
        return ROLE_CATEGORY_BY_TARGET[target_id]
    text = f"{target_id} {name}".lower()
    for pattern, category in _ROLE_HINTS:
        if pattern.search(text):
            return category
    if target_id.startswith("profile:"):
        return "general_primary_reasoning"
    if target_id.startswith("agent:"):
        return "routine_implementation"
    return "general_primary_reasoning"


@dataclass
class ConfigFileState:
    relative_path: str
    kind: str  # config | profile | agent | instructions
    name: str
    exists: bool
    text: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    sha256: str | None = None
    error: str = ""
    mtime_ns: int | None = None

    @property
    def parse_ok(self) -> bool:
        return self.exists and not self.error

    def get_path(self, path: tuple[str, ...], default: Any = None) -> Any:
        cursor: Any = self.data
        for part in path:
            if not isinstance(cursor, dict) or part not in cursor:
                return default
            cursor = cursor[part]
        return cursor

    def public(self) -> dict[str, Any]:
        return {
            "relative_path": self.relative_path,
            "kind": self.kind,
            "name": self.name,
            "exists": self.exists,
            "sha256": self.sha256,
            "error": self.error,
        }


@dataclass
class TargetState:
    target_id: str
    target_type: str  # base | profile | agent | subagent_default
    name: str
    display_name: str
    relative_path: str
    role_category: str
    model: str
    reasoning_effort: str
    verbosity: str
    service_tier: str
    model_path: tuple[str, ...]
    effort_path: tuple[str, ...]
    verbosity_path: tuple[str, ...] | None = None
    service_tier_path: tuple[str, ...] | None = None
    description: str = ""
    developer_instructions: str = ""  # not shown in UI/exports; used for metadata counts only
    instructions_bytes: int = 0
    parse_error: str = ""

    @property
    def current(self) -> dict[str, str]:
        return {
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "verbosity": self.verbosity,
            "service_tier": self.service_tier,
        }

    def public(self) -> dict[str, Any]:
        return {
            "target_id": self.target_id,
            "target_type": self.target_type,
            "name": self.name,
            "display_name": self.display_name,
            "relative_path": self.relative_path,
            "role_category": self.role_category,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "verbosity": self.verbosity,
            "service_tier": self.service_tier,
            "description": self.description,
            "instructions_bytes": self.instructions_bytes,
            "parse_error": self.parse_error,
        }


@dataclass
class ConfigState:
    codex_home: Path
    loaded_at: str = field(default_factory=now_iso)
    files: dict[str, ConfigFileState] = field(default_factory=dict)
    targets: dict[str, TargetState] = field(default_factory=dict)
    agents_md_present: bool = False
    agents_md_bytes: int = 0
    invalid_files: list[str] = field(default_factory=list)
    migrations: list[str] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        return {
            "loaded_at": self.loaded_at,
            "codex_home": str(self.codex_home),
            "files": [f.public() for f in self.files.values()],
            "targets": [t.public() for t in self.targets.values()],
            "agents_md_present": self.agents_md_present,
            "agents_md_bytes": self.agents_md_bytes,
            "invalid_files": self.invalid_files,
        }


def _load_file(codex_home: Path, managed: ManagedFile) -> ConfigFileState:
    path = codex_home / managed.relative_path
    state = ConfigFileState(
        relative_path=managed.relative_path,
        kind=managed.kind,
        name=managed.name,
        exists=path.is_file(),
    )
    if not state.exists:
        return state
    try:
        raw = path.read_bytes()
        state.mtime_ns = path.stat().st_mtime_ns
        state.sha256 = hashlib.sha256(raw).hexdigest()
        state.text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        state.error = f"{type(exc).__name__}: {exc}"
        return state
    if managed.kind == "instructions":
        return state
    try:
        parsed = tomllib.loads(state.text)
    except tomllib.TOMLDecodeError as exc:
        state.error = f"Invalid TOML: {exc}"
        return state
    if not isinstance(parsed, dict):
        state.error = "TOML root is not a table"
        return state
    state.data = parsed
    return state


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def load_config_state(codex_home: Path, *, include_instructions: bool = True) -> ConfigState:
    codex_home = Path(codex_home)
    state = ConfigState(codex_home=codex_home)
    managed = managed_files(codex_home)
    for item in managed:
        if item.kind == "instructions" and not include_instructions:
            continue
        file_state = _load_file(codex_home, item)
        state.files[item.relative_path] = file_state
        if item.kind == "instructions":
            state.agents_md_present = file_state.exists
            state.agents_md_bytes = len(file_state.text.encode("utf-8")) if file_state.exists else 0
        elif file_state.error:
            state.invalid_files.append(item.relative_path)

    # Ensure a config.toml entry exists even when absent from disk.
    if "config.toml" not in state.files:
        state.files["config.toml"] = ConfigFileState("config.toml", "config", "default", False)

    base = state.files["config.toml"]
    if base.exists and base.parse_ok:
        state.targets["base:default"] = TargetState(
            target_id="base:default",
            target_type="base",
            name="default",
            display_name="Base configuration",
            relative_path="config.toml",
            role_category=classify_target("base:default"),
            model=_str(base.get_path(("model",))),
            reasoning_effort=_str(base.get_path(("model_reasoning_effort",))),
            verbosity=_str(base.get_path(("model_verbosity",))),
            service_tier=_str(base.get_path(("service_tier",))),
            model_path=("model",),
            effort_path=("model_reasoning_effort",),
            verbosity_path=("model_verbosity",),
            service_tier_path=("service_tier",),
        )
        agents_table = base.get_path(("agents",), {})
        if isinstance(agents_table, dict) and (
            "default_subagent_model" in agents_table or "default_subagent_reasoning_effort" in agents_table
        ):
            state.targets["subagent:default"] = TargetState(
                target_id="subagent:default",
                target_type="subagent_default",
                name="default",
                display_name="Default subagent",
                relative_path="config.toml",
                role_category=classify_target("subagent:default"),
                model=_str(agents_table.get("default_subagent_model")),
                reasoning_effort=_str(agents_table.get("default_subagent_reasoning_effort")),
                verbosity="",
                service_tier="",
                model_path=("agents", "default_subagent_model"),
                effort_path=("agents", "default_subagent_reasoning_effort"),
            )

    for rel, file_state in state.files.items():
        if file_state.kind not in ("profile", "agent") or not file_state.parse_ok:
            continue
        prefix = "profile" if file_state.kind == "profile" else "agent"
        target_id = f"{prefix}:{file_state.name}"
        target_type = "profile" if prefix == "profile" else "agent"
        display = (
            file_state.name.replace("-", " ").replace("_", " ").title()
            if file_state.kind == "profile"
            else file_state.name
        )
        developer = file_state.get_path(("developer_instructions",), "")
        state.targets[target_id] = TargetState(
            target_id=target_id,
            target_type=target_type,
            name=file_state.name,
            display_name=display,
            relative_path=rel,
            role_category=classify_target(target_id, file_state.name),
            model=_str(file_state.get_path(("model",))),
            reasoning_effort=_str(file_state.get_path(("model_reasoning_effort",))),
            verbosity=_str(file_state.get_path(("model_verbosity",))),
            service_tier=_str(file_state.get_path(("service_tier",))),
            model_path=("model",),
            effort_path=("model_reasoning_effort",),
            verbosity_path=("model_verbosity",),
            service_tier_path=("service_tier",),
            description=_str(file_state.get_path(("description",))),
            developer_instructions=developer if isinstance(developer, str) else "",
            instructions_bytes=len(developer.encode("utf-8")) if isinstance(developer, str) else 0,
            parse_error=file_state.error,
        )
    return state


def target_public_list(state: ConfigState, *, target_type: str | None = None) -> list[dict[str, Any]]:
    result = []
    for target in state.targets.values():
        if target_type and target.target_type != target_type:
            continue
        result.append(target.public())
    return result


def effective_agent_defaults(state: ConfigState) -> dict[str, str]:
    """Resolve base fallback values for subagents without explicit overlays."""
    base = state.targets.get("base:default")
    defaults = state.targets.get("subagent:default")
    model = defaults.model if defaults and defaults.model else (base.model if base else "")
    effort = defaults.reasoning_effort if defaults and defaults.reasoning_effort else (base.reasoning_effort if base else "")
    return {"model": model, "reasoning_effort": effort}


def compute_config_changes(before: ConfigState, after: ConfigState) -> list[dict[str, Any]]:
    """Summarize observable target-level changes between two reloads."""
    changes: list[dict[str, Any]] = []
    before_files = set(before.files)
    after_files = set(after.files)
    for path in sorted(before_files ^ after_files):
        changes.append({"kind": "file_added" if path in after_files else "file_removed", "file": path})
    for path in sorted(before_files & after_files):
        a, b = before.files[path], after.files[path]
        if a.sha256 != b.sha256:
            changes.append({"kind": "file_changed", "file": path})
    for tid in sorted(set(before.targets) & set(after.targets)):
        a, b = before.targets[tid], after.targets[tid]
        if a.current != b.current:
            changed = {k: {"before": a.current[k], "after": b.current[k]} for k in a.current if a.current[k] != b.current[k]}
            changes.append({"kind": "target_changed", "target": tid, "fields": changed})
    return changes


def load_cached_startup_metadata(codex_home: Path) -> dict[str, Any]:
    data = read_json(Path(codex_home) / "version.json", default={}) or {}
    return data if isinstance(data, dict) else {}
