"""Offscreen GUI instantiation and workspace interactions (no real display)."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

# Force the offscreen platform before Qt is imported.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from helpers import Sandbox, TempCase  # noqa: E402
from codex_manager.engine import CodexManagerEngine  # noqa: E402
from codex_manager.gui.app import MainWindow  # noqa: E402

WORKSPACE_KEYS = [
    "overview", "catalog", "profiles", "subagents", "usage",
    "optimization", "updates", "recovery", "activity", "settings",
    "help",
]


class GUITests(TempCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_main_window_instantiates_all_workspaces(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        engine.update_settings({"mode": "monitor_only", "theme": "light"}, actor="test")
        window = MainWindow(engine, theme_override="light")
        self.assertIsNotNone(window)
        self.assertEqual(len(window.pages), len(WORKSPACE_KEYS))
        for key in WORKSPACE_KEYS:
            self.assertIn(key, window.pages)
        # Switch to every workspace; each must refresh without raising.
        for key in WORKSPACE_KEYS:
            window.open_workspace(key)
            self.assertIs(window.stack.currentWidget(), window.pages[key])
        window.close()

    def test_theme_toggle_persists_via_engine(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        self.assertEqual(engine.settings().theme, "system")
        window = MainWindow(engine, theme_override="dark")
        window.toggle_theme()
        self.assertEqual(engine.settings().theme, "light")
        window.close()

    def test_check_now_updates_chrome(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        window = MainWindow(engine)
        # A check-now against a temp home with no codex returns degraded but must not crash.
        summary = engine.check_now(trigger="manual", actor="user")
        self.assertIn("status", summary)
        window.refresh_chrome()
        window.close()

    def test_offscreen_capture_each_workspace(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        engine.update_settings({"theme": "light"}, actor="test")
        window = MainWindow(engine)
        window.show()
        window.resize(1480, 960)
        self._app.processEvents()
        import tempfile
        from pathlib import Path
        out = Path(tempfile.mkdtemp()) / "shots"
        out.mkdir(parents=True, exist_ok=True)
        saved = []
        for key in WORKSPACE_KEYS:
            window.open_workspace(key)
            self._app.processEvents()
            pixmap = window.grab()
            assert not pixmap.isNull(), f"null pixmap for {key}"
            path = out / f"{key}.png"
            assert pixmap.save(str(path), "PNG"), f"could not save {key}"
            saved.append(path)
        self.assertEqual(len(saved), len(WORKSPACE_KEYS))
        window.close()


if __name__ == "__main__":
    unittest.main()
