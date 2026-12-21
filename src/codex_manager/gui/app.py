"""Desktop application entry point and main window for Codex Manager."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_ID, APP_NAME, __version__
from ..engine import CodexManagerEngine
from ..paths import AppPaths
from ..redaction import safe_error
from ..settings import MODE_LABELS
from . import icons
from .formatting import format_age
from .pages.activity import ActivityPage
from .pages.base import BasePage
from .pages.catalog import ModelCatalogPage
from .pages.help import HelpPage
from .pages.optimization import OptimizationPage
from .pages.overview import OverviewPage
from .pages.profiles import ProfilesPage
from .pages.recovery import RecoveryPage
from .pages.settings import SettingsPage
from .pages.subagents import SubagentsPage
from .pages.updates import UpdatesPage
from .pages.usage import UsagePage
from .theme import apply_theme, resolve_theme
from .widgets import Badge, repolish

LOGGER = logging.getLogger("codex_manager.gui")

WORKSPACES: list[tuple[str, str, str]] = [
    ("overview", "Overview", "overview"),
    ("catalog", "Model Catalog", "catalog"),
    ("profiles", "Profiles", "profiles"),
    ("subagents", "Subagents", "subagents"),
    ("usage", "Usage Intelligence", "usage"),
    ("optimization", "Optimization", "optimization"),
    ("updates", "Updates & Migration", "updates"),
    ("recovery", "Backups & Recovery", "backups"),
    ("activity", "Activity Log", "activity"),
    ("settings", "Settings", "settings"),
    ("help", "Help & Documentation", "help"),
]

PAGE_CLASSES: dict[str, type[BasePage]] = {
    "overview": OverviewPage,
    "catalog": ModelCatalogPage,
    "profiles": ProfilesPage,
    "subagents": SubagentsPage,
    "usage": UsagePage,
    "optimization": OptimizationPage,
    "updates": UpdatesPage,
    "recovery": RecoveryPage,
    "activity": ActivityPage,
    "settings": SettingsPage,
    "help": HelpPage,
}


class TaskThread(QThread):
    """Runs one engine operation off the UI thread and reports the outcome."""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.fn = fn

    def run(self) -> None:  # noqa: D401 - QThread entry point
        try:
            result = self.fn()
        except Exception as exc:
            LOGGER.exception("Background task failed")
            self.failed.emit(safe_error(exc))
            return
        self.succeeded.emit(result)


class MainWindow(QMainWindow):
    def __init__(
        self,
        engine: CodexManagerEngine | None = None,
        *,
        workspace: str | None = None,
        theme_override: str | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.engine = engine or CodexManagerEngine(AppPaths.from_env())
        self.theme_override = theme_override
        self.colors: dict[str, str] = resolve_theme(theme_override or self.engine.settings().theme, QApplication.instance())
        self._task: TaskThread | None = None
        self._task_callbacks: dict[str, Any] = {}
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self.dismiss_toast)
        self._nav_items: list[QListWidgetItem] = []
        self.pages: dict[str, BasePage] = {}

        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setWindowIcon(icons.app_icon())
        self.setMinimumSize(1120, 720)
        self.resize(1480, 940)

        root = QWidget()
        root.setObjectName("root")
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        # ---------------- sidebar ----------------
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(236)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(0, 16, 0, 14)
        side_layout.setSpacing(10)

        brand_row = QWidget()
        brand_layout = QHBoxLayout(brand_row)
        brand_layout.setContentsMargins(16, 2, 14, 6)
        brand_layout.setSpacing(10)
        self.brand_icon = QLabel()
        self.brand_icon.setFixedSize(38, 38)
        brand_layout.addWidget(self.brand_icon)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        title = QLabel(APP_NAME)
        title.setObjectName("brandTitle")
        subtitle = QLabel(f"v{__version__} · Native maintenance")
        subtitle.setObjectName("brandSubtitle")
        brand_text.addWidget(title)
        brand_text.addWidget(subtitle)
        brand_layout.addLayout(brand_text, 1)
        side_layout.addWidget(brand_row)

        nav_caption = QLabel("WORKSPACES")
        nav_caption.setObjectName("sectionLabel")
        nav_caption.setContentsMargins(20, 4, 16, 0)
        side_layout.addWidget(nav_caption)

        self.nav = QListWidget()
        self.nav.setObjectName("navList")
        self.nav.setIconSize(QSize(18, 18))
        self.nav.setSpacing(1)
        self.nav.setFrameShape(QFrame.Shape.NoFrame)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.nav.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        for key, label, icon_name in WORKSPACES:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setSizeHint(QSize(180, 38))
            self.nav.addItem(item)
            self._nav_items.append(item)
        self.nav.currentRowChanged.connect(self._nav_changed)
        side_layout.addWidget(self.nav, 1)

        self.side_footer = QFrame()
        self.side_footer.setObjectName("sidebarFooter")
        footer_layout = QVBoxLayout(self.side_footer)
        footer_layout.setContentsMargins(12, 10, 12, 11)
        footer_layout.setSpacing(4)
        footer_top = QHBoxLayout()
        footer_top.setSpacing(6)
        self.footer_mode = Badge("MONITOR ONLY", "info")
        footer_top.addWidget(self.footer_mode)
        footer_top.addStretch(1)
        footer_layout.addLayout(footer_top)
        self.footer_service = QLabel("")
        self.footer_service.setObjectName("faint")
        self.footer_service.setWordWrap(True)
        footer_layout.addWidget(self.footer_service)
        self.footer_data = QLabel(f"User data: {self.engine.paths.data_dir}")
        self.footer_data.setObjectName("faint")
        self.footer_data.setWordWrap(True)
        self.footer_data.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        footer_layout.addWidget(self.footer_data)
        footer_wrap = QWidget()
        fw_layout = QVBoxLayout(footer_wrap)
        fw_layout.setContentsMargins(12, 0, 12, 0)
        fw_layout.addWidget(self.side_footer)
        side_layout.addWidget(footer_wrap)
        root_layout.addWidget(sidebar)

        # ---------------- right column ----------------
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        root_layout.addWidget(right, 1)

        topbar = QWidget()
        topbar.setObjectName("topbar")
        topbar.setFixedHeight(58)
        top_layout = QHBoxLayout(topbar)
        top_layout.setContentsMargins(22, 0, 22, 0)
        top_layout.setSpacing(12)
        self.top_mode = Badge("", "info")
        top_layout.addWidget(self.top_mode)
        self.top_service = QLabel("")
        self.top_service.setObjectName("muted")
        top_layout.addWidget(self.top_service)
        self.top_last = QLabel("")
        self.top_last.setObjectName("faint")
        top_layout.addWidget(self.top_last)
        top_layout.addStretch(1)
        self.theme_button = QPushButton("Theme")
        self.theme_button.setObjectName("ghostButton")
        self.theme_button.setIcon(icons.icon("sun", self.colors["muted"], 16))
        self.theme_button.clicked.connect(self.toggle_theme)
        self.theme_button.setToolTip("Quick switch between light and dark appearance")
        top_layout.addWidget(self.theme_button)
        self.check_button = QPushButton("Check Now")
        self.check_button.setObjectName("primaryButton")
        self.check_button.setIcon(icons.icon("refresh", "#FFFFFF", 16))
        self.check_button.setToolTip("Query native Codex app-server metadata, evaluate policy and apply according to mode. No model inference is invoked.")
        self.check_button.clicked.connect(self.check_now)
        top_layout.addWidget(self.check_button)
        right_layout.addWidget(topbar)

        self.stack = QStackedWidget()
        right_layout.addWidget(self.stack, 1)

        status_bar = QWidget()
        status_bar.setObjectName("statusBar")
        status_bar.setFixedHeight(26)
        status_layout = QHBoxLayout(status_bar)
        status_layout.setContentsMargins(22, 0, 22, 0)
        self.status_busy = QLabel("Ready")
        self.status_busy.setObjectName("faint")
        status_layout.addWidget(self.status_busy, 1)
        self.status_info = QLabel(f"Local-only UI · no network listener · v{__version__}")
        self.status_info.setObjectName("faint")
        status_layout.addWidget(self.status_info)
        right_layout.addWidget(status_bar)

        # Toast overlay (child of the central widget).
        self.toast_frame = QFrame(root)
        self.toast_frame.setObjectName("toast")
        toast_layout = QHBoxLayout(self.toast_frame)
        toast_layout.setContentsMargins(16, 10, 16, 10)
        self.toast_label = QLabel("")
        self.toast_label.setWordWrap(True)
        self.toast_label.setMaximumWidth(640)
        toast_layout.addWidget(self.toast_label)
        self.toast_frame.hide()

        # Build pages.
        for key, _label, _icon_name in WORKSPACES:
            page = PAGE_CLASSES[key](self)
            self.pages[key] = page
            self.stack.addWidget(page)

        self.refresh_chrome()
        self.apply_theme(refresh=False)
        initial = workspace if workspace in self.pages else str(self.engine.db.get_meta("last_workspace") or "overview")
        self.open_workspace(initial if initial in self.pages else "overview")

    # -- appearance ---------------------------------------------------------
    def apply_theme(self, *, refresh: bool = True) -> None:
        app = QApplication.instance()
        preference = self.theme_override or self.engine.settings().theme
        self.colors = resolve_theme(preference, app)
        if app is not None:
            apply_theme(app, self.colors)
        self.brand_icon.setPixmap(icons.app_icon().pixmap(38, 38))
        for item, (_key, _label, icon_name) in zip(self._nav_items, WORKSPACES):
            item.setIcon(icons.icon(icon_name, self.colors["nav_text"], 18, active_color=self.colors["primary"]))
        is_dark = self.colors["name"] == "dark"
        self.theme_button.setText("Light mode" if is_dark else "Dark mode")
        self.theme_button.setIcon(icons.icon("sun" if is_dark else "moon", self.colors["muted"], 16))
        self.check_button.setIcon(icons.icon("refresh", "#FFFFFF", 16))
        for banner in (
            getattr(self.pages.get("overview"), "mode_banner", None),
            getattr(self.pages.get("overview"), "alert_banner", None),
        ):
            if banner is not None:
                banner.set_colors(self.colors)
        repolish(self.toast_frame)
        if refresh:
            self.refresh_all()

    def toggle_theme(self) -> None:
        new_theme = "light" if self.colors["name"] == "dark" else "dark"
        try:
            self.engine.update_settings({"theme": new_theme}, actor="user")
        except Exception as exc:  # override for this session only
            LOGGER.warning("Could not persist theme: %s", exc)
            self.theme_override = new_theme
        else:
            self.theme_override = None
        self.apply_theme()

    def on_settings_saved(self) -> None:
        self.theme_override = None
        self.apply_theme(refresh=False)
        self.refresh_all()

    # -- navigation ----------------------------------------------------------
    def _nav_changed(self, row: int) -> None:
        if row < 0 or row >= len(WORKSPACES):
            return
        key = WORKSPACES[row][0]
        self.stack.setCurrentWidget(self.pages[key])
        self._refresh_current_safe()
        try:
            self.engine.db.set_meta("last_workspace", key)
        except Exception:
            pass

    def open_workspace(self, key: str) -> None:
        for row, (item_key, _label, _icon_name) in enumerate(WORKSPACES):
            if item_key == key:
                if self.nav.currentRow() == row:
                    self.stack.setCurrentWidget(self.pages[key])
                    self._refresh_current_safe()
                else:
                    self.nav.setCurrentRow(row)
                return

    @property
    def current_page(self) -> BasePage:
        widget = self.stack.currentWidget()
        if isinstance(widget, BasePage):
            return widget
        return self.pages["overview"]

    def _refresh_current_safe(self) -> None:
        try:
            self.current_page.refresh()
        except Exception as exc:
            error_text = safe_error(exc)
            LOGGER.exception("Workspace refresh failed")
            self.toast(f"Could not refresh workspace: {error_text}", "bad")
            try:
                page_key = self.current_page.TITLE if hasattr(self.current_page, "TITLE") else self.stack.currentWidget().objectName() or "workspace"
            except Exception:
                page_key = "workspace"
            self.engine.db.add_event(
                "warning",
                "gui",
                "Workspace refresh failed",
                f"{page_key}: {error_text}",
                {"workspace": page_key, "error": error_text[:500]},
                actor="user",
            )

    def refresh_chrome(self) -> None:
        try:
            settings = self.engine.settings()
            mode = settings.mode
            svc = self.engine.db.get_meta("service_state") or {}
            last = self.engine.db.get_meta("last_check") or {}
        except Exception as exc:
            LOGGER.exception("Failed to read chrome state")
            self.toast(f"Could not read application state: {safe_error(exc)}", "bad")
            return
        label = MODE_LABELS.get(mode, mode).upper()
        tone = {"monitor_only": "info", "automatic_maintenance": "warn", "adaptive_optimization": "purple"}.get(mode, "neutral")
        self.top_mode.set_state(label, tone)
        self.footer_mode.set_state(label, tone)
        state = str(svc.get("state") or "unknown")
        if state == "running":
            hb = svc.get("last_heartbeat") or svc.get("started_at")
            self.top_service.setText(f"● Service running · heartbeat {format_age(hb)}")
            self.top_service.setStyleSheet(f"color: {self.colors['green']};")
            self.footer_service.setText(f"Background service running (pid {svc.get('pid', '—')}) · heartbeat {format_age(hb)}")
        else:
            self.top_service.setText("● Service not running")
            self.top_service.setStyleSheet(f"color: {self.colors['amber']};")
            self.footer_service.setText("Background service is not running. Enable the user service or use Check Now.")
        if last:
            status = str(last.get("status") or "unknown")
            self.top_last.setText(f"Last check {format_age(last.get('finished_at') or last.get('checked_at'))} · {status}")
        else:
            self.top_last.setText("No check recorded yet")

    def refresh_all(self) -> None:
        self.refresh_chrome()
        self._refresh_current_safe()

    def refresh_current(self) -> None:
        self._refresh_current_safe()

    # -- toast ---------------------------------------------------------------
    def toast(self, message: str, tone: str = "info") -> None:
        self.toast_label.setText(str(message))
        self.toast_frame.setProperty("tone", tone)
        repolish(self.toast_frame)
        self.toast_frame.adjustSize()
        self._position_toast()
        self.toast_frame.show()
        self.toast_frame.raise_()
        self._toast_timer.start(4500)

    def dismiss_toast(self) -> None:
        self._toast_timer.stop()
        self.toast_frame.hide()

    def _position_toast(self) -> None:
        if not hasattr(self, "toast_frame"):
            return
        root = self.centralWidget()
        if root is None:
            return
        width = min(self.toast_frame.sizeHint().width(), max(320, root.width() - 80))
        self.toast_frame.setFixedWidth(width)
        self.toast_frame.adjustSize()
        x = max(12, (root.width() - self.toast_frame.width()) // 2)
        y = max(12, root.height() - self.toast_frame.height() - 30)
        self.toast_frame.move(x, y)

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().resizeEvent(event)
        self._position_toast()

    # -- background tasks -----------------------------------------------------
    def is_busy(self) -> bool:
        return self._task is not None and self._task.isRunning()

    def run_task(
        self,
        fn: Callable[[], Any],
        on_success: Callable[[Any], None] | None = None,
        *,
        busy_text: str = "Working…",
    ) -> bool:
        if self._task is not None:
            self.toast("Another operation is still running. Please wait for it to finish.", "warn")
            return False
        task = TaskThread(fn, self)
        self._task = task
        self._task_callbacks = {"success": on_success}
        self.check_button.setEnabled(False)
        self.status_busy.setText(busy_text)
        task.succeeded.connect(self._task_succeeded)
        task.failed.connect(self._task_failed)
        task.finished.connect(self._task_finished)
        task.start()
        return True

    def _task_succeeded(self, result: Any) -> None:
        callback = self._task_callbacks.get("success")
        if callback is not None:
            try:
                callback(result)
            except Exception as exc:
                LOGGER.exception("Task completion handler failed")
                self.toast(f"Post-operation refresh failed: {safe_error(exc)}", "bad")

    def _task_failed(self, message: str) -> None:
        self.refresh_chrome()
        self._refresh_current_safe()
        self.toast(f"Operation failed: {message}", "bad")

    def _task_finished(self) -> None:
        self.check_button.setEnabled(True)
        self.status_busy.setText("Ready")
        task = self._task
        self._task = None
        self._task_callbacks = {}
        if task is not None:
            task.deleteLater()

    def check_now(self) -> bool:
        def done(summary: dict[str, Any]) -> None:
            self.refresh_all()
            status = str(summary.get("status") or "unknown")
            catalog = summary.get("catalog") or {}
            recs = summary.get("recommendations") or {}
            applied = len(recs.get("applied_transactions") or [])
            if status == "ok":
                self.toast(
                    f"Check complete · {catalog.get('count', 0)} models ({catalog.get('source', '—')}) · {recs.get('active', 0)} recommendations"
                    + (f" · {applied} auto-applied" if applied else ""),
                    "good",
                )
            else:
                errors = summary.get("errors") or []
                detail = f": {errors[0]}" if errors else ""
                self.toast(f"Check {status}{detail}", "warn" if status == "degraded" else "bad")

        return self.run_task(
            lambda: self.engine.check_now(trigger="manual", actor="user"),
            done,
            busy_text="Querying native Codex metadata (no inference)…",
        )

    def export_diagnostics(self) -> bool:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        default = str(Path.home() / f"codex-manager-diagnostics-{stamp}.json")
        path, _selected = QFileDialog.getSaveFileName(self, "Export redacted diagnostics", default, "JSON files (*.json)")
        if not path:
            return False
        target = Path(path)

        def done(saved: Any) -> None:
            self.toast(f"Redacted diagnostics exported to {saved}", "good")
            self.refresh_current()

        return self.run_task(lambda: self.engine.export_diagnostics(target), done, busy_text="Exporting redacted diagnostics…")

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self._task is not None and self._task.isRunning():
            self._task.wait(3000)
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        from PySide6.QtCore import Qt

        if event.key() in (Qt.Key.Key_F1,):
            page = self.current_page
            topic = getattr(page, "help_topic", None)
            if topic:
                help_page = self.pages.get("help")
                if help_page is not None:
                    help_page._open_help_topic(topic)
            event.accept()
            return
        super().keyPressEvent(event)


def capture_screenshots(window: MainWindow, app: QApplication, out_dir: Path, workspaces: list[str] | None = None) -> list[str]:
    """Render each workspace to a PNG (used for documentation/qualification)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    window.show()
    window.resize(1480, 960)
    for _ in range(15):
        app.processEvents()
        time.sleep(0.02)
    saved: list[str] = []
    keys = workspaces or [key for key, _label, _icon in WORKSPACES]
    for index, key in enumerate(keys, start=1):
        if key not in window.pages:
            continue
        window.open_workspace(key)
        for _ in range(10):
            app.processEvents()
            time.sleep(0.02)
        window.dismiss_toast()
        app.processEvents()
        target = out / f"{index:02d}-{key}.png"
        pixmap = window.grab()
        if not pixmap.save(str(target), "PNG"):
            raise RuntimeError(f"Could not save screenshot {target}")
        saved.append(str(target))
    window.close()
    app.processEvents()
    return saved


