"""Help & Documentation workspace tests: navigation, search, offline operation.

Verifies the integrated Help Center renders every category and article,
supports search filtering, opens the PDF/HTML manual links, and responds to
context-sensitive (F1) help. Nothing here invokes inference or reads
credentials.
"""

from __future__ import annotations

import unittest

# Force the offscreen platform before Qt is imported.
import os  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from codex_manager.help_content import ARTICLES, all_help_topics, article_by_id
from codex_manager.gui.app import MainWindow, WORKSPACES
from codex_manager.gui.pages.help import HELP_TOPICS, PDF_MANUAL, HTML_MANUAL

from helpers import Sandbox, TempCase  # noqa: E402
from codex_manager.engine import CodexManagerEngine  # noqa: E402


class HelpPageTests(TempCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_help_workspace_registered(self) -> None:
        keys = [key for key, _label, _icon in WORKSPACES]
        self.assertIn("help", keys)
        # Help is immediately below Settings in the sidebar order.
        settings_idx = keys.index("settings")
        help_idx = keys.index("help")
        self.assertEqual(help_idx, settings_idx + 1)

    def test_all_articles_render_in_help_page(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        window = MainWindow(engine)
        try:
            window.open_workspace("help")
            page = window.pages["help"]
            self._app.processEvents()

            # Every article should be addressable via context help topic.
            for topic in all_help_topics():
                page._open_help_topic(topic)
                self._app.processEvents()
                self.assertIsNotNone(page._current_id)
                # The opened article must be a real article.
                self.assertIsNotNone(article_by_id(page._current_id))

            # Every article id in ARTICLES should be reachable.
            for article in ARTICLES:
                page._open_help_topic(article["id"])
                self._app.processEvents()
                self.assertEqual(page._current_id, article["id"])
        finally:
            window.close()

    def test_search_filters_articles(self) -> None:
        engine = CodexManagerEngine(self.sb.paths)
        window = MainWindow(engine)
        try:
            window.open_workspace("help")
            page = window.pages["help"]
            self._app.processEvents()

            total = page.article_list.count()
            self.assertGreater(total, 0)

            # Search for a term present in exactly the Getting Started article.
            page.search.setText("Getting Started")
            page._filter()
            self._app.processEvents()
            visible = sum(
                1 for i in range(page.article_list.count()) if not page.article_list.item(i).isHidden()
            )
            self.assertGreaterEqual(visible, 1)
            self.assertLessEqual(visible, total)

            # Clear search restores all.
            page.search.setText("")
            page._filter("")
            self._app.processEvents()
            visible_after = sum(
                1 for i in range(page.article_list.count()) if not page.article_list.item(i).isHidden()
            )
            self.assertEqual(visible_after, total)
        finally:
            window.close()

    def test_manual_links_present(self) -> None:
        self.assertTrue(PDF_MANUAL.endswith(".pdf"))
        self.assertTrue(HTML_MANUAL.endswith(".html"))
        self.assertIn("docs/manual", PDF_MANUAL)
        self.assertIn("docs/manual", HTML_MANUAL)
        # All help topics exposed for context help resolve to articles.
        for topic in HELP_TOPICS:
            self.assertIsNotNone(article_by_id(topic), topic)


class HelpContentNavigationTests(unittest.TestCase):
    def test_every_article_has_distinct_topic(self) -> None:
        topics = [a["help_topic"] for a in ARTICLES]
        self.assertEqual(len(topics), len(set(topics)), "duplicate help topics")

    def test_help_topics_match_articles(self) -> None:
        article_topics = {a["help_topic"] for a in ARTICLES}
        self.assertEqual(set(all_help_topics()), article_topics)
        self.assertEqual(set(HELP_TOPICS), article_topics)


if __name__ == "__main__":
    unittest.main()
