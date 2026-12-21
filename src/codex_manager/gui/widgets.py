"""Reusable Qt widgets for Codex Manager."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import icons


def repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def set_tone(widget: QWidget, tone: str) -> None:
    widget.setProperty("tone", tone)
    repolish(widget)


class Badge(QLabel):
    def __init__(self, text: str = "", tone: str = "neutral", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("badge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        set_tone(self, tone)

    def set_state(self, text: str, tone: str) -> None:
        self.setText(text)
        self.set_tone(tone)


class Card(QFrame):
    def __init__(
        self,
        title: str | None = None,
        subtitle: str | None = None,
        *,
        icon_name: str | None = None,
        icon_color: str | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("card")
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(18, 16, 18, 16)
        self.root.setSpacing(12)
        self.header: QHBoxLayout | None = None
        self.header_badge: Badge | None = None
        self.title_label: QLabel | None = None
        self.subtitle_label: QLabel | None = None
        if title is not None:
            header = QHBoxLayout()
            header.setContentsMargins(0, 0, 0, 0)
            header.setSpacing(10)
            if icon_name:
                icon_label = QLabel()
                icon_label.setPixmap(icons.render_pixmap(icon_name, icon_color or "#64748B", 18))
                icon_label.setFixedSize(20, 20)
                icon_label.setAlignment(Qt.AlignmentFlag.AlignTop)
                header.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignTop)
            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            self.title_label = QLabel(title)
            self.title_label.setObjectName("cardTitle")
            text_col.addWidget(self.title_label)
            if subtitle:
                self.subtitle_label = QLabel(subtitle)
                self.subtitle_label.setObjectName("cardSubtitle")
                self.subtitle_label.setWordWrap(True)
                text_col.addWidget(self.subtitle_label)
            header.addLayout(text_col, 1)
            self.header = header
            self.header_badge = Badge("", "neutral")
            self.header_badge.hide()
            header.addWidget(self.header_badge, 0, Qt.AlignmentFlag.AlignTop)
            self.root.addLayout(header)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(10)
        self.root.addLayout(self.body)

    def set_header_badge(self, text: str, tone: str = "neutral") -> None:
        if self.header_badge is not None:
            self.header_badge.set_state(text, tone)
            self.header_badge.show()


class MetricCard(Card):
    def __init__(
        self,
        label: str,
        *,
        icon_name: str | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent=parent)
        self.root.setContentsMargins(16, 14, 16, 14)
        self.root.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.label = QLabel(label.upper())
        self.label.setObjectName("metricLabel")
        top.addWidget(self.label)
        top.addStretch(1)
        self.badge = Badge("", "neutral")
        self.badge.hide()
        top.addWidget(self.badge)
        self.root.addLayout(top)
        self.value_label = QLabel("—")
        self.value_label.setObjectName("metricValue")
        self.value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.root.addWidget(self.value_label)
        self.caption = QLabel("")
        self.caption.setObjectName("metricCaption")
        self.caption.setWordWrap(True)
        self.root.addWidget(self.caption)

    def set(
        self,
        value: Any,
        caption: str = "",
        *,
        badge_text: str | None = None,
        badge_tone: str = "neutral",
        value_tone: str | None = None,
    ) -> None:
        self.value_label.setText(str(value))
        self.caption.setText(caption)
        if badge_text:
            self.badge.set_state(badge_text, badge_tone)
            self.badge.show()
        else:
            self.badge.hide()
        if value_tone:
            self.value_label.setStyleSheet(f"color: {value_tone};")
        else:
            self.value_label.setStyleSheet("")


class Banner(QFrame):
    def __init__(self, tone: str = "info", title: str = "", text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("banner")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(20, 20)
        layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)
        self.text_wrap = QVBoxLayout()
        self.text_wrap.setSpacing(2)
        self.title_label = QLabel("")
        self.title_label.setStyleSheet("font-weight: 700;")
        self.title_label.setWordWrap(True)
        self.body_label = QLabel("")
        self.body_label.setWordWrap(True)
        self.body_label.setObjectName("muted")
        self.text_wrap.addWidget(self.title_label)
        self.text_wrap.addWidget(self.body_label)
        layout.addLayout(self.text_wrap, 1)
        self.action_button = QPushButton("")
        self.action_button.setObjectName("smallButton")
        self.action_button.hide()
        layout.addWidget(self.action_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self._tone = "info"
        self._colors: dict[str, str] = {}
        self.set_content(tone, title, text)

    def set_colors(self, colors: dict[str, str]) -> None:
        self._colors = colors
        self.set_content(self._tone, self.title_label.text(), self.body_label.text())

    def set_content(self, tone: str, title: str, text: str) -> None:
        self._tone = tone
        set_tone(self, tone)
        self.title_label.setText(title)
        self.body_label.setText(text)
        self.body_label.setVisible(bool(text))
        icon_name = {"info": "info", "good": "shield", "warn": "warning", "bad": "warning", "neutral": "info"}.get(tone, "info")
        color = {
            "info": self._colors.get("primary", "#2559D8"),
            "good": self._colors.get("green", "#147A4B"),
            "warn": self._colors.get("amber", "#9A5A06"),
            "bad": self._colors.get("red", "#B42318"),
            "neutral": self._colors.get("muted", "#64708A"),
        }.get(tone, self._colors.get("primary", "#2559D8"))
        self.icon_label.setPixmap(icons.render_pixmap(icon_name, color, 20))


class SearchField(QLineEdit):
    def __init__(self, placeholder: str = "Search…", parent: QWidget | None = None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setMinimumWidth(220)


class StyledTable(QTableWidget):
    _HEADER_TOOLTIPS = {
        "Model ID": "Model identifier returned by the Codex model/list endpoint.",
        "Display name": "Human-readable model name returned by Codex.",
        "Status": "Availability status derived from live catalog metadata.",
        "Default effort": "Default reasoning effort reported by Codex.",
        "Supported reasoning": "Reasoning-effort levels supported by the model.",
        "Modalities": "Input modalities supported by the model.",
        "Official upgrade": "Official upgrade target model, if any.",
        "Service tiers": "Service tiers the model is available on.",
        "Subagent": "Custom subagent name from agents/*.toml.",
        "Model": "Assigned model for the target.",
        "Reasoning": "Assigned reasoning effort for the target.",
        "Verbosity": "Assigned verbosity for the target.",
        "Role category": "Inferred role category for the target.",
        "Description": "Subagent description (truncated for display).",
        "Instructions": "Size of developer_instructions (content is never displayed).",
        "File": "Managed config file path.",
        "Status": "Parse or availability status.",
        "Backup ID": "Verified backup identifier.",
        "Created": "Backup or transaction creation timestamp.",
        "Files": "Number of files in the backup or transaction plan.",
        "Size": "Total backup size in bytes.",
        "Reason": "Backup reason or transaction reason.",
        "Time": "Event timestamp.",
        "Level": "Event severity level.",
        "Category": "Event category.",
        "Title": "Event title.",
        "Detail": "Event detail.",
        "Actor": "Event actor (user/system/service).",
        "Target": "Configuration target name.",
        "Type": "Target type (base, profile, agent, subagent default).",
        "Catalog note": "Catalog-derived note for the target.",
        "Catalog status": "Catalog availability status for the model.",
        "Retirement": "Reported retirement date for deprecated models.",
        "Priority": "Recommendation priority.",
        "Current → Proposed": "Current value and proposed replacement.",
        "Risk": "Estimated risk level of the change.",
    }

    def __init__(self, columns: list[str], parent: QWidget | None = None, *, multi: bool = False):
        super().__init__(0, len(columns), parent)
        self._columns = columns
        self.setHorizontalHeaderLabels(columns)
        self._apply_header_tooltips()
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(38)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection if multi else QAbstractItemView.SelectionMode.SingleSelection
        )
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setWordWrap(False)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setStretchLastSection(True)
        header.setMinimumSectionSize(52)
        self.setMinimumHeight(160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def _apply_header_tooltips(self) -> None:
        for index, name in enumerate(self._columns):
            tip = self._HEADER_TOOLTIPS.get(name)
            if tip:
                item = self.horizontalHeaderItem(index)
                if item is not None:
                    item.setToolTip(tip)

    def set_columns(self, columns: list[str]) -> None:
        self._columns = columns
        self.setColumnCount(len(columns))
        self.setHorizontalHeaderLabels(columns)
        self._apply_header_tooltips()

    def set_rows(self, rows: list[list[Any]], *, stretch_col: int | None = None, widths: dict[int, int] | None = None) -> None:
        """Populate rows.  Cell values may be str or (str, foreground_hex, tooltip)."""
        self.setSortingEnabled(False)
        self.setRowCount(0)
        self.setRowCount(len(rows))
        mono_font = QFont("DejaVu Sans Mono", 9)
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if isinstance(value, tuple):
                    text = str(value[0])
                    color = value[1] if len(value) > 1 else None
                    tooltip = value[2] if len(value) > 2 else ""
                else:
                    text, color, tooltip = str(value), None, ""
                item = QTableWidgetItem(text)
                item.setToolTip(tooltip or text)
                if color:
                    item.setForeground(QColor(color))
                if mono_font and c == 0 and self._columns and self._columns[0] in ("ID", "Fingerprint", "Time"):
                    pass
                self.setItem(r, c, item)
        header = self.horizontalHeader()
        if widths:
            for col, width in widths.items():
                self.setColumnWidth(col, width)
        header.setStretchLastSection(stretch_col is None)
        if stretch_col is not None:
            for col in range(self.columnCount()):
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            header.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)

    def selected_rows(self) -> list[int]:
        return sorted({index.row() for index in self.selectionModel().selectedRows()}) if self.selectionModel() else []

    def selected_row(self) -> int | None:
        rows = self.selected_rows()
        return rows[0] if rows else None

    def add_badge(self, row: int, col: int, text: str, tone: str = "neutral") -> None:
        badge = Badge(text, tone)
        badge.setContentsMargins(0, 0, 0, 0)
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(6, 3, 6, 3)
        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setCellWidget(row, col, holder)


class ProgressRow(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        top = QHBoxLayout()
        self.title = QLabel("")
        self.title.setStyleSheet("font-weight: 600;")
        self.value_label = QLabel("")
        self.value_label.setStyleSheet("font-weight: 700;")
        top.addWidget(self.title, 1)
        top.addWidget(self.value_label)
        layout.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        layout.addWidget(self.bar)
        self.caption = QLabel("")
        self.caption.setObjectName("faint")
        self.caption.setWordWrap(True)
        layout.addWidget(self.caption)

    def set(self, title: str, percent: float, caption: str, tone: str | None = None) -> None:
        self.title.setText(title)
        pct = max(0.0, min(100.0, float(percent or 0.0)))
        self.value_label.setText(f"{pct:.0f}% used")
        self.bar.setValue(int(round(pct * 10)))
        if tone is None:
            tone = "bad" if pct >= 95 else "warn" if pct >= 75 else "good"
        set_tone(self.bar, tone)
        self.caption.setText(caption)


class EmptyState(QWidget):
    def __init__(self, title: str, description: str, *, icon_name: str = "info", parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 30, 20, 30)
        layout.setSpacing(8)
        self.icon_label = QLabel()
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.icon_label)
        self.title_label = QLabel(title)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet("font-size: 15px; font-weight: 700;")
        layout.addWidget(self.title_label)
        self.desc_label = QLabel(description)
        self.desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.desc_label.setWordWrap(True)
        self.desc_label.setObjectName("muted")
        layout.addWidget(self.desc_label)
        self.set_icon(icon_name)

    def set_icon(self, name: str, color: str = "#8A96AB") -> None:
        self.icon_label.setPixmap(icons.render_pixmap(name, color, 30))


class ToolbarRow(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(8)

    def add(self, widget: QWidget, stretch: int = 0) -> None:
        self.layout.addWidget(widget, stretch)

    def add_stretch(self) -> None:
        self.layout.addStretch(1)


class ClickableCard(Card):
    clicked = Signal()

    def mousePressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self.clicked.emit()
        super().mousePressEvent(event)


def clear_layout(layout) -> None:  # type: ignore[no-untyped-def]
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        child_layout = item.layout()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif child_layout is not None:
            clear_layout(child_layout)
