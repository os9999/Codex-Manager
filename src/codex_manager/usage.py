"""Measured usage and rate-limit signals from the native Codex protocol.

Only whitelisted, non-secret metadata leaves this module: account identifiers,
e-mail addresses, workspace routing and credit balances are discarded at the
sanitization boundary.  Usage totals are *measured* as reported by
``account/usage/read``; per-model attribution is not provided by the protocol
and is therefore never fabricated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .db import Database
from .protocol import AppServerClient, AppServerError
from .redaction import safe_error
from .util import epoch_to_iso, now_iso

USAGE_SOURCE = "app-server:account/usage/read"
SUMMARY_KEYS = (
    "lifetimeTokens",
    "peakDailyTokens",
    "longestRunningTurnSec",
    "currentStreakDays",
    "longestStreakDays",
)


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    return None


def _float_or_none(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def sanitize_window(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    used = _float_or_none(raw.get("usedPercent"))
    if used is None:
        return None
    used = max(0.0, min(100.0, used))
    resets_at = _int_or_none(raw.get("resetsAt"))
    window = _int_or_none(raw.get("windowDurationMins"))
    return {
        "usedPercent": used,
        "remainingPercent": max(0.0, 100.0 - used),
        "windowDurationMins": window,
        "resetsAt": resets_at,
        "resetsAtIso": epoch_to_iso(resets_at),
    }


def sanitize_limit(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    limit: dict[str, Any] = {}
    for key in ("limitId", "limitName", "planType", "rateLimitReachedType"):
        if isinstance(raw.get(key), str):
            limit[key] = raw[key]
    for key in ("ordinaryUsageAllowed", "spendControlReached"):
        if isinstance(raw.get(key), bool):
            limit[key] = raw[key]
    for key in ("primary", "secondary"):
        window = sanitize_window(raw.get(key))
        if window is not None:
            limit[key] = window
    credits = raw.get("credits")
    if isinstance(credits, dict):
        entry: dict[str, Any] = {}
        if isinstance(credits.get("hasCredits"), bool):
            entry["hasCredits"] = credits["hasCredits"]
        if isinstance(credits.get("unlimited"), bool):
            entry["unlimited"] = credits["unlimited"]
        # Deliberately omit balance.
        if entry:
            limit["credits"] = entry
    return limit


def sanitize_rate_limits(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """Keep only rate-limit fields; drop account ids, upsell and identifiers."""
    if not isinstance(raw, dict):
        return None
    result: dict[str, Any] = {}
    if isinstance(raw.get("ordinaryUsageAllowed"), bool):
        result["ordinaryUsageAllowed"] = raw["ordinaryUsageAllowed"]
    primary = sanitize_limit(raw.get("rateLimits"))
    if primary:
        result["rateLimits"] = primary
    by_id_raw = raw.get("rateLimitsByLimitId")
    if isinstance(by_id_raw, dict):
        by_id: dict[str, Any] = {}
        for key, value in by_id_raw.items():
            if not isinstance(key, str):
                continue
            sanitized = sanitize_limit(value)
            if sanitized:
                by_id[key] = sanitized
        if by_id:
            result["rateLimitsByLimitId"] = by_id
    reset = raw.get("rateLimitResetCredits")
    if isinstance(reset, dict):
        count = _int_or_none(reset.get("availableCount"))
        if count is not None:
            result["rateLimitResetCredits"] = {"availableCount": count}
    return result


def sanitize_account(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """Reduce account/read to authentication type and plan; never PII."""
    if not isinstance(raw, dict):
        return None
    account = raw.get("account") if isinstance(raw.get("account"), dict) else {}
    result: dict[str, Any] = {}
    for source, key, target in (
        (account, "type", "authType"),
        (account, "planType", "planType"),
        (raw, "requiresOpenaiAuth", "requiresOpenaiAuth"),
    ):
        if isinstance(source.get(key), (str, bool)):
            result[target] = source[key]
    return result or None


def sanitize_usage(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary_raw = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    summary: dict[str, int] = {}
    for key in SUMMARY_KEYS:
        value = _int_or_none(summary_raw.get(key))
        if value is not None:
            summary[key] = value
    buckets: list[dict[str, Any]] = []
    for item in raw.get("dailyUsageBuckets") or []:
        if not isinstance(item, dict):
            continue
        date = item.get("startDate")
        tokens = _int_or_none(item.get("tokens"))
        if isinstance(date, str) and len(date) == 10 and tokens is not None and tokens >= 0:
            buckets.append({"date": date, "tokens": tokens})
    buckets.sort(key=lambda b: b["date"])
    return {
        "summary": summary,
        "dailyUsageBuckets": buckets,
        "modelAttributionAvailable": False,
    }


def derive_usage_metrics(usage: dict[str, Any] | None) -> dict[str, Any]:
    """Compute reproducible aggregates from measured daily buckets."""
    if not isinstance(usage, dict):
        return {}
    buckets = usage.get("dailyUsageBuckets") or []
    totals = [int(b["tokens"]) for b in buckets if isinstance(b.get("tokens"), int)]
    summary = usage.get("summary") or {}
    peak_bucket = max(buckets, key=lambda b: b["tokens"]) if buckets else None
    return {
        "bucket_count": len(buckets),
        "bucket_total_tokens": sum(totals),
        "bucket_peak_tokens": peak_bucket["tokens"] if peak_bucket else None,
        "bucket_peak_date": peak_bucket["date"] if peak_bucket else None,
        "bucket_avg_tokens": round(sum(totals) / len(totals), 2) if totals else None,
        "first_bucket_date": buckets[0]["date"] if buckets else None,
        "last_bucket_date": buckets[-1]["date"] if buckets else None,
        "lifetime_tokens": summary.get("lifetimeTokens"),
        "measured": True,
    }


@dataclass
class UsageSnapshot:
    captured_at: str = field(default_factory=now_iso)
    source: str = USAGE_SOURCE
    rate: dict[str, Any] | None = None
    usage: dict[str, Any] | None = None
    account: dict[str, Any] | None = None
    error: str = ""
    error_kind: str = ""
    rate_error: str = ""
    usage_error: str = ""
    account_error: str = ""

    @property
    def ok(self) -> bool:
        return self.rate is not None or self.usage is not None

    @property
    def ordinary_usage_allowed(self) -> bool | None:
        if isinstance(self.rate, dict) and isinstance(self.rate.get("ordinaryUsageAllowed"), bool):
            return self.rate["ordinaryUsageAllowed"]
        return None

    def to_record(self) -> dict[str, Any]:
        return {
            "captured_at": self.captured_at,
            "source": self.source,
            "rate": self.rate,
            "usage": self.usage,
            "error": "; ".join(e for e in (self.rate_error, self.usage_error, self.account_error) if e),
        }


def collect_usage(client: AppServerClient) -> UsageSnapshot:
    snapshot = UsageSnapshot()
    try:
        snapshot.rate = sanitize_rate_limits(client.read_rate_limits())
    except AppServerError as exc:
        snapshot.rate_error = safe_error(exc)
        snapshot.error_kind = snapshot.error_kind or exc.kind
    except Exception as exc:  # defensive boundary; metadata failures never crash service
        snapshot.rate_error = f"{type(exc).__name__}: {exc}"
        snapshot.error_kind = snapshot.error_kind or "protocol"
    try:
        snapshot.usage = sanitize_usage(client.read_usage())
    except AppServerError as exc:
        snapshot.usage_error = safe_error(exc)
        snapshot.error_kind = snapshot.error_kind or exc.kind
    except Exception as exc:
        snapshot.usage_error = f"{type(exc).__name__}: {exc}"
        snapshot.error_kind = snapshot.error_kind or "protocol"
    try:
        snapshot.account = sanitize_account(client.read_account(refresh_token=False))
    except AppServerError as exc:
        snapshot.account_error = safe_error(exc)
    except Exception as exc:
        snapshot.account_error = f"{type(exc).__name__}: {exc}"
    snapshot.error = "; ".join(e for e in (snapshot.rate_error, snapshot.usage_error) if e)
    return snapshot


def record_usage_snapshot(db: Database, snapshot: UsageSnapshot) -> int:
    return db.add_usage_snapshot(
        captured_at=snapshot.captured_at,
        source=snapshot.source,
        rate=snapshot.rate,
        usage=snapshot.usage,
        error=snapshot.error,
    )


def latest_usage_view(db: Database) -> dict[str, Any]:
    """Return the latest complete snapshot plus derived, evidence-labelled view."""
    row = db.latest_successful_usage_snapshot()
    if row is None:
        row = db.latest_usage_snapshot()
    if row is None:
        return {
            "available": False,
            "source": "none",
            "message": "No usage snapshot collected yet. Run Check Now to query native Codex metadata.",
        }
    rate = row.get("rate") if isinstance(row.get("rate"), dict) else None
    usage = row.get("usage") if isinstance(row.get("usage"), dict) else None
    primary = (rate or {}).get("rateLimits", {}).get("primary") if isinstance(rate, dict) else None
    secondary = (rate or {}).get("rateLimits", {}).get("secondary") if isinstance(rate, dict) else None
    limit = (rate or {}).get("rateLimits", {}) if isinstance(rate, dict) else {}
    return {
        "available": True,
        "captured_at": row.get("captured_at"),
        "source": row.get("source"),
        "ordinaryUsageAllowed": row.get("ordinary_usage_allowed") if row.get("ordinary_usage_allowed") is None else bool(row.get("ordinary_usage_allowed")),
        "planType": limit.get("planType") or ((rate or {}).get("rateLimitsByLimitId", {}).get("codex", {}) or {}).get("planType"),
        "primary": primary,
        "secondary": secondary,
        "rate_limit_reached_type": limit.get("rateLimitReachedType"),
        "reset_credits_available": ((rate or {}).get("rateLimitResetCredits") or {}).get("availableCount"),
        "rate_by_limit_id": (rate or {}).get("rateLimitsByLimitId", {}),
        "usage": usage,
        "metrics": derive_usage_metrics(usage),
        "error": row.get("error", ""),
        "evidence": {
            "rate_limits": "Measured · account/rateLimits/read",
            "usage_totals": "Measured · account/usage/read",
            "model_attribution": "Unavailable · protocol exposes no per-model usage attribution",
            "forecast": "Unavailable · Codex Manager does not fabricate forecasts",
        },
    }


def usage_evidence_notes() -> list[str]:
    return [
        "Rate-limit utilization is measured directly from account/rateLimits/read.",
        "Daily token totals and summary counters are measured from account/usage/read.",
        "Per-model token attribution is not returned by the native protocol and is not estimated.",
        "Reset countdowns are derived from server resetsAt timestamps and local wall-clock time.",
        "Codex Manager never retries exhausted inference allowance automatically.",
    ]
