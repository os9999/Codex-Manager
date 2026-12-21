"""Best-effort Ubuntu desktop notifications through ``notify-send``."""

from __future__ import annotations

import shutil
from typing import Any

from .redaction import redact_text
from .settings import AppSettings
from .util import run_command


def send_notification(title: str, body: str, *, urgency: str = "normal", timeout_ms: int = 8000) -> bool:
    """Send one desktop notification. Never raises; returns whether accepted."""
    binary = shutil.which("notify-send")
    if not binary:
        return False
    clean_title = redact_text(" ".join(str(title).split()))[:120]
    clean_body = redact_text(" ".join(str(body).split()))[:400]
    argv = [
        binary,
        "--app-name=Codex Manager",
        f"--urgency={urgency if urgency in ('low', 'normal', 'critical') else 'normal'}",
        f"--expire-time={int(timeout_ms)}",
        "--icon=codex-manager",
        clean_title,
        clean_body,
    ]
    result = run_command(argv, timeout=5.0)
    return result.returncode == 0


def notify_summary(summary: dict[str, Any], settings: AppSettings, *, send: Any = send_notification) -> list[dict[str, str]]:
    """Map a check summary to at most one notification, honoring preferences."""
    if not settings.notifications_enabled:
        return []
    status = summary.get("status")
    recs = summary.get("recommendations") or {}
    applied = recs.get("applied_transactions") or []
    active = int(recs.get("active") or 0)
    events: list[dict[str, str]] = []
    if applied:
        if settings.notify_on_applied:
            events.append(
                {
                    "title": "Codex configuration maintained",
                    "body": f"{len(applied)} validated change set(s) applied transactionally. A verified backup was created.",
                    "urgency": "normal",
                }
            )
    elif status in ("error", "degraded"):
        if settings.notify_on_errors:
            errs = summary.get("errors") or []
            events.append(
                {
                    "title": "Codex Manager check needs attention",
                    "body": f"Metadata check finished {status}. " + (str(errs[0]) if errs else "Open Codex Manager for details."),
                    "urgency": "normal",
                }
            )
    elif settings.notify_on_changes and status == "ok":
        catalog = summary.get("catalog") or {}
        changes = catalog.get("changes") or {}
        meaningful = bool(
            changes.get("new_models")
            or changes.get("removed_confirmed")
            or changes.get("upgrade_changes")
            or changes.get("reasoning_changes")
            or changes.get("default_changed")
        )
        if meaningful or (active > 0 and summary.get("mode") == "monitor_only" and recs.get("newly_detected")):
            parts = []
            if changes.get("new_models"):
                parts.append(f"{len(changes['new_models'])} new model(s)")
            if changes.get("removed_confirmed"):
                parts.append(f"{len(changes['removed_confirmed'])} removed model(s)")
            if changes.get("upgrade_changes") or changes.get("reasoning_changes"):
                parts.append("model capability changes")
            if active and recs.get("newly_detected"):
                parts.append(f"{active} recommendation(s) pending")
            events.append(
                {
                    "title": "Codex catalog changes detected",
                    "body": "Monitor Only recorded: " + (", ".join(parts) or "changes requiring review") + ".",
                    "urgency": "low",
                }
            )
    sent: list[dict[str, str]] = []
    for event in events[:1]:
        ok = bool(send(event["title"], event["body"], urgency=event["urgency"]))
        sent.append({**event, "sent": "true" if ok else "false"})
    return sent
