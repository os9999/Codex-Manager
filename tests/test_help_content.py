"""Documentation completeness tests for the shared help content source.

Verifies that every article, setting, control and distinction in the shared
documentation source (``codex_manager.help_content``) is well-formed and that
the settings reference and coverage matrix stay in sync with the implemented
application behavior. Nothing here invokes inference or reads credentials.
"""

from __future__ import annotations

import unittest

from codex_manager import __version__
from codex_manager.help_content import (
    ARTICLES,
    COVERAGE_MATRIX,
    DISTINCTIONS,
    OPTIMIZATION_FORMULA,
    SETTINGS_REFERENCE,
    all_help_topics,
    article_by_id,
    articles_by_category,
)
from codex_manager.settings import AppSettings


class HelpContentTests(unittest.TestCase):
    def test_articles_have_required_fields(self) -> None:
        required = {"id", "category", "title", "lead", "sections", "see_also", "help_topic"}
        for article in ARTICLES:
            self.assertTrue(required.issubset(article), article.get("id"))
            self.assertIsInstance(article["sections"], list)
            self.assertTrue(article["sections"], article["id"])
            for heading, paragraphs in article["sections"]:
                self.assertIsInstance(heading, str)
                self.assertIsInstance(paragraphs, list)
                self.assertTrue(all(isinstance(p, str) for p in paragraphs))

    def test_article_ids_unique_and_lookup_works(self) -> None:
        ids = [a["id"] for a in ARTICLES]
        self.assertEqual(len(ids), len(set(ids)), "duplicate article ids")
        for article in ARTICLES:
            self.assertIs(article_by_id(article["id"]), article)

    def test_articles_cover_all_categories(self) -> None:
        categories = {a["category"] for a in ARTICLES}
        self.assertIn("Getting Started", categories)
        self.assertIn("Settings Reference", categories)
        self.assertIn("Troubleshooting & FAQs", categories)
        grouped = articles_by_category()
        for category in categories:
            self.assertIn(category, grouped)
            self.assertTrue(grouped[category])

    def test_all_help_topics_resolve(self) -> None:
        for topic in all_help_topics():
            self.assertIsNotNone(article_by_id(topic), topic)

    def test_settings_reference_covers_every_setting(self) -> None:
        fields = {f.name for f in AppSettings.__dataclass_fields__.values()}
        ref_ids = {ref["id"] for ref in SETTINGS_REFERENCE}
        self.assertEqual(ref_ids, fields, f"missing: {fields - ref_ids}, extra: {ref_ids - fields}")
        for ref in SETTINGS_REFERENCE:
            for key in ("title", "section", "purpose", "default", "recommended"):
                self.assertIn(key, ref, f"{ref.get('id')} missing {key}")

    def test_settings_defaults_match_dataclass(self) -> None:
        defaults = AppSettings()
        for ref in SETTINGS_REFERENCE:
            expected = getattr(defaults, ref["id"])
            self.assertEqual(ref["default"], expected, ref["id"])

    def test_coverage_matrix_controls_have_help_topic(self) -> None:
        seen_ids = set()
        for row in COVERAGE_MATRIX:
            self.assertIn("workspace", row)
            self.assertIn("control", row)
            self.assertIn("explanation", row)
            self.assertIn("help", row)
            self.assertIsNotNone(article_by_id(row["help"]), row["help"])
            seen_ids.add(row["help"])
        # Every control row maps to a valid help topic; reference/glossary topics
        # are reachable through the Help workspace search rather than a single
        # control, so they need not each have a dedicated control row.
        self.assertGreater(len(seen_ids), 0)

    def test_optimization_formula_documented(self) -> None:
        self.assertIn("title", OPTIMIZATION_FORMULA)
        self.assertIn("lead", OPTIMIZATION_FORMULA)
        self.assertTrue(OPTIMIZATION_FORMULA["steps"])
        self.assertTrue(OPTIMIZATION_FORMULA["gates"])
        self.assertIn("note", OPTIMIZATION_FORMULA)

    def test_distinctions_documented(self) -> None:
        self.assertTrue(DISTINCTIONS)
        for pair in DISTINCTIONS:
            self.assertIn("pair", pair)
            self.assertIn("explanation", pair)

    def test_version_matches_report(self) -> None:
        self.assertEqual(__version__, "1.1.0")


if __name__ == "__main__":
    unittest.main()
