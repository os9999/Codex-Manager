"""Optional, explicitly authorized, bounded active benchmarking.

Benchmarking is **disabled by default** and requires both ``benchmark_enabled``
and ``benchmark_authorized`` settings.  It invokes the user's existing Codex
authentication against a tiny deterministic local case set, in a temporary
directory, with a read-only sandbox, no user config and no persisted session.
Hard caps (runs/day and token budget) are enforced before and after each call.

Because live inference consumes the user's ChatGPT allowance, Codex Manager
never enables this automatically, never retries an exhausted allowance, and
never invokes it during Check Now, background maintenance, startup or tests.
"""

from __future__ import annotations

import contextlib
import json
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .codex_env import codex_environment
from .db import Database
from .redaction import redact_text, safe_error
from .settings import AppSettings
from .util import CodexManagerError, now_iso, run_command

CASES_PATH = Path(__file__).parent / "resources" / "benchmark_cases.json"


class BenchmarkError(CodexManagerError):
    pass


class BenchmarkDisabled(BenchmarkError):
    pass


class BenchmarkBudgetReached(BenchmarkError):
    pass


def load_cases() -> list[dict[str, Any]]:
    try:
        data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkError(f"Benchmark cases unavailable: {exc}") from exc
    cases = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        if not all(isinstance(item.get(k), str) and item[k] for k in ("id", "role_category", "prompt", "verify_regex")):
            continue
        cases.append(item)
    return cases


def cases_for_role(role_category: str | None = None) -> list[dict[str, Any]]:
    cases = load_cases()
    if role_category:
        matching = [c for c in cases if c["role_category"] == role_category]
        return matching or cases
    return cases


@dataclass
class BenchmarkResult:
    run_at: str
    model: str
    reasoning_effort: str
    role_category: str
    case_id: str
    success: bool
    completed: bool
    verification_pass: bool
    duration_ms: int
    tokens: int | None
    quality_score: float
    notes: str = ""

    def to_record(self) -> dict[str, Any]:
        return {
            "run_at": self.run_at,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "role_category": self.role_category,
            "case_id": self.case_id,
            "success": self.success,
            "completed": self.completed,
            "verification_pass": self.verification_pass,
            "rework_count": 0,
            "duration_ms": self.duration_ms,
            "credits_micros": None,
            "tokens": self.tokens,
            "quality_score": self.quality_score,
            "notes": self.notes,
        }


def parse_exec_json(output: str) -> tuple[str, int | None, str]:
    """Extract final agent message, total tokens and any error from JSONL."""
    final_text = ""
    tokens: int | None = None
    error_text = ""
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        event_type = event.get("type") or event.get("method") or ""
        item = event.get("item") if isinstance(event.get("item"), dict) else None
        if item and (event_type == "item.completed" or item.get("type") == "agent_message"):
            text = item.get("text")
            if isinstance(text, str) and text.strip():
                final_text = text.strip()
        elif event_type in ("error", "turn.failed"):
            message = event.get("message") or event.get("error")
            if isinstance(message, dict):
                message = message.get("message")
            if message:
                error_text = redact_text(str(message))
        usage = event.get("usage")
        if isinstance(usage, dict):
            total = usage.get("total_tokens", usage.get("totalTokens"))
            if isinstance(total, (int, float)):
                tokens = int(total)
            else:
                parts = [usage.get(k) for k in ("input_tokens", "cached_input_tokens", "output_tokens")]
                nums = [int(p) for p in parts if isinstance(p, (int, float))]
                if nums:
                    # input_tokens in Codex usage events usually already includes cached tokens.
                    tokens = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0)) if isinstance(usage.get("input_tokens"), (int, float)) else sum(nums)
        # Some builds report a top-level result message without JSON events.
        if event_type == "result" and isinstance(event.get("result"), str) and not final_text:
            final_text = event["result"].strip()
    return final_text, tokens, error_text


def enforce_benchmark_policy(db: Database, settings: AppSettings) -> None:
    if not (settings.benchmark_enabled and settings.benchmark_authorized):
        raise BenchmarkDisabled(
            "Active benchmarking is disabled. Enable both 'benchmark_enabled' and 'benchmark_authorized' in Settings, "
            "and confirm you have remaining ChatGPT allowance."
        )
    runs_today = db.benchmarks_today_count()
    if runs_today >= int(settings.benchmark_max_runs_per_day):
        raise BenchmarkBudgetReached(
            f"Daily benchmark run cap reached ({runs_today}/{settings.benchmark_max_runs_per_day})."
        )
    today = now_iso()[:10]
    tokens_today = int(
        db.scalar("SELECT COALESCE(SUM(tokens), 0) FROM benchmarks WHERE run_at LIKE ?", (today + "%",)) or 0
    )
    if tokens_today >= int(settings.benchmark_budget_tokens):
        raise BenchmarkBudgetReached(
            f"Daily benchmark token budget reached ({tokens_today}/{settings.benchmark_budget_tokens})."
        )


