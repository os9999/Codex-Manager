"""Light and dark palettes and the application stylesheet."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

LIGHT: dict[str, str] = {
    "name": "light",
    "bg": "#F3F6FB",
    "bg_alt": "#EEF2F8",
    "sidebar": "#FFFFFF",
    "topbar": "#FFFFFF",
    "card": "#FFFFFF",
    "card2": "#F7F9FC",
    "input": "#FFFFFF",
    "border": "#E1E7F0",
    "border_strong": "#CBD5E3",
    "text": "#182234",
    "muted": "#5F6C84",
    "faint": "#8A96AB",
    "primary": "#2559D8",
    "primary_hover": "#1C48B8",
    "primary_soft": "#EAF0FF",
    "primary_text": "#FFFFFF",
    "green": "#147A4B",
    "green_soft": "#E6F6ED",
    "amber": "#9A5A06",
    "amber_soft": "#FFF3DC",
    "red": "#B42318",
    "red_soft": "#FDECEA",
    "purple": "#6637C8",
    "purple_soft": "#F1EBFE",
    "teal": "#0B7285",
    "teal_soft": "#E3F5F8",
    "hover": "#F1F5FB",
    "selection": "#E8EFFF",
    "table_alt": "#FAFBFD",
    "shadow": "#DCE3EE",
    "code_bg": "#F6F8FC",
    "nav_text": "#4C5A73",
}

DARK: dict[str, str] = {
    "name": "dark",
    "bg": "#0C121D",
    "bg_alt": "#101827",
    "sidebar": "#0F1624",
    "topbar": "#0F1624",
    "card": "#151E2E",
    "card2": "#1A2437",
    "input": "#0E1624",
    "border": "#243149",
    "border_strong": "#33435F",
    "text": "#E7EEF9",
    "muted": "#98A7C0",
    "faint": "#6E7F9D",
    "primary": "#3E7BFF",
    "primary_hover": "#5D91FF",
    "primary_soft": "#1B2D4F",
    "primary_text": "#FFFFFF",
    "green": "#4BD08B",
    "green_soft": "#14382A",
    "amber": "#F0B057",
    "amber_soft": "#3B2C17",
    "red": "#FF7D74",
    "red_soft": "#3E2025",
    "purple": "#B594FF",
    "purple_soft": "#2A2248",
    "teal": "#5BC8DA",
    "teal_soft": "#123440",
    "hover": "#1A263A",
    "selection": "#1D2F52",
    "table_alt": "#182233",
    "shadow": "#080C14",
    "code_bg": "#0E1624",
    "nav_text": "#A7B5CB",
}


def resolve_theme(preference: str, app: QApplication | None = None) -> dict[str, str]:
    if preference == "dark":
        return DARK
    if preference == "light":
        return LIGHT
    if app is not None:
        try:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return DARK
        except Exception:
            pass
    return LIGHT


def build_stylesheet(p: dict[str, str]) -> str:
    return f"""
