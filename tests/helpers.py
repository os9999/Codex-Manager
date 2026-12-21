"""Shared fixtures for the Codex Manager unit test suite.

Everything runs against temporary directories. Tests never touch the real
``~/.codex``, never start a real ``codex app-server`` and never invoke model
inference. A fake AppServer client and fake Codex installation are injected.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from codex_manager.codex_env import CodexInstallation  # noqa: E402
from codex_manager.paths import AppPaths  # noqa: E402


SAMPLE_CONFIG = '''# User-authored base config. Keep this comment and layout.
model = "gpt-6.2-sol"
model_reasoning_effort = "medium"
service_tier = "default"
model_verbosity = "low"

[agents]
enabled = true
max_concurrent_threads_per_session = 3
default_subagent_model = "gpt-6-luna"
default_subagent_reasoning_effort = "low"

[mcp_servers.node_repl]
command = "/usr/bin/true"
args = []
startup_timeout_sec = 10
'''

SAMPLE_PROFILE = '''# Profile layer for routine work.
model = "gpt-6.2-sol"  # inline comment preserved
model_reasoning_effort = "medium"
model_verbosity = "low"
service_tier = "default"
'''

SAMPLE_AGENT = '''name = "implementer"
description = "Routine worker"
model = "gpt-6-luna"
model_reasoning_effort = "low"
developer_instructions = """
Implement the requested change.
"""
'''


def model_def(
    model_id: str,
    *,
    hidden: bool = False,
    upgrade: str | None = None,
    levels: tuple[str, ...] = ("low", "medium", "high", "xhigh"),
    default_effort: str = "medium",
    is_default: bool = False,
    display_name: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": model_id,
        "displayName": display_name or model_id,
        "description": f"Test model {model_id}",
        "defaultReasoningEffort": default_effort,
        "supportedReasoningEfforts": [{"reasoningEffort": level, "description": level} for level in levels],
        "hidden": hidden,
        "isDefault": is_default,
        "supportsVerbosity": True,
        "inputModalities": ["text"],
        "serviceTiers": [{"id": "default", "name": "Default"}],
    }
    if upgrade:
        item["upgrade"] = {"model": upgrade, "reasoningEffort": "low"}
    return item


DEFAULT_MODELS = [
    model_def("gpt-6.2-sol", is_default=True),
    model_def("gpt-6-luna", levels=("low", "medium", "high")),
    model_def("gpt-6.1-terra", levels=("low", "medium", "high")),
    model_def("gpt-5.6-terra", hidden=True, upgrade="gpt-6.1-terra", levels=("low", "medium", "high")),
]

SAMPLE_RATE_LIMITS = {
    "rateLimits": {
        "limitId": "codex",
        "planType": "plus",
        "primary": {"usedPercent": 100.0, "windowDurationMins": 300, "resetsAt": 1797860419},
        "secondary": {"usedPercent": 90.0, "windowDurationMins": 10080, "resetsAt": 1798326958},
        "credits": {"hasCredits": False, "unlimited": False, "balance": "123.45"},
        "rateLimitReachedType": "primary_limit",
    },
    "rateLimitsByLimitId": {
        "codex": {
            "limitId": "codex",
            "planType": "plus",
            "primary": {"usedPercent": 100.0, "windowDurationMins": 300},
            "ordinaryUsageAllowed": False,
        }
    },
    "ordinaryUsageAllowed": False,
    "rateLimitResetCredits": {"availableCount": 0, "credits": [{"id": "secret-credit"}]},
    "accountId": "acct-should-not-leak",
    "email": "person@example.com",
}

SAMPLE_USAGE = {
    "summary": {
        "lifetimeTokens": 1234567,
        "peakDailyTokens": 200000,
        "longestRunningTurnSec": 512,
        "currentStreakDays": 4,
        "longestStreakDays": 11,
    },
    "dailyUsageBuckets": [
        {"startDate": "2026-12-19", "tokens": 100000},
        {"startDate": "2026-12-20", "tokens": 150000},
    ],
    "accountId": "acct-should-not-leak",
    "email": "person@example.com",
}

SAMPLE_ACCOUNT = {
    "account": {"type": "chatgpt", "planType": "plus", "email": "person@example.com", "accountId": "acct-should-not-leak"},
    "requiresOpenaiAuth": True,
    "email": "person@example.com",
}

SAMPLE_MCP = {
    "data": [
        {
            "name": "node_repl",
            "status": "ready",
            "authStatus": "not_required",
            "tools": {"list": [{"name": "tool_a"}], "raw": {"token": "secret"}},
            "env": {"API_KEY": "secret"},
        },
        {"name": "codex-security", "status": "ready", "secret": "nope"},
    ]
}

SAMPLE_REQUIREMENTS = {
    "requirements": [
        {"name": "allowedApprovalPolicies", "value": ["on-request", "never"]},
        {"name": "allowedSandboxModes", "value": ["read-only", "workspace-write"]},
    ],
    "featureRequirements": {},
}


class FakeClient:
    """In-memory AppServer stand-in recording only read-only metadata calls."""

    def __init__(
        self,
        *,
        models: list[dict[str, Any]] | None = None,
        models_pages: list[list[dict[str, Any]]] | None = None,
        rate_limits: dict[str, Any] | None = None,
        usage: dict[str, Any] | None = None,
        account: dict[str, Any] | None = None,
        mcp: dict[str, Any] | None = None,
        requirements: dict[str, Any] | None = None,
        start_error: Exception | None = None,
        models_error: Exception | None = None,
        rate_error: Exception | None = None,
        usage_error: Exception | None = None,
        mcp_error: Exception | None = None,
        requirements_error: Exception | None = None,
    ):
        self.models = list(DEFAULT_MODELS if models is None else models)
        self.models_pages = models_pages
        self.rate_limits = SAMPLE_RATE_LIMITS if rate_limits is None else rate_limits
        self.usage = SAMPLE_USAGE if usage is None else usage
        self.account = SAMPLE_ACCOUNT if account is None else account
        self.mcp = SAMPLE_MCP if mcp is None else mcp
        self.requirements = SAMPLE_REQUIREMENTS if requirements is None else requirements
        self.start_error = start_error
        self.models_error = models_error
        self.rate_error = rate_error
        self.usage_error = usage_error
        self.mcp_error = mcp_error
        self.requirements_error = requirements_error
        self.started = False
        self.closed = False
        self.calls: list[str] = []
        self.page_requests: list[tuple[str | None, int | None]] = []

    def start(self) -> "FakeClient":
        self.calls.append("start")
        if self.start_error is not None:
            raise self.start_error
        self.started = True
        return self

    def close(self) -> None:
        self.calls.append("close")
        self.closed = True

    def fetch_all_models(self, *, page_limit: int = 100, max_pages: int = 100) -> list[dict[str, Any]]:
        self.calls.append("model/list")
        self.page_requests.append((None, page_limit))
        if self.models_error is not None:
            raise self.models_error
        if self.models_pages is not None:
            out: list[dict[str, Any]] = []
            for page in self.models_pages[:max_pages]:
                out.extend(page)
            return out
        return list(self.models)

    def read_rate_limits(self) -> dict[str, Any]:
        self.calls.append("account/rateLimits/read")
        if self.rate_error is not None:
            raise self.rate_error
        return self.rate_limits

    def read_usage(self) -> dict[str, Any]:
        self.calls.append("account/usage/read")
        if self.usage_error is not None:
            raise self.usage_error
        return self.usage

    def read_account(self, *, refresh_token: bool = False) -> dict[str, Any]:
        assert refresh_token is False
        self.calls.append("account/read")
        return self.account

    def read_mcp_status(self) -> dict[str, Any]:
        self.calls.append("mcpServerStatus/list")
        if self.mcp_error is not None:
            raise self.mcp_error
        return self.mcp

    def read_requirements(self) -> dict[str, Any]:
        self.calls.append("configRequirements/read")
        if self.requirements_error is not None:
            raise self.requirements_error
        return self.requirements


class Sandbox:
    """Isolated Codex home + application data directory for one test."""

    def __init__(self, *, with_profiles: bool = True):
        self.root = Path(tempfile.mkdtemp(prefix="cm-test-"))
        self.home = self.root / "home"
        self.codex_home = self.root / "codex"
        (self.codex_home / "agents").mkdir(parents=True)
        self.home.mkdir()
        (self.codex_home / "config.toml").write_text(SAMPLE_CONFIG, encoding="utf-8")
        if with_profiles:
            (self.codex_home / "balanced.config.toml").write_text(SAMPLE_PROFILE, encoding="utf-8")
            (self.codex_home / "economy.config.toml").write_text(
                'model = "gpt-6-luna"\nmodel_reasoning_effort = "low"\nmodel_verbosity = "low"\nservice_tier = "default"\n',
                encoding="utf-8",
            )
            (self.codex_home / "agents" / "implementer.toml").write_text(SAMPLE_AGENT, encoding="utf-8")
        # Credential files that must never be copied or read by the manager.
        (self.codex_home / "auth.json").write_text('{"token": "super-secret-auth-token"}', encoding="utf-8")
        (self.codex_home / "credentials.json").write_text('{"api_key": "sk-should-not-copy"}', encoding="utf-8")
        (self.codex_home / "unrelated.txt").write_text("keep me\n", encoding="utf-8")
        self.paths = AppPaths(
            data_dir=self.home / ".local" / "share" / "codex-manager",
            config_dir=self.home / ".config" / "codex-manager",
            state_dir=self.home / ".local" / "state" / "codex-manager",
            runtime_dir=self.root / "run" / "codex-manager",
            cache_dir=self.home / ".cache" / "codex-manager",
            codex_home=self.codex_home,
        )

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def snapshot_managed(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for rel in ("config.toml", "balanced.config.toml", "economy.config.toml", "agents/implementer.toml"):
            path = self.codex_home / rel
            if path.is_file():
                out[rel] = path.read_text(encoding="utf-8")
        return out

    def installation(self) -> CodexInstallation:
        return CodexInstallation(
            path=Path("/bin/true"),
            resolved_path=Path("/bin/true"),
            version="0.0.0-test",
            raw_version="codex-cli 0.0.0-test",
            source="test fixture",
        )

    def engine(self, client: Any = None, *, with_installation: bool = True):
        from codex_manager.engine import CodexManagerEngine

        client_obj = client if client is not None else FakeClient()
        factory_calls: list[dict[str, Any]] = []

        def factory(*args: Any, **kwargs: Any) -> Any:
            factory_calls.append({"args": args, "kwargs": kwargs})
            target = client_obj
            if callable(target) and not hasattr(target, "fetch_all_models"):
                target = target()
            return target

        installation = self.installation() if with_installation else None
        engine = CodexManagerEngine(
            self.paths,
            client_factory=factory,
            discovery=lambda *a, **k: installation,
        )
        engine._test_factory_calls = factory_calls  # type: ignore[attr-defined]
        engine._test_client = client_obj  # type: ignore[attr-defined]
        return engine


class TempCase(unittest.TestCase):
    """Base test case with an isolated sandbox and clean app paths."""

    with_profiles = True

    def setUp(self) -> None:
        self.sb = Sandbox(with_profiles=self.with_profiles)
        self.addCleanup(self.sb.cleanup)
