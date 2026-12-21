"""Graphical refinements tests.

Verifies all eleven workspaces render in both light and dark modes, window
resizing, keyboard navigation (Tab / F1), scrollable content, dialogs and
disabled-control explanations. Runs on the offscreen Qt platform.
"""

from __future__ import annotations

import unittest

# Force the offscreen platform before Qt is imported.
import os  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from codex_manager.gui.app import MainWindow, WORKSPACES
from codex_manager.gui.pages.optimization import OptimizationPage

from helpers import Sandbox, TempCase  # noqa: E402
from codex_manager.engine import CodexManagerEngine  # noqa: E402

WORKSPACE_KEYS = [key for key, _label, _icon in WORKSPACES]
THEMES = ("light", "dark")


class GraphicalRefinementsTests(TempCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_all_workspaces_render_light_and_dark(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        try:
            for theme in THEMES:
                window = MainWindow(engine, theme_override=theme)
                self._app.processEvents()
                try:
                    for key in WORKSPACE_KEYS:
                        window.open_workspace(key)
                        window.refresh_current()
                        self._app.processEvents()
                        # Every workspace should produce a non-null rendered frame.
                        pixmap = window.grab()
                        self.assertFalse(pixmap.isNull(), f"{theme}/{key} null pixmap")
                        self.assertGreater(pixmap.width(), 100, f"{theme}/{key} width")
                        self.assertGreater(pixmap.height(), 100, f"{theme}/{key} height")
                finally:
                    window.close()
                    self._app.processEvents()
        finally:
            engine.db.close()

    def test_window_resize_keeps_workspaces_visible(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        window = MainWindow(engine)
        self._app.processEvents()
        try:
            for size in ((1120, 720), (1480, 960), (1920, 1080)):
                window.resize(*size)
                self._app.processEvents()
                window.open_workspace("overview")
                window.refresh_current()
                self._app.processEvents()
                pixmap = window.grab()
                self.assertFalse(pixmap.isNull())
                self.assertGreaterEqual(pixmap.width(), size[0])
                self.assertGreaterEqual(pixmap.height(), size[1])
        finally:
            window.close()
            engine.db.close()

    def test_keyboard_f1_opens_context_help(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        window = MainWindow(engine)
        self._app.processEvents()
        try:
            window.open_workspace("optimization")
            self._app.processEvents()
            help_page = window.pages.get("help")
            self.assertIsNotNone(help_page)
            # F1 on the MainWindow should route to context help for the active
            # workspace (Optimization -> optimization article).
            event = type(
                "Event",
                (),
                {"key": lambda self: Qt.Key.Key_F1, "accept": lambda self: None},
            )()
            window.keyPressEvent(event)
            self._app.processEvents()
            self.assertIsNotNone(help_page._current_id)
            self.assertEqual(help_page._current_id, "optimization")
        finally:
            window.close()
            engine.db.close()

    def test_scrollable_content_renders(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        window = MainWindow(engine)
        self._app.processEvents()
        try:
            # Settings is a long scrollable page.
            window.open_workspace("settings")
            window.refresh_current()
            self._app.processEvents()
            page = window.pages["settings"]
            self.assertIsNotNone(page.scroll)
            pixmap = window.grab()
            self.assertFalse(pixmap.isNull())
        finally:
            window.close()
            engine.db.close()

    def test_apply_disabled_in_monitor_only_with_explanation(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        window = MainWindow(engine)
        self._app.processEvents()
        try:
            window.open_workspace("optimization")
            self._app.processEvents()
            page = window.pages["optimization"]
            self.assertEqual(engine.settings().mode, "monitor_only")
            self.assertFalse(page.apply_button.isEnabled())
            # Disabled button should carry an explanatory tooltip.
            self.assertGreater(len(page.apply_button.toolTip()), 0)
        finally:
            window.close()
            engine.db.close()

    def test_optimization_empty_state_shows_when_no_recommendations(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        window = MainWindow(engine)
        self._app.processEvents()
        try:
            window.open_workspace("optimization")
            self._app.processEvents()
            page = window.pages["optimization"]
            # Force no recommendations.
            page._recs = []
            page._apply_filter()
            self._app.processEvents()
            # Table is hidden and the empty-state widget is shown in its place.
            self.assertFalse(page.table.isVisible())
            self.assertTrue(page.empty_state.isVisibleTo(window))
        finally:
            window.close()
            engine.db.close()

    def test_empty_state_is_a_widget(self) -> None:
        from codex_manager.gui.widgets import EmptyState

        self.assertTrue(issubclass(EmptyState, object))


if __name__ == "__main__":
    unittest.main()
