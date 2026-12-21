"""Help & Documentation workspace: searchable offline documentation.

All content is drawn from the shared, authoritative documentation source in
``codex_manager.help_content``. Nothing here invokes inference, reads
credentials, or contacts an external service.
"""

from __future__ import annotations

import webbrowser
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ... import __version__
from ...help_content import (
    ARTICLES,
    all_help_topics,
    article_by_id,
    articles_by_category,
)
from ..widgets import Banner, Card, clear_layout
from ..tooltips import apply_tooltips
from .base import BasePage

# Manual artifacts produced by docs/build_manuals.py.
PDF_MANUAL = "docs/manual/codex-manager-manual.pdf"
HTML_MANUAL = "docs/manual/index.html"


class HelpPage(BasePage):
    TITLE = "Help & Documentation"
    SUBTITLE = "Searchable offline documentation, settings reference and scenarios."
    help_topic = "getting-started"

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        self._articles_by_id: dict[str, dict[str, Any]] = {
            a["id"]: a for a in ARTICLES
        }
        self._current_id: str | None = None

        # Top bar: search + manual access.
        top = QHBoxLayout()
        top.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search help articles…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        top.addWidget(self.search, 1)

        self.pdf_button = QPushButton("Open PDF manual")
        self.pdf_button.setObjectName("primaryButton")
        self.pdf_button.clicked.connect(self._open_pdf)
        top.addWidget(self.pdf_button)

        self.html_button = QPushButton("Open HTML manual")
        self.html_button.clicked.connect(self._open_html)
        top.addWidget(self.html_button)
        self.layout_.addLayout(top)

        # Left: categories + article list.
        left = QVBoxLayout()
        left.setSpacing(10)

        cat_label = QLabel("TOPICS")
        cat_label.setObjectName("sectionLabel")
        left.addWidget(cat_label)
        self.category_list = QListWidget()
        self.category_list.setFixedWidth(170)
        self.category_list.currentRowChanged.connect(self._category_changed)
        left.addWidget(self.category_list)

        art_label = QLabel("ARTICLES")
        art_label.setObjectName("sectionLabel")
        left.addWidget(art_label)
        self.article_list = QListWidget()
        self.article_list.setFixedWidth(170)
        self.article_list.currentRowChanged.connect(self._article_changed)
        left.addWidget(self.article_list)

        left_widget = QWidget()
        left_widget.setLayout(left)
        self.layout_.addWidget(left_widget)

        # Right: article content.
        self.content = QVBoxLayout()
        self.content.setSpacing(12)
        self.content_widget = QWidget()
        self.content_widget.setLayout(self.content)
        self.layout_.addWidget(self.content_widget, 1)

        # Bottom: workspace-level help controls.
        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.f1_button = QPushButton("Context help (F1)")
        self.f1_button.clicked.connect(self._open_context_help)
        foot.addWidget(self.f1_button)
        self.refresh_button = QPushButton("Refresh content")
        self.refresh_button.clicked.connect(self.refresh)
        foot.addWidget(self.refresh_button)
        foot.addStretch(1)
        foot_widget = QWidget()
        foot_widget.setLayout(foot)
        self.layout_.addWidget(foot_widget)

        self._populate_categories()
        self._wire_tooltips()
        self._select_first()

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "help.search": self.search,
            "help.category_list": self.category_list,
            "help.article_view": self.content_widget,
            "help.pdf_button": self.pdf_button,
            "help.html_button": self.html_button,
            "help.f1_button": self.f1_button,
        }
        apply_tooltips(mapping)

    # ------------------------------------------------------------------ setup
    def _populate_categories(self) -> None:
        self.category_list.clear()
        self._category_index: list[str] = []
        for category in sorted(articles_by_category()):
            item = QListWidgetItem(category)
            item.setData(Qt.ItemDataRole.UserRole, category)
            self.category_list.addItem(item)
            self._category_index.append(category)
        if self._category_index:
            self.category_list.setCurrentRow(0)

    def _category_changed(self, row: int) -> None:
        if row < 0 or row >= len(self._category_index):
            return
        category = self._category_index[row]
        self.article_list.clear()
        self._article_ids: list[str] = sorted(
            a["id"] for a in ARTICLES if a["category"] == category
        )
        for aid in self._article_ids:
            article = self._articles_by_id[aid]
            item = QListWidgetItem(article["title"])
            item.setData(Qt.ItemDataRole.UserRole, aid)
            self.article_list.addItem(item)
        if self._article_ids:
            self.article_list.setCurrentRow(0)

    def _article_changed(self, row: int) -> None:
        if not hasattr(self, "_article_ids") or row < 0 or row >= len(self._article_ids):
            return
        aid = self._article_ids[row]
        self._show_article(aid)

    def _select_first(self) -> None:
        self._category_changed(0)
        if hasattr(self, "_article_ids") and self._article_ids:
            self.article_list.setCurrentRow(0)

    def _filter(self, text: str = "") -> None:
        text = text.strip().lower()
        if not hasattr(self, "_article_ids"):
            return
        for index in range(self.article_list.count()):
            item = self.article_list.item(index)
            aid = item.data(Qt.ItemDataRole.UserRole)
            article = self._articles_by_id.get(aid, {})
            hay = (
                f"{article.get('title','')} {article.get('lead','')}"
                f" {' '.join(p for _h, ps in article.get('sections', []) for p in ps)}"
            ).lower()
            item.setHidden(text not in hay)

    def _show_article(self, aid: str) -> None:
        self._current_id = aid
        article = self._articles_by_id.get(aid)
        clear_layout(self.content)
        if article is None:
            label = QLabel("Article not found.")
            label.setObjectName("muted")
            self.content.addWidget(label)
            return

        title = QLabel(article["title"])
        title.setObjectName("pageTitle")
        title.setWordWrap(True)
        self.content.addWidget(title)

        lead = QLabel(article["lead"])
        lead.setObjectName("pageSubtitle")
        lead.setWordWrap(True)
        self.content.addWidget(lead)

        for heading, paragraphs in article["sections"]:
            h = QLabel(heading)
            h.setObjectName("sectionLabel")
            h.setWordWrap(True)
            self.content.addWidget(h)
            for para in paragraphs:
                p = QLabel(para)
                p.setWordWrap(True)
                p.setTextInteractionFlags(
                    Qt.TextInteractionFlag.TextSelectableByMouse
                )
                self.content.addWidget(p)

        if article.get("see_also"):
            h = QLabel("RELATED")
            h.setObjectName("sectionLabel")
            self.content.addWidget(h)
            for related_id in article["see_also"]:
                related = self._articles_by_id.get(related_id)
                if related is None:
                    continue
                btn = QPushButton(f"→ {related['title']}")
                btn.setObjectName("ghostButton")
                btn.setToolTip(f"Open {related['title']}")
                btn.clicked.connect(
                    lambda checked=False, rid=related_id: self._open_article(rid)
                )
                self.content.addWidget(btn)

        self.content.addStretch(1)

    def _open_article(self, aid: str) -> None:
        # Find the category containing this article and select it, then the article.
        category = None
        for cat, arts in articles_by_category().items():
            if any(a["id"] == aid for a in arts):
                category = cat
                break
        if category is not None and category in self._category_index:
            self.category_list.setCurrentRow(self._category_index.index(category))
        if aid in self._article_ids:
            self.article_list.setCurrentRow(self._article_ids.index(aid))

    def _open_pdf(self) -> None:
        self._open_file(PDF_MANUAL)

    def _open_html(self) -> None:
        self._open_file(HTML_MANUAL)

    def _open_file(self, path: str) -> None:
        try:
            webbrowser.open(f"file://{path}")
        except Exception:  # pragma: no cover - best effort
            pass

    def _open_context_help(self) -> None:
        """Open context-sensitive help for the currently active workspace."""
        current = self.window.current_page
        topic = getattr(current, "help_topic", None)
        if topic is None:
            # Fall back to the page title mapped loosely to an article id.
            topic = getattr(current, "TITLE", "").lower().replace(" ", "-")
        self._open_help_topic(topic)

    def _open_help_topic(self, topic: str | None) -> None:
        if not topic:
            return
        # Direct id match first.
        article = article_by_id(topic)
        if article is not None:
            self._open_article(article["id"])
            return
        # Fuzzy: find an article whose id or title contains the topic.
        topic_l = topic.lower()
        for article in ARTICLES:
            if topic_l in article["id"] or topic_l in article["title"].lower():
                self._open_article(article["id"])
                return
        # Otherwise open the Getting Started guide.
        self._open_article("getting-started")

    # ------------------------------------------------------------------ base API
    def refresh(self) -> None:
        self.content.setEnabled(True)
        # Re-apply current selection so content is fresh after theme/language changes.
        if self._current_id is not None:
            self._show_article(self._current_id)
        else:
            self._select_first()

    def keyPressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        from PySide6.QtCore import Qt

        if event.key() in (Qt.Key.Key_F1,):
            self._open_context_help()
            event.accept()
            return
        super().keyPressEvent(event)


# Expose the help topic used for context help from the active workspace.
HELP_TOPICS = all_help_topics()
