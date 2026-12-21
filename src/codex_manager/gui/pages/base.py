"""Base class for workspace pages."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

from ...engine import CodexManagerEngine


class BasePage(QWidget):
    TITLE = "Workspace"
    SUBTITLE = ""
    help_topic: str | None = None

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(parent)
        self.window = window
        self.engine: CodexManagerEngine = window.engine
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setObjectName("scrollContent")
        self.layout_ = QVBoxLayout(self.content)
        self.layout_.setContentsMargins(24, 20, 24, 26)
        self.layout_.setSpacing(16)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll)

    @property
    def colors(self) -> dict[str, str]:
        return self.window.colors

    def refresh(self) -> None:  # pragma: no cover - overridden
        raise NotImplementedError

    def add_row(self, *widgets: QWidget, stretches: list[int] | None = None) -> None:
        from PySide6.QtWidgets import QHBoxLayout

        row = QHBoxLayout()
        row.setSpacing(14)
        for index, widget in enumerate(widgets):
            row.addWidget(widget, stretches[index] if stretches and index < len(stretches) else 1)
        self.layout_.addLayout(row)

    def muted(self, text: str, *, object_name: str = "muted", wrap: bool = True) -> QLabel:
        label = QLabel(text)
        label.setObjectName(object_name)
        label.setWordWrap(wrap)
        return label
