"""Activity Log workspace: searchable, redacted maintenance and safety history."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..formatting import format_datetime, tone_color
from ..widgets import Banner, Card, MetricCard, SearchField, StyledTable
from ..tooltips import apply_tooltips
from .base import BasePage

WINDOW_LIMIT = 2000
DISPLAY_LIMIT = 400

LEVEL_TONE = {
    "info": "info",
    "notice": "info",
    "warning": "warn",
    "error": "bad",
    "critical": "bad",
}


class ActivityPage(BasePage):
    TITLE = "Activity Log"
    SUBTITLE = "Every check, recommendation, transaction, notification and service event is recorded locally with secrets redacted."
    help_topic = "activity-log"

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        self._events: list[dict[str, Any]] = []

        metrics = QHBoxLayout()
        metrics.setSpacing(14)
        self.total_metric = MetricCard("Events stored")
        self.warn_metric = MetricCard("Warnings & errors")
        self.cat_metric = MetricCard("Categories")
        self.db_metric = MetricCard("Storage integrity")
        for card in (self.total_metric, self.warn_metric, self.cat_metric, self.db_metric):
            metrics.addWidget(card, 1)
        self.layout_.addLayout(metrics)

        self.banner = Banner(
            "info",
            "Local, redacted history",
            "No prompts, credentials, auth.json contents, account identifiers or project source are written to this log. Errors are scrubbed of token-like values before storage.",
        )
        self.layout_.addWidget(self.banner)

        self.card = Card("Event history", "Newest first. Select a row to read the full redacted detail and structured fields.")
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.level_filter = QComboBox()
        self.level_filter.addItem("All levels", "all")
        for level in ("info", "warning", "error", "critical"):
            self.level_filter.addItem(level.capitalize(), level)
        self.level_filter.currentIndexChanged.connect(self._apply_filter)
        self.category_filter = QComboBox()
        self.category_filter.addItem("All categories", "all")
        self.category_filter.currentIndexChanged.connect(self._apply_filter)
        self.search = SearchField("Search title, detail or category…")
        self.search.textChanged.connect(self._apply_filter)
        self.refresh_button = QPushButton("Reload")
        self.refresh_button.clicked.connect(self.window.refresh_current)
        self.export_button = QPushButton("Export diagnostics…")
        self.export_button.clicked.connect(lambda: self.window.export_diagnostics())
        self.count_label = QLabel("")
        self.count_label.setObjectName("faint")
        toolbar.addWidget(self.level_filter)
        toolbar.addWidget(self.category_filter)
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.refresh_button)
        toolbar.addWidget(self.export_button)
        self.card.body.addLayout(toolbar)

        self.table = StyledTable(["Time", "Level", "Category", "Title", "Detail", "Actor"])
        self.table.setMinimumHeight(300)
        self.table.itemSelectionChanged.connect(self._show_detail)
        self.card.body.addWidget(self.table)

        detail_row = QHBoxLayout()
        detail_row.setSpacing(8)
        caption = QLabel("SELECTED EVENT")
        caption.setObjectName("sectionLabel")
        self.count_label.setContentsMargins(0, 0, 0, 0)
        detail_row.addWidget(caption)
        detail_row.addWidget(self.count_label, 1, Qt.AlignmentFlag.AlignRight)
        self.card.body.addLayout(detail_row)
        self.detail = QLabel("Select an event to inspect it.")
        self.detail.setObjectName("mono")
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail.setMinimumHeight(46)
        self.card.body.addWidget(self.detail)
        self.layout_.addWidget(self.card)
        self.layout_.addStretch(1)
        self._wire_tooltips()

    def refresh(self) -> None:
        colors = self.colors
        self.banner.set_colors(colors)
        db = self.engine.db
        self._events = db.list_events(limit=WINDOW_LIMIT)
        counts = db.table_counts()
        categories = sorted({str(e.get("category") or "") for e in self._events if e.get("category")})
        current_cat = self.category_filter.currentData()
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem("All categories", "all")
        for category in categories:
            self.category_filter.addItem(category.replace("_", " ").capitalize(), category)
        idx = self.category_filter.findData(current_cat)
        self.category_filter.setCurrentIndex(max(0, idx))
        self.category_filter.blockSignals(False)

        warnings = sum(1 for e in self._events if e.get("level") in ("warning", "error", "critical"))
        self.total_metric.set(counts.get("events", len(self._events)), "Retained event rows in SQLite", badge_text="SQLITE", badge_tone="info")
        self.warn_metric.set(
            warnings,
            "Warnings, errors and critical events in the current window.",
            badge_text="REVIEW" if warnings else "CLEAR",
            badge_tone="warn" if warnings else "good",
        )
        self.cat_metric.set(len(categories), ", ".join(c.replace("_", " ") for c in categories[:4]) + ("…" if len(categories) > 4 else "") if categories else "No events yet.", badge_text=f"{len(categories)} TYPES", badge_tone="neutral")
        ok, detail = db.integrity_check()
        self.db_metric.set(
            "OK" if ok else "FAILED",
            f"integrity_check: {detail} · {counts.get('service_runs', 0)} service run(s)",
            badge_text="VERIFIED" if ok else "CHECK",
            badge_tone="good" if ok else "bad",
        )
        self._apply_filter()

    def _filtered(self) -> list[dict[str, Any]]:
        level = str(self.level_filter.currentData() or "all")
        category = str(self.category_filter.currentData() or "all")
        query = self.search.text().strip().lower()
        result: list[dict[str, Any]] = []
        for event in self._events:
            if level != "all" and event.get("level") != level:
                continue
            if category != "all" and event.get("category") != category:
                continue
            if query:
                hay = " ".join(str(event.get(k, "")) for k in ("title", "detail", "category", "actor", "level")).lower()
                if query not in hay:
                    continue
            result.append(event)
        return result

    def _apply_filter(self) -> None:
        if self.level_filter.currentIndex() < 0 or self.category_filter.currentIndex() < 0:
            return
        events = self._filtered()
        shown = events[:DISPLAY_LIMIT]
        rows: list[list[Any]] = []
        for event in shown:
            detail = str(event.get("detail") or "")
            if len(detail) > 110:
                detail = detail[:107] + "…"
            level = str(event.get("level") or "info")
            rows.append(
                [
                    format_datetime(event.get("ts")),
                    (level.capitalize(), tone_color(LEVEL_TONE.get(level, "neutral"), self.colors)),
                    str(event.get("category") or "").replace("_", " ").capitalize(),
                    event.get("title") or "",
                    detail or "—",
                    event.get("actor") or "system",
                ]
            )
        self.table.set_rows(rows, stretch_col=4, widths={0: 130, 1: 85, 2: 120, 3: 250, 5: 80})
        suffix = f" (showing newest {len(shown)}; refine filters to narrow)" if len(events) > len(shown) else ""
        self.count_label.setText(f"{len(events)} matching event(s){suffix}")
        if shown:
            self.table.selectRow(0)
        else:
            self.detail.setText("No events match the current filters.")

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "activity.metrics": self.total_metric,
            "activity.event_table": self.table,
            "activity.level_filter": self.level_filter,
            "activity.category_filter": self.category_filter,
            "activity.search": self.search,
            "activity.reload_button": self.refresh_button,
            "activity.export_button": self.export_button,
            "activity.event_detail": self.detail,
        }
        apply_tooltips(mapping)

    def _show_detail(self) -> None:
        row = self.table.selected_row()
        events = self._filtered()[:DISPLAY_LIMIT]
        if row is None or row >= len(events):
            self.detail.setText("Select an event to inspect it.")
            return
        event = events[row]
        lines = [f"{format_datetime(event.get('ts'))} · {event.get('level')} · {event.get('category')} · {event.get('actor')}", str(event.get("title") or "")]
        if event.get("detail"):
            lines.append(str(event["detail"]))
        data = event.get("data")
        if isinstance(data, dict) and data:
            compact = ", ".join(f"{k}={v}" for k, v in list(data.items())[:8])
            if len(compact) > 420:
                compact = compact[:417] + "…"
            lines.append("data: " + compact)
        self.detail.setText("\n".join(lines))
