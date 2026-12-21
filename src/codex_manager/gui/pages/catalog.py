"""Model Catalog workspace: measured native catalog with compatibility flags."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..formatting import effort_label, format_age, format_datetime, tone_color
from ..widgets import Badge, Banner, Card, MetricCard, SearchField, StyledTable
from ..tooltips import apply_tooltips
from .base import BasePage


def model_status(model: dict[str, Any]) -> tuple[str, str]:
    """Return (label, tone) for a normalized catalog model."""
    if model.get("hidden") and model.get("upgrade"):
        return "Deprecated", "warn"
    if model.get("hidden"):
        return "Hidden", "neutral"
    if model.get("deprecated"):
        return "Deprecated", "warn"
    return "Available", "good"


class ModelCatalogPage(BasePage):
    TITLE = "Model Catalog"
    SUBTITLE = "Measured model metadata from the native Codex app-server catalog (no inference)."
    help_topic = "check-now"

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        self._models: list[dict[str, Any]] = []

        metric_row = QHBoxLayout()
        metric_row.setSpacing(14)
        self.source_metric = MetricCard("Catalog source")
        self.visible_metric = MetricCard("Visible models")
        self.deprecated_metric = MetricCard("Deprecated / hidden")
        self.default_metric = MetricCard("Default model")
        for card in (self.source_metric, self.visible_metric, self.deprecated_metric, self.default_metric):
            metric_row.addWidget(card, 1)
        self.layout_.addLayout(metric_row)

        self.banner = Banner("info", "", "")
        self.banner.set_colors(self.colors)
        self.layout_.addWidget(self.banner)

        self.card = Card("Native model catalog", "Model IDs, reasoning levels, modalities and official upgrade metadata.")
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = SearchField("Search models, IDs or upgrades…")
        self.search.textChanged.connect(self._apply_filter)
        self.filter = QComboBox()
        self.filter.addItem("All models", "all")
        self.filter.addItem("Available", "available")
        self.filter.addItem("Deprecated / hidden", "hidden")
        self.filter.addItem("Default only", "default")
        self.filter.currentIndexChanged.connect(self._apply_filter)
        self.count_label = QLabel("")
        self.count_label.setObjectName("faint")
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.filter)
        toolbar.addWidget(self.count_label)
        self.card.body.addLayout(toolbar)

        self.table = StyledTable(["Model ID", "Display name", "Status", "Default effort", "Supported reasoning", "Modalities", "Official upgrade", "Service tiers"])
        self.table.setMinimumHeight(470)
        self.table.setSelectionBehavior(StyledTable.SelectionBehavior.SelectRows)
        self.table.itemSelectionChanged.connect(self._show_detail)
        self.card.body.addWidget(self.table)
        self.detail_label = QLabel("Select a model to inspect its catalog description.")
        self.detail_label.setObjectName("muted")
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.card.body.addWidget(self.detail_label)
        self.layout_.addWidget(self.card)
        self.layout_.addStretch(1)
        self._wire_tooltips()

    def refresh(self) -> None:
        catalog = self.engine.latest_catalog()
        colors = self.colors
        self.banner.set_colors(colors)
        if catalog is None or not catalog.models:
            self._models = []
            self.source_metric.set("Unavailable", "Run Check Now to query model/list.", badge_text="NONE", badge_tone="neutral")
            self.visible_metric.set("—", "No catalog captured.")
            self.deprecated_metric.set("—", "No catalog captured.")
            self.default_metric.set("—", "No default reported.")
            self.banner.set_content("warn", "No model catalog yet", "Run Check Now. Codex Manager calls model/list with pagination and includeHidden=true; no model inference occurs.")
            self.table.setRowCount(0)
            self.count_label.setText("0 models")
            self.detail_label.setText("No models available.")
            return
        self._models = list(catalog.models)
        live = catalog.source == "app-server"
        authoritative = catalog.authoritative_now
        tone = "good" if live and catalog.complete and catalog.fresh else "warn" if catalog.complete else "bad"
        source_label = "LIVE" if live else "CACHED"
        self.source_metric.set(
            "Live app-server" if live else "Cached file",
            f"Checked {format_age(catalog.checked_at)} · {format_datetime(catalog.checked_at)}",
            badge_text=source_label,
            badge_tone=tone,
        )
        visible = [m for m in self._models if not m.get("hidden")]
        hidden = [m for m in self._models if m.get("hidden")]
        deprecated = [m for m in self._models if m.get("hidden") and m.get("upgrade")]
        self.visible_metric.set(
            len(visible),
            f"of {len(self._models)} models returned with includeHidden=true",
            badge_text="MEASURED",
            badge_tone="good",
        )
        self.deprecated_metric.set(
            len(hidden),
            f"{len(deprecated)} carry an official upgrade path",
            badge_text="REVIEW" if deprecated else "NONE",
            badge_tone="warn" if deprecated else "good",
        )
        default_model = next((m for m in self._models if m.get("is_default")), None)
        if default_model:
            self.default_metric.set(
                default_model["id"],
                f"{effort_label(default_model.get('default_reasoning_effort', ''))} default effort · marked isDefault by Codex",
                badge_text="DEFAULT",
                badge_tone="info",
            )
        else:
            self.default_metric.set("—", "Catalog did not mark a default model.")
        if authoritative:
            self.banner.set_content(
                "good",
                "Live, complete and authoritative",
                "This snapshot can confirm removals and official upgrades in Automatic Maintenance or Adaptive Optimization. Monitor Only still records recommendations without changing anything.",
            )
        elif live and catalog.complete:
            self.banner.set_content("info", "Live catalog captured", catalog.note or "Complete catalog returned by app-server.")
        else:
            self.banner.set_content(
                "warn",
                "Cached catalog — advisory only",
                catalog.note or "A cached catalog cannot confirm model removals and never triggers automatic replacement.",
            )
        self._apply_filter()

    def _current_filter(self) -> str:
        return str(self.filter.currentData() or "all")

    def _apply_filter(self) -> None:
        if self.filter.currentIndex() < 0:
            return
        query = self.search.text().strip().lower()
        mode = self._current_filter()
        filtered: list[dict[str, Any]] = []
        for model in self._models:
            if mode == "available" and model.get("hidden"):
                continue
            if mode == "hidden" and not model.get("hidden"):
                continue
            if mode == "default" and not model.get("is_default"):
                continue
            haystack = " ".join(
                str(model.get(k, "")) for k in ("id", "display_name", "description", "upgrade")
            ).lower()
            if query and query not in haystack:
                continue
            filtered.append(model)
        rows: list[list[Any]] = []
        for model in filtered:
            status, tone = model_status(model)
            status_color = tone_color(tone, self.colors)
            levels = ", ".join(model.get("reasoning_levels") or []) or "—"
            modalities = ", ".join(model.get("input_modalities") or []) or "—"
            upgrade = model.get("upgrade") or "—"
            tiers = ", ".join(t.get("name") or t.get("id") or "" for t in (model.get("service_tiers") or []) if t.get("name") or t.get("id")) or "Standard"
            rows.append(
                [
                    model["id"],
                    model.get("display_name") or model["id"],
                    (status, status_color),
                    effort_label(model.get("default_reasoning_effort", "")),
                    levels,
                    modalities,
                    upgrade,
                    tiers,
                ]
            )
        self.table.set_rows(rows, stretch_col=4, widths={0: 170, 1: 170, 2: 100, 3: 105, 5: 125, 6: 155, 7: 105})
        self.count_label.setText(f"{len(filtered)} of {len(self._models)} models")
        if filtered:
            self.table.selectRow(0)
        else:
            self.detail_label.setText("No models match the current search and filter.")

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "catalog.source_metric": self.source_metric,
            "catalog.visible_metric": self.visible_metric,
            "catalog.deprecated_metric": self.deprecated_metric,
            "catalog.default_metric": self.default_metric,
            "catalog.model_table": self.table,
            "catalog.search_filter": self.search,
        }
        apply_tooltips(mapping)

    def _show_detail(self) -> None:
        row = self.table.selected_row()
        if row is None:
            return
        query = self.search.text().strip().lower()
        mode = self._current_filter()
        filtered: list[dict[str, Any]] = []
        for model in self._models:
            if mode == "available" and model.get("hidden"):
                continue
            if mode == "hidden" and not model.get("hidden"):
                continue
            if mode == "default" and not model.get("is_default"):
                continue
            haystack = " ".join(str(model.get(k, "")) for k in ("id", "display_name", "description", "upgrade")).lower()
            if query and query not in haystack:
                continue
            filtered.append(model)
        if row >= len(filtered):
            return
        model = filtered[row]
        parts = [f"{model['id']} — {model.get('description') or 'No description returned by Codex.'}"]
        upgrade_info = model.get("upgrade_info") or {}
        if model.get("upgrade"):
            line = f"Official upgrade target: {model['upgrade']}"
            if model.get("retirement_at"):
                from ..formatting import format_datetime as _fmt

                line += f" · retirement {_fmt(model['retirement_at'])}"
            if model.get("upgrade_copy"):
                line += f" · {model['upgrade_copy']}"
            del upgrade_info
            parts.append(line)
        if model.get("default_reasoning_effort"):
            parts.append(f"Default reasoning effort: {effort_label(model['default_reasoning_effort'])}")
        self.detail_label.setText("  ·  ".join(parts))
