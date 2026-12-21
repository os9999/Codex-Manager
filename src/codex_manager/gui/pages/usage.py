"""Usage Intelligence workspace: measured rate limits and token usage."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...usage import latest_usage_view, usage_evidence_notes
from ..charts import UsageBarChart
from ..formatting import compact_number, format_age, format_countdown, format_datetime, format_duration, format_epoch, window_label
from ..widgets import Badge, Banner, Card, MetricCard, ProgressRow, clear_layout
from ..tooltips import apply_tooltips
from .base import BasePage


class UsagePage(BasePage):
    TITLE = "Usage Intelligence"
    help_topic = "usage-intelligence"
    SUBTITLE = "Measured allowance windows and token history reported by Codex — no fabricated attribution or forecasts."

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        self.banner = Banner("info", "", "")
        self.layout_.addWidget(self.banner)

        metrics = QHBoxLayout()
        metrics.setSpacing(14)
        self.plan_metric = MetricCard("Account plan")
        self.allowed_metric = MetricCard("Ordinary usage")
        self.primary_metric = MetricCard("Primary window")
        self.lifetime_metric = MetricCard("Lifetime tokens")
        for card in (self.plan_metric, self.allowed_metric, self.primary_metric, self.lifetime_metric):
            metrics.addWidget(card, 1)
        self.layout_.addLayout(metrics)

        middle = QHBoxLayout()
        middle.setSpacing(14)
        self.chart_card = Card("Daily token usage", "Each bar is a measured daily bucket returned by account/usage/read. Missing dates are not interpolated.")
        self.chart_card.set_header_badge("MEASURED", "good")
        self.chart = UsageBarChart()
        self.chart_card.body.addWidget(self.chart)
        self.chart_caption = QLabel("")
        self.chart_caption.setObjectName("faint")
        self.chart_caption.setWordWrap(True)
        self.chart_card.body.addWidget(self.chart_caption)
        middle.addWidget(self.chart_card, 6)

        right = QVBoxLayout()
        right.setSpacing(14)
        self.windows_card = Card("Rate-limit windows", "Server utilization per rolling window · measured.")
        self.primary_window = ProgressRow()
        self.secondary_window = ProgressRow()
        self.windows_card.body.addWidget(self.primary_window)
        self.windows_card.body.addWidget(self.secondary_window)
        self.windows_footer = QLabel("")
        self.windows_footer.setObjectName("faint")
        self.windows_footer.setWordWrap(True)
        self.windows_card.body.addWidget(self.windows_footer)
        right.addWidget(self.windows_card)

        self.summary_card = Card("Summary counters", "Reported by account/usage/read · measured.")
        self.summary_body = QVBoxLayout()
        self.summary_body.setSpacing(0)
        self.summary_card.body.addLayout(self.summary_body)
        right.addWidget(self.summary_card)
        middle.addLayout(right, 4)
        self.layout_.addLayout(middle)

        self.evidence_card = Card("Evidence & limitations", "Codex Manager labels every metric by how it was obtained.", icon_name="shield")
        self.evidence_body = QVBoxLayout()
        self.evidence_body.setSpacing(6)
        self.evidence_card.body.addLayout(self.evidence_body)
        self.layout_.addWidget(self.evidence_card)
        self.layout_.addStretch(1)
        self._wire_tooltips()

    def _summary_row(self, label: str, value: str, caption: str = "") -> QWidget:
        from PySide6.QtWidgets import QFrame

        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 7, 0, 7)
        left = QVBoxLayout()
        left.setSpacing(0)
        name = QLabel(label)
        name.setStyleSheet("font-weight: 600;")
        left.addWidget(name)
        if caption:
            cap = QLabel(caption)
            cap.setObjectName("faint")
            cap.setWordWrap(True)
            left.addWidget(cap)
        layout.addLayout(left, 1)
        val = QLabel(value)
        val.setStyleSheet("font-weight: 700; font-size: 14px;")
        layout.addWidget(val)
        del QFrame
        return widget

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "usage.plan_metric": self.plan_metric,
            "usage.allowed_metric": self.allowed_metric,
            "usage.primary_metric": self.primary_metric,
            "usage.lifetime_metric": self.lifetime_metric,
            "usage.chart": self.chart,
            "usage.windows_rows": self.primary_window,
            "usage.summary_rows": self.summary_card,
            "usage.evidence": self.evidence_card,
        }
        apply_tooltips(mapping)

    def refresh(self) -> None:
        view = latest_usage_view(self.engine.db)
        colors = self.colors
        self.banner.set_colors(colors)
        self.chart.set_colors(colors)
        if not view.get("available"):
            self.banner.set_content("warn", "No usage snapshot yet", view.get("message", "Run Check Now to query native Codex metadata. No inference is invoked."))
            for card in (self.plan_metric, self.allowed_metric, self.primary_metric, self.lifetime_metric):
                card.set("—", "No snapshot captured.", badge_text="UNAVAILABLE", badge_tone="neutral")
            self.chart.set_data([])
            self.chart_caption.setText("No measured daily buckets available.")
            self.primary_window.hide()
            self.secondary_window.hide()
            self.windows_footer.setText("Run Check Now to measure rate-limit windows.")
            clear_layout(self.summary_body)
            self.summary_body.addWidget(self._summary_row("Usage summary", "Unavailable", "account/usage/read has not been captured."))
        else:
            usage = view.get("usage") or {}
            metrics = view.get("metrics") or {}
            plan = view.get("planType")
            self.plan_metric.set(
                plan.capitalize() if plan else "Reported",
                "ChatGPT subscription via existing Codex authentication." if plan else "Plan type not reported by the endpoint.",
                badge_text="MEASURED",
                badge_tone="good",
            )
            allowed = view.get("ordinaryUsageAllowed")
            if allowed is True:
                self.allowed_metric.set("Allowed", "The server reports ordinary inference may proceed; Codex Manager still invokes none automatically.", badge_text="MEASURED", badge_tone="good")
            elif allowed is False:
                self.allowed_metric.set(
                    "Not allowed",
                    "Allowance exhausted or restricted. Codex Manager does not retry exhausted allowance or run inference.",
                    badge_text="MEASURED",
                    badge_tone="bad",
                )
            else:
                self.allowed_metric.set("Unknown", "The endpoint did not report ordinaryUsageAllowed.", badge_text="UNAVAILABLE", badge_tone="neutral")
            primary = view.get("primary")
            if primary:
                used = float(primary.get("usedPercent", 0.0))
                self.primary_metric.set(
                    f"{used:.0f}% used",
                    f"{window_label(primary.get('windowDurationMins'))} · resets {format_countdown(primary.get('resetsAt'))}",
                    badge_text="MEASURED",
                    badge_tone="good",
                    value_tone=colors["red"] if used >= 95 else colors["amber"] if used >= 75 else None,
                )
            else:
                self.primary_metric.set("—", "No primary window reported.", badge_text="UNAVAILABLE", badge_tone="neutral")
            lifetime = metrics.get("lifetime_tokens")
            self.lifetime_metric.set(
                compact_number(lifetime) if lifetime is not None else "—",
                f"{int(lifetime):,} tokens" if isinstance(lifetime, (int, float)) else "Lifetime total unavailable.",
                badge_text="MEASURED" if lifetime is not None else "UNAVAILABLE",
                badge_tone="good" if lifetime is not None else "neutral",
            )
            primary = view.get("primary")
            used = float((primary or {}).get("usedPercent", 0.0)) if primary else 0.0
            allowed = view.get("ordinaryUsageAllowed")
            self.banner.set_content(
                "info" if (allowed is not False) else "warn",
                "Measured allowance · " + f"{used:.0f}% of primary window used",
                "All figures are measured from account/rateLimits/read and account/usage/read. Codex Manager invokes no inference and fabricates no attribution.",
            )
            buckets = usage.get("dailyUsageBuckets") or []
            self.chart.set_data(buckets)
            if buckets:
                self.chart_caption.setText(
                    f"{metrics.get('bucket_count', 0)} reported daily buckets · {format_datetime(metrics.get('first_bucket_date') + 'T00:00:00Z') if metrics.get('first_bucket_date') else '—'} to "
                    f"{format_datetime(metrics.get('last_bucket_date') + 'T00:00:00Z') if metrics.get('last_bucket_date') else '—'} · "
                    f"bucket total {compact_number(metrics.get('bucket_total_tokens'))} tokens · peak {compact_number(metrics.get('bucket_peak_tokens'))} on {metrics.get('bucket_peak_date') or '—'}. "
                    "Showing the most recent 40 reported buckets."
                )
            else:
                self.chart_caption.setText("account/usage/read returned no daily buckets.")
            # Rate windows.
            secondary = view.get("secondary")
            if primary:
                self.primary_window.show()
                self.primary_window.set(
                    window_label(primary.get("windowDurationMins")),
                    primary.get("usedPercent", 0.0),
                    f"{float(primary.get('remainingPercent', 0.0)):.0f}% remaining · resets {format_countdown(primary.get('resetsAt'))} ({format_epoch(primary.get('resetsAt'))})",
                )
            else:
                self.primary_window.hide()
            if secondary:
                self.secondary_window.show()
                self.secondary_window.set(
                    window_label(secondary.get("windowDurationMins")),
                    secondary.get("usedPercent", 0.0),
                    f"{float(secondary.get('remainingPercent', 0.0)):.0f}% remaining · resets {format_countdown(secondary.get('resetsAt'))} ({format_epoch(secondary.get('resetsAt'))})",
                )
            else:
                self.secondary_window.hide()
            reset_credits = view.get("reset_credits_available")
            reached = view.get("rate_limit_reached_type")
            extra = []
            if reached:
                extra.append(f"reached type: {reached}")
            if isinstance(reset_credits, int):
                extra.append(f"reset credits available: {reset_credits}")
            self.windows_footer.setText(
                (" · ".join(extra) + " · " if extra else "")
                + f"Captured {format_datetime(view.get('captured_at'))} ({format_age(view.get('captured_at'))}). "
                + (f"Partial error: {view.get('error')}" if view.get("error") else "Both endpoints responded.")
            )
            # Summary rows.
            clear_layout(self.summary_body)
            summary = usage.get("summary") or {}
            rows = [
                ("Peak daily tokens", compact_number(summary.get("peakDailyTokens")), "Summary maximum reported by Codex"),
                ("Current streak", f"{summary.get('currentStreakDays', '—')} days" if summary.get("currentStreakDays") is not None else "—", "Consecutive usage days as reported"),
                ("Longest streak", f"{summary.get('longestStreakDays', '—')} days" if summary.get("longestStreakDays") is not None else "—", "All-time as reported"),
                ("Longest running turn", format_duration(summary.get("longestRunningTurnSec")), "Duration converted from seconds"),
                ("Bucket peak", compact_number(metrics.get("bucket_peak_tokens")), f"Observed {metrics.get('bucket_peak_date') or '—'} in returned buckets"),
                ("Bucket average", compact_number(metrics.get("bucket_avg_tokens")), f"Across {metrics.get('bucket_count', 0)} returned daily buckets"),
            ]
            from PySide6.QtWidgets import QFrame

            for i, (label, value, caption) in enumerate(rows):
                self.summary_body.addWidget(self._summary_row(label, value, caption))
                if i < len(rows) - 1:
                    line = QFrame()
                    line.setFixedHeight(1)
                    line.setStyleSheet(f"background: {colors['border']}; border: none;")
                    self.summary_body.addWidget(line)

        # Evidence bullets.
        clear_layout(self.evidence_body)
        bullets = [
            "Rate-limit utilization — Measured · account/rateLimits/read",
            "Token totals and daily buckets — Measured · account/usage/read",
            "Per-model token attribution — Unavailable · native protocol returns no model breakdown; Codex Manager does not estimate it",
            "Spend or future allowance forecast — Unavailable · not fabricated from partial data",
            "Reset countdowns — Derived from server resetsAt timestamps and the local wall clock",
        ] + usage_evidence_notes()[-0:]
        seen: set[str] = set()
        for text in bullets:
            if text in seen:
                continue
            seen.add(text)
            row = QHBoxLayout()
            dot = QLabel("•")
            dot.setStyleSheet(f"color: {colors['primary']}; font-weight: 700;")
            dot.setFixedWidth(10)
            lbl = QLabel(text)
            lbl.setWordWrap(True)
            lbl.setObjectName("muted")
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(lbl, 1)
            self.evidence_body.addLayout(row)
