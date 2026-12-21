"""Small dependency-free custom charts drawn with QPainter."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .formatting import compact_number


class UsageBarChart(QWidget):
    """Measured daily-bucket bar chart. Never interpolates missing dates."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._data: list[dict[str, Any]] = []
        self._colors: dict[str, str] = {
            "primary": "#2559D8",
            "border": "#E1E7F0",
            "muted": "#64708A",
            "faint": "#8A96AB",
            "text": "#182234",
            "card": "#FFFFFF",
        }
        self.setMinimumHeight(170)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self._bars: list[tuple[QRectF, dict[str, Any]]] = []

    def set_colors(self, colors: dict[str, str]) -> None:
        self._colors = colors
        self.update()

    def set_data(self, buckets: list[dict[str, Any]], limit: int = 40) -> None:
        self._data = [b for b in buckets if isinstance(b.get("tokens"), (int, float))][-limit:]
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width, height = self.width(), self.height()
        left, right, top, bottom = 60.0, 6.0, 10.0, 26.0
        plot = QRectF(left, top, max(10.0, width - left - right), max(10.0, height - top - bottom))
        muted = QColor(self._colors["muted"])
        faint = QColor(self._colors["faint"])
        border = QColor(self._colors["border"])
        primary = QColor(self._colors["primary"])
        text = QColor(self._colors["text"])
        self._bars = []
        if not self._data:
            painter.setPen(muted)
            painter.setFont(QFont("Noto Sans", 10))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No measured daily buckets available")
            return
        max_tokens = max(float(b["tokens"]) for b in self._data) or 1.0
        # Horizontal grid + y labels (4 ticks incl. zero).
        painter.setFont(QFont("Noto Sans", 8))
        ticks = 4
        for i in range(ticks + 1):
            frac = i / ticks
            y = plot.bottom() - frac * plot.height()
            painter.setPen(QPen(border, 1, Qt.PenStyle.DotLine))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(faint)
            value = max_tokens * frac
            painter.drawText(QRectF(0, y - 9, left - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, compact_number(value))
        n = len(self._data)
        slot = plot.width() / max(1, n)
        bar_width = max(3.0, min(26.0, slot * 0.62))
        for index, bucket in enumerate(self._data):
            tokens = float(bucket["tokens"])
            bar_height = max(2.0, plot.height() * (tokens / max_tokens)) if tokens > 0 else 0.5
            x = plot.left() + index * slot + (slot - bar_width) / 2
            y = plot.bottom() - bar_height
            rect = QRectF(x, y, bar_width, bar_height)
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            if tokens >= max_tokens:
                gradient.setColorAt(0.0, primary.lighter(112))
                gradient.setColorAt(1.0, primary)
            else:
                base = QColor(primary)
                base.setAlpha(155)
                gradient.setColorAt(0.0, base.lighter(108))
                gradient.setColorAt(1.0, base)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(rect, min(4.0, bar_width / 2.5), min(4.0, bar_width / 2.5))
            self._bars.append((rect, bucket))
        # X labels: up to 5 evenly spaced dates.
        label_count = min(5, n)
        painter.setPen(muted)
        used_indices: set[int] = set()
        for k in range(label_count):
            idx = round(k * (n - 1) / max(1, label_count - 1)) if label_count > 1 else 0
            if idx in used_indices:
                continue
            used_indices.add(idx)
            date = str(self._data[idx]["date"])
            label = date[5:]  # MM-DD
            x = plot.left() + (idx + 0.5) * slot
            align = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
            rect = QRectF(x - 30, plot.bottom() + 7, 60, 18)
            painter.drawText(rect, align, label)
        painter.end()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        pos = event.position()
        for rect, bucket in self._bars:
            if rect.adjusted(-3, -3, 3, 3).contains(pos):
                QToolTip.showText(event.globalPosition().toPoint(), f"{bucket['date']}\n{int(bucket['tokens']):,} tokens", self)
                return
        QToolTip.hideText()
        super().mouseMoveEvent(event)


class MiniBars(QWidget):
    """Compact inline bar chart for per-day usage in list/detail rows."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._data: list[float] = []
        self._color = QColor("#2559D8")
        self.setMinimumHeight(34)
        self.setMaximumHeight(34)

    def set_data(self, values: list[float], color: str) -> None:
        self._data = values
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self._data:
            painter.end()
            return
        w, h = self.width(), self.height()
        maximum = max(self._data) or 1.0
        slot = w / len(self._data)
        bar = max(1.5, slot * 0.62)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        for i, value in enumerate(self._data):
            bh = max(1.0, (h - 4) * (value / maximum)) if value > 0 else 0.0
            painter.drawRoundedRect(QRectF(i * slot + (slot - bar) / 2, h - bh, bar, bh), 1.2, 1.2)
        painter.end()