def run_benchmark_case(
    executable: str | Path,
    codex_home: Path,
    db: Database,
    settings: AppSettings,
    *,
    model: str,
    reasoning_effort: str,
    case: dict[str, Any],
    role_category: str | None = None,
    timeout: float = 120.0,
) -> BenchmarkResult:
    """Run one bounded benchmark case through ``codex exec``.

    This is the only code path in Codex Manager that can consume model
    allowance.  It is never called by maintenance, checks or tests.
    """
    enforce_benchmark_policy(db, settings)
    if not model:
        raise BenchmarkError("A model id is required for benchmarking.")
    started = time.monotonic()
    workdir = Path(tempfile.mkdtemp(prefix="codex-manager-benchmark-"))
    env = codex_environment(Path(codex_home))
    argv = [
        str(executable),
        "exec",
        "--json",
        "--ephemeral",
        "--ignore-user-config",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--color",
        "never",
        "-C",
        str(workdir),
        "--model",
        model,
        "-c",
        f"model_reasoning_effort={json.dumps(reasoning_effort)}",
        "--",
        str(case["prompt"]),
    ]
    try:
        result = run_command(argv, timeout=timeout, env=env, cwd=workdir)
    finally:
        with contextlib.suppress(OSError):
            for child in workdir.iterdir():
                if child.is_file() or child.is_symlink():
                    child.unlink()
            workdir.rmdir()
    duration_ms = int((time.monotonic() - started) * 1000)
    final_text, tokens, event_error = parse_exec_json(result.stdout)
    if not final_text:
        # Fall back to plain stdout last non-empty line only when JSON events
        # were absent; this keeps parsing robust across Codex versions.
        plain = [line.strip() for line in result.stdout.splitlines() if line.strip() and not line.lstrip().startswith("{")]
        if plain:
            final_text = plain[-1]
    completed = result.returncode == 0 and bool(final_text)
    verified = False
    if completed:
        try:
            verified = re.search(str(case["verify_regex"]), final_text) is not None
        except re.error:
            verified = False
    notes_parts = []
    if result.timed_out:
        notes_parts.append("timed out")
    if result.returncode != 0:
        notes_parts.append(f"exit {result.returncode}")
    if event_error:
        notes_parts.append(event_error[:200])
    elif result.returncode != 0 and result.stderr:
        notes_parts.append(redact_text(" ".join(result.stderr.split()))[:200])
    if not final_text and not notes_parts:
        notes_parts.append("no final message parsed")
    outcome = BenchmarkResult(
        run_at=now_iso(),
        model=model,
        reasoning_effort=reasoning_effort,
        role_category=role_category or str(case["role_category"]),
        case_id=str(case["id"]),
        success=bool(completed and verified),
        completed=completed,
        verification_pass=verified,
        duration_ms=duration_ms,
        tokens=tokens,
        quality_score=1.0 if completed and verified else 0.0,
        notes="; ".join(notes_parts),
    )
    db.add_benchmark(outcome.to_record())
    db.add_event(
        "info" if outcome.success else "warning",
        "benchmark",
        "Benchmark case completed" if outcome.success else "Benchmark case failed verification",
        f"{model} @ {reasoning_effort} · {case['id']} · {duration_ms} ms"
        + (f" · {tokens} tokens" if tokens is not None else " · token count unavailable"),
        {"model": model, "effort": reasoning_effort, "case_id": case["id"], "verified": verified},
    )
    return outcome


def run_role_suite(
    executable: str | Path,
    codex_home: Path,
    db: Database,
    settings: AppSettings,
    *,
    model: str,
    reasoning_effort: str,
    role_category: str,
) -> list[BenchmarkResult]:
    results: list[BenchmarkResult] = []
    for case in cases_for_role(role_category):
        enforce_benchmark_policy(db, settings)
        results.append(
            run_benchmark_case(
                executable,
                codex_home,
                db,
                settings,
                model=model,
                reasoning_effort=reasoning_effort,
                case=case,
                role_category=role_category,
            )
        )
    return results