* {{
    font-family: "Noto Sans", "Ubuntu", "DejaVu Sans", sans-serif;
    font-size: 13px;
    color: {p['text']};
}}
QMainWindow, QWidget#root, QWidget#contentRoot, QDialog {{ background: {p['bg']}; }}
QWidget#sidebar {{ background: {p['sidebar']}; border-right: 1px solid {p['border']}; }}
QWidget#topbar {{ background: {p['topbar']}; border-bottom: 1px solid {p['border']}; }}
QWidget#scrollContent {{ background: {p['bg']}; }}
QScrollArea {{ border: none; background: transparent; }}
QLabel#brandTitle {{ font-size: 17px; font-weight: 700; color: {p['text']}; }}
QLabel#brandSubtitle {{ font-size: 11px; color: {p['muted']}; }}
QLabel#pageTitle {{ font-size: 21px; font-weight: 700; color: {p['text']}; }}
QLabel#pageSubtitle {{ font-size: 12px; color: {p['muted']}; }}
QLabel#cardTitle {{ font-size: 14px; font-weight: 700; color: {p['text']}; }}
QLabel#cardSubtitle {{ font-size: 12px; color: {p['muted']}; }}
QLabel#sectionLabel {{ font-size: 11px; font-weight: 700; color: {p['muted']}; }}
QLabel#muted {{ color: {p['muted']}; }}
QLabel#faint {{ color: {p['faint']}; font-size: 12px; }}
QLabel#mono {{ font-family: "DejaVu Sans Mono", "Liberation Mono", monospace; font-size: 12px; color: {p['text']}; }}
QLabel#metricLabel {{ font-size: 11px; font-weight: 700; color: {p['muted']}; }}
QLabel#metricValue {{ font-size: 26px; font-weight: 800; color: {p['text']}; }}
QLabel#metricCaption {{ font-size: 12px; color: {p['muted']}; }}
QLabel#bigValue {{ font-size: 18px; font-weight: 700; color: {p['text']}; }}
QLabel#link {{ color: {p['primary']}; font-weight: 600; }}
QLabel#badge {{
    padding: 3px 9px;
    border-radius: 10px;
    font-size: 11px;
    font-weight: 700;
    background: {p['card2']};
    color: {p['muted']};
}}
QLabel#badge[tone="good"] {{ background: {p['green_soft']}; color: {p['green']}; }}
QLabel#badge[tone="warn"] {{ background: {p['amber_soft']}; color: {p['amber']}; }}
QLabel#badge[tone="bad"] {{ background: {p['red_soft']}; color: {p['red']}; }}
QLabel#badge[tone="info"] {{ background: {p['primary_soft']}; color: {p['primary']}; }}
QLabel#badge[tone="purple"] {{ background: {p['purple_soft']}; color: {p['purple']}; }}
QLabel#badge[tone="teal"] {{ background: {p['teal_soft']}; color: {p['teal']}; }}
QFrame#card {{
    background: {p['card']};
    border: 1px solid {p['border']};
    border-radius: 12px;
}}
QFrame#innerCard {{
    background: {p['card2']};
    border: 1px solid {p['border']};
    border-radius: 10px;
}}
QFrame#banner {{
    background: {p['primary_soft']};
    border: 1px solid {p['border']};
    border-radius: 10px;
}}
QFrame#banner[tone="warn"] {{ background: {p['amber_soft']}; }}
QFrame#banner[tone="bad"] {{ background: {p['red_soft']}; }}
QFrame#banner[tone="good"] {{ background: {p['green_soft']}; }}
QFrame#banner[tone="neutral"] {{ background: {p['card2']}; }}
QFrame#sidebarFooter {{
    background: {p['card2']};
    border: 1px solid {p['border']};
    border-radius: 10px;
}}
QListWidget#navList {{
    background: transparent;
    border: none;
    outline: 0;
}}
QListWidget#navList::item {{
    color: {p['nav_text']};
    padding: 9px 11px;
    margin: 2px 8px;
    border-radius: 9px;
    font-size: 13px;
    font-weight: 500;
}}
QListWidget#navList::item:hover {{ background: {p['hover']}; color: {p['text']}; }}
QListWidget#navList::item:selected {{
    background: {p['primary_soft']};
    color: {p['primary']};
    font-weight: 700;
}}
QPushButton {{
    background: {p['card']};
    color: {p['text']};
    border: 1px solid {p['border_strong']};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
    min-height: 18px;
}}
QPushButton:hover {{ background: {p['hover']}; border-color: {p['primary']}; }}
QPushButton:pressed {{ background: {p['primary_soft']}; }}
QPushButton:disabled {{ color: {p['faint']}; background: {p['card2']}; border-color: {p['border']}; }}
QPushButton#primaryButton {{
    background: {p['primary']};
    color: {p['primary_text']};
    border: 1px solid {p['primary']};
}}
QPushButton#primaryButton:hover {{ background: {p['primary_hover']}; border-color: {p['primary_hover']}; }}
QPushButton#primaryButton:disabled {{ background: {p['border']}; border-color: {p['border']}; color: {p['faint']}; }}
QPushButton#dangerButton {{ color: {p['red']}; border-color: {p['border_strong']}; }}
QPushButton#dangerButton:hover {{ background: {p['red_soft']}; border-color: {p['red']}; }}
QPushButton#ghostButton {{ background: transparent; border-color: transparent; color: {p['muted']}; }}
QPushButton#ghostButton:hover {{ background: {p['hover']}; color: {p['text']}; }}
QPushButton#smallButton {{ padding: 4px 10px; font-size: 12px; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit, QTextBrowser {{
    background: {p['input']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 7px;
    padding: 6px 9px;
    selection-background-color: {p['primary']};
    selection-color: {p['primary_text']};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus, QTextBrowser:focus {{
    border: 1px solid {p['primary']};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{ color: {p['faint']}; background: {p['card2']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
    background: {p['card']};
    color: {p['text']};
    border: 1px solid {p['border']};
    selection-background-color: {p['primary_soft']};
    selection-color: {p['text']};
    outline: 0;
}}
QTableWidget {{
    background: {p['card']};
    alternate-background-color: {p['table_alt']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 10px;
    gridline-color: transparent;
    outline: 0;
    selection-background-color: {p['selection']};
    selection-color: {p['text']};
}}
QTableWidget::item {{ padding: 5px 8px; border: none; }}
QHeaderView::section {{
    background: {p['card2']};
    color: {p['muted']};
    border: none;
    border-bottom: 1px solid {p['border']};
    padding: 8px 9px;
    font-size: 11px;
    font-weight: 700;
}}
QTableCornerButton::section {{ background: {p['card2']}; border: none; }}
QListWidget {{
    background: {p['card']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 4px;
    outline: 0;
}}
QListWidget::item {{ padding: 6px 8px; border-radius: 5px; }}
QListWidget::item:selected {{ background: {p['primary_soft']}; color: {p['text']}; }}
QProgressBar {{
    background: {p['card2']};
    border: none;
    border-radius: 5px;
    min-height: 10px;
    max-height: 10px;
    text-align: center;
}}
QProgressBar::chunk {{ background: {p['primary']}; border-radius: 5px; }}
QProgressBar[tone="good"]::chunk {{ background: {p['green']}; }}
QProgressBar[tone="warn"]::chunk {{ background: {p['amber']}; }}
QProgressBar[tone="bad"]::chunk {{ background: {p['red']}; }}
QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; }}
QCheckBox::indicator {{ border: 1px solid {p['border_strong']}; border-radius: 4px; background: {p['input']}; }}
QCheckBox::indicator:checked {{ background: {p['primary']}; border-color: {p['primary']}; }}
QCheckBox::indicator:disabled {{ background: {p['card2']}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p['border_strong']}; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: {p['faint']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p['border_strong']}; border-radius: 4px; min-width: 28px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QSplitter::handle {{ background: transparent; width: 10px; height: 10px; }}
QStatusBar {{ background: {p['topbar']}; border-top: 1px solid {p['border']}; color: {p['muted']}; }}
QStatusBar::item {{ border: none; }}
QToolTip {{ background: {p['card']}; color: {p['text']}; border: 1px solid {p['border_strong']}; padding: 5px; }}
QMenu {{ background: {p['card']}; border: 1px solid {p['border']}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: {p['primary_soft']}; }}
QTextBrowser {{ background: {p['code_bg']}; }}
QPlainTextEdit#codeView {{ background: {p['code_bg']}; font-family: "DejaVu Sans Mono", "Liberation Mono", monospace; font-size: 12px; }}
QWidget#toast {{
    background: {p['text']};
    border-radius: 10px;
}}
QWidget#toast QLabel {{ color: {p['bg']}; font-weight: 600; }}
QWidget#toast[tone="bad"] {{ background: {p['red']}; }}
QWidget#toast[tone="bad"] QLabel {{ color: #FFFFFF; }}
QWidget#toast[tone="good"] {{ background: {p['green']}; }}
QWidget#toast[tone="good"] QLabel {{ color: #FFFFFF; }}
"""


def apply_theme(app: QApplication, palette: dict[str, str], *, widgets: bool = True) -> None:
    app.setStyle("Fusion")
    qpal = QPalette()
    qpal.setColor(QPalette.ColorRole.Window, QColor(palette["bg"]))
    qpal.setColor(QPalette.ColorRole.WindowText, QColor(palette["text"]))
    qpal.setColor(QPalette.ColorRole.Base, QColor(palette["input"]))
    qpal.setColor(QPalette.ColorRole.AlternateBase, QColor(palette["table_alt"]))
    qpal.setColor(QPalette.ColorRole.Text, QColor(palette["text"]))
    qpal.setColor(QPalette.ColorRole.Button, QColor(palette["card"]))
    qpal.setColor(QPalette.ColorRole.ButtonText, QColor(palette["text"]))
    qpal.setColor(QPalette.ColorRole.Highlight, QColor(palette["primary"]))
    qpal.setColor(QPalette.ColorRole.HighlightedText, QColor(palette["primary_text"]))
    qpal.setColor(QPalette.ColorRole.ToolTipBase, QColor(palette["card"]))
    qpal.setColor(QPalette.ColorRole.ToolTipText, QColor(palette["text"]))
    qpal.setColor(QPalette.ColorRole.PlaceholderText, QColor(palette["faint"]))
    app.setPalette(qpal)
    app.setStyleSheet(build_stylesheet(palette))
