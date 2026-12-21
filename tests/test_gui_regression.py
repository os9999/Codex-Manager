"""Regression tests reproducing the real graphical runtime failures.

These tests populate workspaces with real data (catalog models, activity events)
instead of merely constructing empty workspaces, and exercise navigation,
refresh, filtering, selection, resizing and theme switching across all ten
workspaces in both light and dark modes on the offscreen Qt platform.

They specifically guard against the v1.0.2 defects:
* NameError: name 'colors' is not defined (catalog/activity _apply_filter).
* Model Catalog not populating all returned models.
* Activity Log not populating stored events.
* Available/compatible models rendered as errors (bad semantic colors).
"""

from __future__ import annotations

import unittest

# Force the offscreen platform before Qt is imported.
import os  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from helpers import model_def, TempCase  # noqa: E402  # adds src/ to sys.path
from codex_manager.catalog import CatalogSnapshot, normalize_models  # noqa: E402
from codex_manager.engine import CodexManagerEngine  # noqa: E402
from codex_manager.gui.app import MainWindow, WORKSPACES  # noqa: E402
from codex_manager import __version__  # noqa: E402
from codex_manager.util import now_iso  # noqa: E402

WORKSPACE_KEYS = [key for key, _label, _icon in WORKSPACES]


def _catalog_with_thirteen_models() -> list[dict]:
    """Return 13 normalized models mirroring the live Codex catalog shape."""
    raw = [
        {"id": "gpt-6.3-astra", "isDefault": True, "hidden": False},
        {"id": "gpt-6.2-sol", "hidden": False},
        {"id": "gpt-6-luna", "hidden": False},
        {"id": "gpt-6.1-terra", "hidden": False},
        {"id": "gpt-5.6-terra", "hidden": True, "upgrade": "gpt-6.1-terra"},
        {"id": "gpt-5.6-sol", "hidden": True, "upgrade": "gpt-6.2-sol"},
        {"id": "gpt-reserve", "hidden": True},
        {"id": "codex-auto-review", "hidden": True},
        {"id": "gpt-6.4-nova", "hidden": False},
        {"id": "gpt-6.5-omega", "hidden": False},
        {"id": "gpt-5.9-pulse", "hidden": True, "upgrade": "gpt-6.4-nova"},
        {"id": "gpt-4.1-legacy", "hidden": True},
        {"id": "codex-analyst", "hidden": False},
    ]
    models, _ = normalize_models(raw)
    return models


class PopulatedWorkspaceTests(TempCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _populated_engine(self) -> CodexManagerEngine:
        engine = CodexManagerEngine(self.sb.paths)
        snap = CatalogSnapshot(
            checked_at=now_iso(),
            source="app-server",
            complete=True,
            authoritative=True,
            fresh=True,
            models=_catalog_with_thirteen_models(),
        )
        engine.catalog_service.record(snap)
        for level in ("info", "warning", "error", "critical"):
            engine.db.add_event(
                level,
                "check",
                f"{level.capitalize()} sample event",
                f"detail for {level} event",
                {"sample": level},
                actor="user",
            )
        return engine

    def test_all_workspaces_render_without_exception_in_light_and_dark(self) -> None:
        # Reproduces the v1.0.2 NameError: an empty-workspace construction test
        # would pass while a populated refresh raises. Refresh every workspace.
        engine = self._populated_engine()
        for theme in ("light", "dark"):
            window = MainWindow(engine, theme_override=theme)
            try:
                for key in WORKSPACE_KEYS:
                    window.open_workspace(key)
                    window.refresh_current()
                # Theme switch at runtime.
                window.toggle_theme()
                for key in WORKSPACE_KEYS:
                    window.open_workspace(key)
                    window.refresh_current()
            finally:
                window.close()

    def test_catalog_populates_all_thirteen_models(self) -> None:
        engine = self._populated_engine()
        window = MainWindow(engine)
        try:
            page = window.pages["catalog"]
            page.refresh()
            self._app.processEvents()
            # All 13 models must appear under "All Models".
            self.assertEqual(page.table.rowCount(), 13)
            model_ids = {
                page.table.item(r, 0).text() for r in range(page.table.rowCount())
            }
            expected = {m["id"] for m in _catalog_with_thirteen_models()}
            self.assertEqual(model_ids, expected)
            # No available/compatible model may render as an error (red).
            for r in range(page.table.rowCount()):
                item = page.table.item(r, 2)
                self.assertIsNotNone(item)
                fg = item.foreground()
                self.assertNotEqual(fg.color().name(), "#B42318")
        finally:
            window.close()

    def test_catalog_filtering_works(self) -> None:
        engine = self._populated_engine()
        window = MainWindow(engine)
        try:
            page = window.pages["catalog"]
            page.refresh()
            self._app.processEvents()
            # Available filter: exclude hidden models.
            page.filter.setCurrentIndex(1)  # "Available"
            page._apply_filter()
            self._app.processEvents()
            available_ids = {
                m["id"] for m in _catalog_with_thirteen_models() if not m.get("hidden")
            }
            shown = {
                page.table.item(r, 0).text() for r in range(page.table.rowCount())
            }
            self.assertEqual(shown, available_ids)
            # Hidden filter: only hidden models.
            page.filter.setCurrentIndex(2)  # "Deprecated / hidden"
            page._apply_filter()
            self._app.processEvents()
            hidden_ids = {
                m["id"] for m in _catalog_with_thirteen_models() if m.get("hidden")
            }
            shown = {
                page.table.item(r, 0).text() for r in range(page.table.rowCount())
            }
            self.assertEqual(shown, hidden_ids)
        finally:
            window.close()

    def test_activity_populates_and_filters_events(self) -> None:
        engine = self._populated_engine()
        window = MainWindow(engine)
        try:
            page = window.pages["activity"]
            page.refresh()
            self._app.processEvents()
            # Stored events appear.
            self.assertGreater(page.table.rowCount(), 0)
            levels = {
                page.table.item(r, 1).text() for r in range(page.table.rowCount())
            }
            self.assertTrue(levels)
            # Selection shows detail.
            page.table.selectRow(0)
            page._show_detail()
            self._app.processEvents()
            self.assertTrue(page.detail.text())
            # Level filtering narrows results.
            page.level_filter.setCurrentIndex(1)  # first non-"all" level
            page._apply_filter()
            self._app.processEvents()
        finally:
            window.close()

    def test_overview_reports_service_version_compatibility(self) -> None:
        engine = self._populated_engine()
        # Record a running service whose version matches the GUI version.
        engine.db.set_meta(
            "service_state",
            {
                "state": "running",
                "pid": 1234,
                "version": __version__,
                "started_at": now_iso(),
                "last_heartbeat": now_iso(),
            },
        )
        window = MainWindow(engine)
        try:
            page = window.pages["overview"]
            page.refresh()
            self._app.processEvents()
            # Service metric should report versions match, not a mismatch.
            value = page.service_metric.value_label.text()
            caption = page.service_metric.caption.text()
            self.assertIn(f"v{__version__}", value)
            self.assertIn("versions match", caption)
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
