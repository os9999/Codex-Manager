"""Overview workspace: environment posture, usage snapshot and recent activity."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ... import __version__
from ...settings import MODE_LABELS, MODES_DESCRIPTION
from ...usage import latest_usage_view
from ..formatting import compact_number, format_age, format_countdown, format_datetime, format_time, window_label
from ..widgets import Badge, Banner, Card, MetricCard, ProgressRow, clear_layout
from ..tooltips import apply_tooltips
from .base import BasePage


class _HealthRow(QWidget):
    def __init__(self, title: str, value: str, detail: str, tone: str, colors: dict[str, str], badge: str = ""):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 7, 0, 7)
        layout.setSpacing(11)
        dot = QLabel("●")
        color = {
            "good": colors["green"],
            "warn": colors["amber"],
            "bad": colors["red"],
            "info": colors["primary"],
            "neutral": colors["faint"],
        }.get(tone, colors["faint"])
        dot.setStyleSheet(f"color: {color}; font-size: 12px;")
        dot.setFixedWidth(14)
        dot.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(8)
        name = QLabel(title)
        name.setStyleSheet("font-weight: 600;")
        top.addWidget(name)
        if badge:
            top.addWidget(Badge(badge, "neutral"))
        top.addStretch(1)
        value_label = QLabel(value)
        value_label.setStyleSheet(f"font-weight: 600; color: {color if tone in ('bad', 'warn') else colors['text']};")
        top.addWidget(value_label)
        text_col.addLayout(top)
        if detail:
            d = QLabel(detail)
            d.setObjectName("faint")
            d.setWordWrap(True)
            text_col.addWidget(d)
        layout.addLayout(text_col, 1)


class OverviewPage(BasePage):
    TITLE = "Overview"
    SUBTITLE = "Environment health, maintenance posture and measured allowance at a glance."
    help_topic = "getting-started"

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        self.mode_banner = Banner("info", "", "")
        self.mode_banner.action_button.setText("Review policy")
        self.mode_banner.action_button.clicked.connect(lambda: self.window.open_workspace("optimization"))
        self.mode_banner.action_button.show()
        self.layout_.addWidget(self.mode_banner)
        self.alert_banner = Banner("warn", "", "")
        self.alert_banner.hide()
        self.layout_.addWidget(self.alert_banner)

        self.mode_banner.set_colors(self.colors)
        self.alert_banner.set_colors(self.colors)

        metrics = QHBoxLayout()
        metrics.setSpacing(14)
        self.models_metric = MetricCard("Models in catalog")
        self.recs_metric = MetricCard("Pending recommendations")
        self.allowance_metric = MetricCard("Primary allowance remaining")
        self.service_metric = MetricCard("Maintenance service")
        for card in (self.models_metric, self.recs_metric, self.allowance_metric, self.service_metric):
            metrics.addWidget(card, 1)
        self.layout_.addLayout(metrics)

        columns = QHBoxLayout()
        columns.setSpacing(14)
        self.health_card = Card("Environment health", "Native metadata evidence and local validation — no inference is invoked.", icon_name="shield")
        self.health_card.setMinimumHeight(470)
        columns.addWidget(self.health_card, 5)

        right_col = QVBoxLayout()
        right_col.setSpacing(14)
        self.usage_card = Card("Allowance snapshot", "Measured · account/rateLimits/read")
        self.primary_row = ProgressRow()
        self.secondary_row = ProgressRow()
        self.usage_note = QLabel("")
        self.usage_note.setObjectName("faint")
        self.usage_note.setWordWrap(True)
        self.usage_card.body.addWidget(self.primary_row)
        self.usage_card.body.addWidget(self.secondary_row)
        self.usage_card.body.addWidget(self.usage_note)
        right_col.addWidget(self.usage_card)

        self.activity_card = Card("Recent activity", "Latest maintenance, safety and transaction events.")
        right_col.addWidget(self.activity_card, 1)
        columns.addLayout(right_col, 4)
        self.layout_.addLayout(columns)
        self.layout_.addStretch(1)
        self._wire_tooltips()

    def _update_health(self, rows: list[dict[str, str]]) -> None:
        clear_layout(self.health_card.body)
        for index, row in enumerate(rows):
            self.health_card.body.addWidget(
                _HealthRow(row["title"], row["value"], row["detail"], row["tone"], self.colors, row.get("badge", ""))
            )
            if index < len(rows) - 1:
                line = QFrame()
                line.setFrameShape(QFrame.Shape.HLine)
                line.setStyleSheet(f"color: {self.colors['border']}; background: {self.colors['border']}; max-height: 1px; border: none;")
                self.health_card.body.addWidget(line)
        self.health_card.body.addStretch(1)

    def _update_activity(self, events: list[dict[str, Any]]) -> None:
        clear_layout(self.activity_card.body)
        if not events:
            label = QLabel("No activity recorded yet. Run Check Now to capture the first metadata snapshot.")
            label.setObjectName("muted")
            label.setWordWrap(True)
            self.activity_card.body.addWidget(label)
            self.activity_card.body.addStretch(1)
            return
        for event in events[:6]:
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 5, 0, 5)
            lay.setSpacing(9)
            dot = QLabel("●")
            color = {
                "info": self.colors["primary"],
                "warning": self.colors["amber"],
                "error": self.colors["red"],
                "critical": self.colors["red"],
            }.get(event.get("level", "info"), self.colors["faint"])
            dot.setStyleSheet(f"color: {color}; font-size: 10px;")
            dot.setFixedWidth(12)
            dot.setAlignment(Qt.AlignmentFlag.AlignTop)
            lay.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(1)
            top = QHBoxLayout()
            title = QLabel(event.get("title", ""))
            title.setStyleSheet("font-weight: 600;")
            title.setWordWrap(True)
            top.addWidget(title, 1)
            ts = QLabel(format_datetime(event.get("ts")))
            ts.setObjectName("faint")
            top.addWidget(ts)
            col.addLayout(top)
            if event.get("detail"):
                detail = QLabel(event["detail"])
                detail.setObjectName("faint")
                detail.setWordWrap(True)
                col.addWidget(detail)
            lay.addLayout(col, 1)
            self.activity_card.body.addWidget(row)
        self.activity_card.body.addStretch(1)

    def refresh(self) -> None:
        engine = self.engine
        db = engine.db
        settings = engine.settings()
        state = engine.load_state()
        catalog = engine.latest_catalog()
        installation = engine.installation(settings)
        last = db.get_meta("last_check") or {}
        svc = db.get_meta("service_state") or {}
        account = db.get_meta("account_metadata") or {}
        mcp = db.get_meta("mcp_status") or {}
        req = db.get_meta("requirements_status") or {}
        usage = latest_usage_view(db)
        pending = db.list_recommendations(status="pending", limit=1000)
        colors = self.colors

        self.mode_banner.set_colors(colors)
        self.alert_banner.set_colors(colors)
        self.mode_banner.set_content(
            "warn" if settings.mode != "monitor_only" else "info",
            f"{MODE_LABELS[settings.mode]} is active",
            MODES_DESCRIPTION[settings.mode],
        )

        # Alert banner for degraded/failed/missing metadata.
        if not last:
            self.alert_banner.set_content("warn", "No metadata snapshot yet", "Run Check Now to query Codex's native app-server metadata. No inference is invoked.")
            self.alert_banner.show()
        elif last.get("status") != "ok":
            errors = last.get("errors") or []
            self.alert_banner.set_content(
                "bad" if last.get("status") == "error" else "warn",
                "Latest check was " + str(last.get("status")),
                "; ".join(str(e) for e in errors[:2]) if errors else "Open the Activity Log for details. Cached metadata never drives automatic changes.",
            )
            self.alert_banner.show()
        else:
            self.alert_banner.hide()

        # Metric cards.
        if catalog is not None and catalog.models:
            visible = [m for m in catalog.models if not m.get("hidden")]
            hidden = [m for m in catalog.models if m.get("hidden")]
            source_badge = "LIVE" if catalog.source == "app-server" else "CACHED"
            source_tone = "good" if catalog.source == "app-server" else "warn"
            self.models_metric.set(
                len(visible),
                f"{len(hidden)} hidden/deprecated · {catalog.count} total · {format_age(catalog.checked_at)}",
                badge_text=source_badge,
                badge_tone=source_tone,
            )
        else:
            self.models_metric.set("—", "No catalog captured. Run Check Now.", badge_text="UNAVAILABLE", badge_tone="bad")

        manual_apply_note = "Monitor Only — review and apply manually after switching mode." if settings.mode == "monitor_only" else "Validated changes may be applied automatically."
        self.recs_metric.set(
            len(pending),
            "No pending configuration recommendations." if not pending else manual_apply_note,
            badge_text="ACTION" if pending else "CLEAR",
            badge_tone="info" if pending else "good",
        )

        if usage.get("available") and usage.get("primary"):
            primary = usage["primary"]
            remaining = float(primary.get("remainingPercent", 0.0))
            tone = "bad" if remaining <= 5 else "warn" if remaining <= 25 else "good"
            self.allowance_metric.set(
                f"{remaining:.0f}%",
                f"{window_label(primary.get('windowDurationMins'))} · resets {format_countdown(primary.get('resetsAt'))}",
                badge_text="MEASURED",
                badge_tone="good",
                value_tone=colors["red"] if tone == "bad" else colors["amber"] if tone == "warn" else None,
            )
        else:
            self.allowance_metric.set("—", "No rate-limit snapshot captured yet.", badge_text="UNAVAILABLE", badge_tone="neutral")

        svc_state = str(svc.get("state") or "unknown")
        svc_version = str(svc.get("version") or "—")
        svc_compatible = svc_version == __version__
        alive = False
        if svc_state == "running":
            hb = svc.get("last_heartbeat") or svc.get("started_at")
            age = format_age(hb)
            alive = age in ("just now",) or age.endswith("s ago") or age.endswith("m ago")
        self.service_metric.set(
            f"{svc_state.capitalize()} · v{svc_version}" if svc_version != "—" else svc_state.capitalize(),
            f"GUI v{__version__} · service v{svc_version} · " + ("versions match" if svc_compatible else "VERSION MISMATCH — restart the service") + f" · PID {svc.get('pid', '—')} · heartbeat {format_age(svc.get('last_heartbeat') or svc.get('started_at'))}" if svc else "Service state has not been recorded yet.",
            badge_text="USER SERVICE" if svc_state == "running" else "NOT RUNNING",
            badge_tone="good" if svc_state == "running" else "warn",
            value_tone=None if svc_compatible else colors["red"],
        )

        # Usage snapshot card.
        if usage.get("available") and usage.get("primary"):
            for row_widget, window, label in (
                (self.primary_row, usage.get("primary"), window_label((usage.get("primary") or {}).get("windowDurationMins"))),
                (self.secondary_row, usage.get("secondary"), window_label((usage.get("secondary") or {}).get("windowDurationMins"))),
            ):
                if window:
                    row_widget.show()
                    row_widget.set(
                        label,
                        window.get("usedPercent", 0),
                        f"Resets {format_countdown(window.get('resetsAt'))} · measured server timestamp",
                    )
                else:
                    row_widget.hide()
            allowed = usage.get("ordinaryUsageAllowed")
            allowed_text = "Ordinary usage allowed" if allowed else "Ordinary usage not allowed" if allowed is False else "Usage eligibility not reported"
            plan = usage.get("planType")
            self.usage_note.setText(
                f"{allowed_text}{' · plan ' + str(plan).capitalize() if plan else ''} · captured {format_age(usage.get('captured_at'))}."
            )
        else:
            self.primary_row.hide()
            self.secondary_row.hide()
            self.usage_note.setText("No measured allowance snapshot yet. Run Check Now; Codex Manager never invokes inference to fill this card.")

        # Health rows.
        valid_files = [f for f in state.files.values() if f.kind != "instructions"]
        valid_parsed = sum(1 for f in valid_files if f.exists and not f.error)
        invalid = state.invalid_files
        health: list[dict[str, str]] = []
        health.append(
            {
                "title": "Codex executable",
                "value": f"v{installation.version}" if installation else "Not found",
                "detail": f"{installation.source} · {installation.path}" if installation else "No working Codex CLI was found. Set an override in Settings.",
                "tone": "good" if installation else "bad",
            }
        )
        health.append(
            {
                "title": "Managed configuration",
                "value": "Invalid TOML" if invalid else f"{valid_parsed} parsed · {len(state.targets)} targets",
                "detail": ("Files: " + ", ".join(invalid)) if invalid else "Base config, profile layers and custom agent overlays are structurally valid.",
                "tone": "bad" if invalid else "good",
            }
        )
        auth_type = account.get("authType")
        plan_type = account.get("planType")
        if auth_type or plan_type:
            health.append(
                {
                    "title": "Authentication",
                    "value": " · ".join(x for x in ((str(auth_type).upper() if auth_type else ""), (str(plan_type).capitalize() if plan_type else "")) if x),
                    "detail": "Existing Codex session verified via account/read metadata. Codex Manager never reads auth.json.",
                    "tone": "good",
                    "badge": "MEASURED",
                }
            )
        else:
            health.append(
                {
                    "title": "Authentication",
                    "value": "Not checked",
                    "detail": "Run Check Now to verify the existing Codex authentication metadata.",
                    "tone": "neutral",
                }
            )
        if catalog is not None and catalog.models:
            cat_tone = "good" if catalog.source == "app-server" and catalog.complete and catalog.fresh else "warn" if catalog.complete else "bad"
            cat_value = "Live · authoritative" if catalog.authoritative_now else "Cached · advisory only"
            health.append(
                {
                    "title": "Model catalog",
                    "value": cat_value,
                    "detail": f"{catalog.count} models · checked {format_age(catalog.checked_at)} · {catalog.note}",
                    "tone": cat_tone,
                }
            )
        else:
            health.append({"title": "Model catalog", "value": "Unavailable", "detail": "No live or cached catalog has been captured.", "tone": "bad"})
        if mcp.get("servers") is not None:
            servers = mcp.get("servers") or []
            names = ", ".join(s.get("name", "") for s in servers[:4]) + ("…" if len(servers) > 4 else "")
            health.append(
                {
                    "title": "MCP servers",
                    "value": f"{len(servers)} configured",
                    "detail": f"Read-only status via mcpServerStatus/list · {names}" if names else "No MCP servers were reported.",
                    "tone": "good" if servers else "neutral",
                    "badge": "MEASURED",
                }
            )
        else:
            health.append({"title": "MCP servers", "value": "Not checked", "detail": "Run Check Now to capture MCP server status.", "tone": "neutral"})
        if req.get("available"):
            health.append(
                {
                    "title": "Managed requirements",
                    "value": "Constraints present" if req.get("requirements_present") else "No managed constraints",
                    "detail": f"supportsIndependentSpeedModes={str(bool(req.get('supports_independent_speed_modes'))).lower()} · configRequirements/read",
                    "tone": "good",
                    "badge": "MEASURED",
                }
            )
        health.append(
            {
                "title": "Service compatibility",
                "value": "Versions match" if svc_compatible else "Version mismatch",
                "detail": f"GUI v{__version__} · service v{svc_version}" + (" · restart codex-manager.service to reload." if not svc_compatible else ""),
                "tone": "good" if svc_compatible else "warn",
                "badge": "MEASURED" if svc else "NOT RUNNING",
            }
        )
        integrity_ok, integrity_detail = db.integrity_check()
        counts = db.table_counts()
        health.append(
            {
                "title": "Local state database",
                "value": "Integrity OK" if integrity_ok else "Integrity check failed",
                "detail": f"SQLite WAL · {counts['events']} events · {counts['backups']} backups · {counts['transactions']} transactions · SHA-256 verified backups",
                "tone": "good" if integrity_ok else "bad",
            }
        )
        self._update_health(health)
        self._update_activity(db.list_events(limit=8))

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "overview.models_metric": self.models_metric,
            "overview.recs_metric": self.recs_metric,
            "overview.allowance_metric": self.allowance_metric,
            "overview.service_metric": self.service_metric,
        }
        apply_tooltips(mapping)
