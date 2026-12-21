"""Tooltip coverage tests.

Verifies that every control in the shared tooltip registry has non-empty text
and an associated help topic, and that the widgets wired on each page actually
display their registered tooltip. Nothing here invokes inference or reads
credentials.
"""

from __future__ import annotations

import unittest

# Force the offscreen platform before Qt is imported.
import os  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from codex_manager.gui.tooltips import REGISTRY, all_control_ids, tooltip_for
from codex_manager.help_content import article_by_id

from helpers import Sandbox, TempCase  # noqa: E402
from codex_manager.engine import CodexManagerEngine  # noqa: E402
from codex_manager.gui.app import MainWindow  # noqa: E402


class TooltipRegistryTests(unittest.TestCase):
    def test_every_registry_entry_has_text_and_topic(self) -> None:
        for control_id, tip in REGISTRY.items():
            self.assertIsInstance(tip.text, str)
            self.assertGreater(len(tip.text.strip()), 0, control_id)
            self.assertIsNotNone(tip.help_topic, control_id)
            self.assertIsNotNone(article_by_id(tip.help_topic), f"{control_id} -> {tip.help_topic}")

    def test_all_control_ids_unique(self) -> None:
        ids = all_control_ids()
        self.assertEqual(len(ids), len(set(ids)), "duplicate control ids")


class TooltipWiringTests(TempCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_wired_widgets_display_registered_tooltips(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        window = MainWindow(engine)
        try:
            # Visit each page so its _wire_tooltips() runs and tooltips are set.
            for key in window.pages:
                window.open_workspace(key)
            self._app.processEvents()

            # Spot-check important controls across pages carry their registered
            # tooltip text exactly.
            spot_checks = {
                ("settings", "mode_combo"): "settings.mode_combo",
                ("settings", "interval_spin"): "settings.interval_spin",
                ("catalog", "table"): "catalog.model_table",
                ("optimization", "apply_button"): "optimization.apply_button",
                ("activity", "search"): "activity.search",
                ("help", "search"): "help.search",
                ("help", "f1_button"): "help.f1_button",
            }
            found: dict[str, str] = {}
            for (page_key, widget_attr), control_id in spot_checks.items():
                tip = REGISTRY[control_id]
                page = window.pages.get(page_key)
                self.assertIsNotNone(page, f"page {page_key} not found")
                widget = getattr(page, widget_attr, None)
                self.assertIsNotNone(widget, f"widget {page_key}.{widget_attr} not found")
                self.assertEqual(widget.toolTip(), tip.text, control_id)
                found[control_id] = f"{page_key}.{widget_attr}"

            self.assertEqual(len(found), len(spot_checks), f"missing: {set(spot_checks) - set(found)}")
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