def run_gui(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="codex-manager-gui", description=f"{APP_NAME} desktop client")
    parser.add_argument("--theme", choices=["system", "light", "dark"], help="Override appearance for this session")
    parser.add_argument("--workspace", help="Open a specific workspace key")
    parser.add_argument("--screenshot-dir", help="Render every workspace to PNG files and exit (documentation/qualification)")
    parser.add_argument("--screenshot-workspace", action="append", default=None, help="Limit screenshot capture to given workspace key(s)")
    parser.add_argument("--screenshot-only", action="store_true", help=argparse.SUPPRESS)
    args, qt_args = parser.parse_known_args(argv if argv is not None else [])

    app = QApplication.instance() or QApplication([sys.argv[0], *qt_args])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(icons.app_icon())
    font = QFont("Noto Sans", 10)
    app.setFont(font)

    engine = CodexManagerEngine(AppPaths.from_env())
    # First run: capture a verified baseline backup without changing Codex.
    try:
        engine.ensure_reference_backup()
    except Exception as exc:  # pragma: no cover - best effort
        LOGGER.warning("Initial baseline backup failed: %s", exc)
    window = MainWindow(engine, workspace=args.workspace, theme_override=args.theme)
    if args.screenshot_dir:
        paths = capture_screenshots(window, app, Path(args.screenshot_dir), args.screenshot_workspace)
        for path in paths:
            print(path)
        return 0
    window.show()
    return int(app.exec())


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(run_gui())
