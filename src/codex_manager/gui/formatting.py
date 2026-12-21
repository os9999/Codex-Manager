"""Presentation helpers shared by GUI pages."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..util import parse_iso


def format_datetime(value: str | int | float | None, *, include_year: bool = False) -> str:
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        try:
            parsed = datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return "—"
    else:
        parsed = parse_iso(value)
        if parsed is None:
            return "—"
    local = parsed.astimezone()
    return local.strftime("%b %d, %Y · %H:%M" if include_year else "%b %d · %H:%M")


def format_time(value: str | int | float | None) -> str:
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        try:
            parsed = datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return "—"
    else:
        parsed = parse_iso(value)
        if parsed is None:
            return "—"
    return parsed.astimezone().strftime("%H:%M:%S")


def format_epoch(value: int | None) -> str:
    if not isinstance(value, (int, float)):
        return "—"
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).astimezone().strftime("%b %d · %H:%M")
    except (OverflowError, OSError, ValueError):
        return "—"


def format_age(value: str | None) -> str:
    parsed = parse_iso(value)
    if parsed is None:
        return "never"
    seconds = max(0, int((datetime.now(timezone.utc) - parsed).total_seconds()))
    if seconds < 60:
        return "just now" if seconds < 10 else f"{seconds}s ago"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 48:
        return f"{hours}h ago"
    days = hours // 24
    return f"{days}d ago"


def format_countdown(epoch_or_iso: int | str | None) -> str:
    if epoch_or_iso is None:
        return "—"
    if isinstance(epoch_or_iso, str):
        parsed = parse_iso(epoch_or_iso)
        if parsed is None:
            return "—"
    else:
        try:
            parsed = datetime.fromtimestamp(float(epoch_or_iso), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return "—"
    seconds = int((parsed - datetime.now(timezone.utc)).total_seconds())
    if seconds <= 0:
        return "due now"
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes = remainder // 60
    if days:
        return f"in {days}d {hours}h"
    if hours:
        return f"in {hours}h {minutes}m"
    return f"in {minutes}m"


def format_bytes(value: Any) -> str:
    size = float(value or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def compact_number(value: Any) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    sign = "-" if number < 0 else ""
    number = abs(number)
    for threshold, suffix in ((1_000_000_000_000, "T"), (1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if number >= threshold:
            formatted = number / threshold
            return f"{sign}{formatted:.2f}{suffix}" if formatted < 100 else f"{sign}{formatted:.1f}{suffix}"
    return f"{sign}{number:,.0f}"


def format_duration(seconds: Any) -> str:
    if seconds is None:
        return "—"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours >= 24:
        days, hours = divmod(hours, 24)
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def format_ms(milliseconds: Any) -> str:
    if milliseconds is None:
        return "—"
    value = float(milliseconds)
    if value < 1000:
        return f"{value:.0f} ms"
    if value < 60_000:
        return f"{value / 1000:.2f} s"
    return f"{value / 60_000:.1f} min"


def pretty(value: Any) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".")
    return str(value)


def window_label(minutes: Any) -> str:
    if not isinstance(minutes, (int, float)):
        return "Window"
    minutes = int(minutes)
    if minutes >= 10080:
        return "Weekly window"
    if minutes >= 1440:
        return f"{minutes // 1440}-day window"
    if minutes >= 60:
        return f"{minutes // 60}-hour window"
    return f"{minutes}-minute window"


def tone_color(tone: str, colors: dict[str, str]) -> str:
    """Map a semantic tone to a foreground hex color for table cells."""
    return {
        "good": colors.get("green", "#147A4B"),
        "warn": colors.get("amber", "#9A5A06"),
        "neutral": colors.get("muted", "#64708A"),
        "bad": colors.get("red", "#B42318"),
        "info": colors.get("primary", "#2559D8"),
    }.get(tone, colors.get("text", "#182234"))


def effort_label(effort: str) -> str:
    if not effort:
        return "Default"
    special = {"xhigh": "Extra high"}
    return special.get(effort, effort[:1].upper() + effort[1:])


def kind_label(kind: str) -> str:
    return {
        "official_upgrade": "Official model upgrade",
        "removed_model_upgrade": "Removed model upgrade",
        "reasoning_repair": "Reasoning effort repair",
        "verbosity_repair": "Verbosity repair",
        "role_optimization": "Role optimization",
        "manual_model_review": "Manual model review",
    }.get(kind, kind.replace("_", " ").title())


def risk_label(risk: str) -> str:
    return {"low": "Low risk", "medium": "Medium risk", "high": "High risk", "manual": "Manual review"}.get(risk, risk.title())


def risk_tone(risk: str) -> str:
    return {"low": "good", "medium": "warn", "manual": "bad"}.get(risk, "neutral")


def status_tone(status: str) -> str:
    return {
        "ok": "good",
        "applied": "good",
        "verified": "good",
        "pending": "info",
        "degraded": "warn",
        "warn": "warn",
        "warning": "warn",
        "deferred": "neutral",
        "superseded": "neutral",
        "rejected": "bad",
        "failed": "bad",
        "error": "bad",
        "rolled_back": "warn",
        "rollback_failed": "bad",
    }.get(status, "neutral")
