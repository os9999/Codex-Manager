"""Updates & Migration workspace: Codex version, compatibility and official upgrade paths."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ...catalog import availability_for_model
from ...policy import auto_eligible
from ...settings import MODE_LABELS
from ..formatting import effort_label, format_age, format_datetime, kind_label, status_tone, tone_color
from ..widgets import Badge, Banner, Card, MetricCard, StyledTable
from ..tooltips import apply_tooltips
from .base import BasePage


def availability_tone(status: str) -> str:
    return {
        "available": "good",
        "deprecated": "warn",
        "hidden": "neutral",
        "unavailable": "bad",
        "removed": "bad",
        "unknown": "warn",
    }.get(status, "neutral")


class UpdatesPage(BasePage):
    TITLE = "Updates & Migration"
    SUBTITLE = "Compatibility of every managed target with live catalog metadata and official migration paths."
    help_topic = "updates-migration"

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        metrics = QHBoxLayout()
        metrics.setSpacing(14)
        self.codex_metric = MetricCard("Installed Codex")
        self.catalog_metric = MetricCard("Catalog authority")
        self.issues_metric = MetricCard("Compatibility flags")
        self.actions_metric = MetricCard("Upgrade actions pending")
        for card in (self.codex_metric, self.catalog_metric, self.issues_metric, self.actions_metric):
            metrics.addWidget(card, 1)
        self.layout_.addLayout(metrics)

        self.banner = Banner("info", "", "")
        self.layout_.addWidget(self.banner)

        self.compat_card = Card("Configuration compatibility", "Every profile, base config and subagent overlay checked against the catalog model list and reasoning levels.")
        self.compat_table = StyledTable(["Target", "Type", "File", "Model", "Reasoning", "Availability", "Catalog note"])
        self.compat_table.setMinimumHeight(360)
        self.compat_card.body.addWidget(self.compat_table)
        self.layout_.addWidget(self.compat_card)

        self.upgrade_card = Card("Official upgrade paths", "Only metadata explicitly supplied by Codex is shown; migration notes are never generated or embellished.")
        self.upgrade_table = StyledTable(["Model", "Catalog status", "Official upgrade", "Retirement", "Note"])
        self.upgrade_table.setMinimumHeight(160)
        self.upgrade_card.body.addWidget(self.upgrade_table)
        self.layout_.addWidget(self.upgrade_card)

        self.tx_card = Card("Recent transactions", "Applied configuration changes relevant to migrations. Roll back from Backups & Recovery.")
        self.tx_table = StyledTable(["Time", "Status", "Mode", "Files", "Reason", "Backup"])
        self.tx_table.setMinimumHeight(140)
        self.tx_card.body.addWidget(self.tx_table)
        footer = QHBoxLayout()
        self.tx_note = QLabel("")
        self.tx_note.setObjectName("faint")
        self.tx_note.setWordWrap(True)
        footer.addWidget(self.tx_note, 1)
        open_recovery = QPushButton("Open Backups & Recovery")
        open_recovery.clicked.connect(lambda: self.window.open_workspace("recovery"))
        footer.addWidget(open_recovery)
        self.tx_card.body.addLayout(footer)
        self.layout_.addWidget(self.tx_card)

        self.rules_card = Card("How updates are qualified", "Safety rules applied by the policy engine.", icon_name="shield")
        self.rules_body = QVBoxLayout()
        self.rules_body.setSpacing(6)
        self.rules_card.body.addLayout(self.rules_body)
        self.layout_.addWidget(self.rules_card)
        self.layout_.addStretch(1)
        self._wire_tooltips()

    def _rule(self, text: str, tone: str = "info") -> None:
        row = QHBoxLayout()
        badge = Badge({"info": "RULE", "good": "Verified", "warn": "Guard"}.get(tone, "Rule"), tone)
        badge.setFixedWidth(74)
        label = QLabel(text)
        label.setWordWrap(True)
        label.setObjectName("muted")
        row.addWidget(badge, 0)
        row.addWidget(label, 1)
        self.rules_body.addLayout(row)

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "updates.codex_metric": self.codex_metric,
            "updates.catalog_metric": self.catalog_metric,
            "updates.issues_metric": self.issues_metric,
            "updates.actions_metric": self.actions_metric,
            "updates.compat_table": self.compat_table,
            "updates.upgrade_table": self.upgrade_table,
            "updates.tx_table": self.tx_table,
        }
        apply_tooltips(mapping)

    def refresh(self) -> None:
        engine = self.engine
        settings = engine.settings()
        state = engine.load_state()
        catalog = engine.latest_catalog()
        installation = engine.installation(settings)
        confirmed_removed = set((catalog.changes or {}).get("removed_confirmed", []) or []) if catalog else set()
        authoritative = bool(catalog and catalog.authoritative_now)

        if installation:
            self.codex_metric.set(
                f"v{installation.version}",
                f"{installation.source} · {installation.path}",
                badge_text="DETECTED",
                badge_tone="good",
            )
        else:
            self.codex_metric.set("Not found", "Set the Codex executable override in Settings.", badge_text="MISSING", badge_tone="bad")
        if catalog and catalog.models:
            if authoritative:
                self.catalog_metric.set("Live & authoritative", f"{catalog.count} models · checked {format_age(catalog.checked_at)}", badge_text="LIVE", badge_tone="good")
            elif catalog.source == "app-server" and catalog.complete:
                self.catalog_metric.set("Live", f"{catalog.count} models · checked {format_age(catalog.checked_at)}", badge_text="COMPLETE", badge_tone="info")
            else:
                self.catalog_metric.set("Cached / advisory", f"{catalog.count} models · cannot confirm removals", badge_text="CACHED", badge_tone="warn")
        else:
            self.catalog_metric.set("Unavailable", "Run Check Now to query model/list.", badge_text="NONE", badge_tone="neutral")

        # Compatibility table.
        compat_rows: list[list[Any]] = []
        flags = 0
        by_id = catalog.by_id if catalog and catalog.complete else {}
        for target in state.targets.values():
            if not target.model:
                status, note = "unknown", "No explicit model; inherits a base/default model."
                tone = "neutral"
            else:
                meta = by_id.get(target.model) if by_id else None
                status, note = availability_for_model(meta, model_id=target.model, catalog=catalog, confirmed_removed=confirmed_removed)
                tone = availability_tone(status)
                if meta is not None and target.reasoning_effort:
                    levels = meta.get("reasoning_levels") or []
                    if levels and target.reasoning_effort not in levels:
                        status, tone = "effort_unsupported", "bad"
                        note = f"Reasoning effort '{target.reasoning_effort}' is not in supported levels: {', '.join(levels)}."
                if status in ("deprecated", "unavailable", "removed", "effort_unsupported", "unknown"):
                    flags += 1
            type_label = {"base": "Base config", "profile": "Profile", "agent": "Subagent", "subagent_default": "Subagent default"}.get(target.target_type, target.target_type)
            compat_rows.append(
                [
                    target.display_name if target.target_type != "base" else "Base configuration",
                    type_label,
                    target.relative_path,
                    target.model or "Inherited",
                    effort_label(target.reasoning_effort),
                    (status.replace("_", " ").capitalize(), tone_color(tone, self.colors)),
                    note,
                ]
            )
        self.compat_table.set_rows(compat_rows, stretch_col=6, widths={0: 150, 1: 120, 2: 150, 3: 150, 4: 105, 5: 140})
        self.issues_metric.set(
            flags,
            "All explicit assignments are available and reasoning levels are valid." if flags == 0 else "Needs review in the compatibility table above.",
            badge_text="CLEAR" if flags == 0 else "REVIEW",
            badge_tone="good" if flags == 0 else "warn",
        )

        # Upgrade paths.
        upgrade_rows: list[list[Any]] = []
        upgrades = []
        if catalog and catalog.models:
            upgrades = [m for m in catalog.models if m.get("upgrade") or m.get("hidden")]
            for model in upgrades:
                if model.get("hidden") and model.get("upgrade"):
                    status_label = "Deprecated"
                elif model.get("hidden"):
                    status_label = "Hidden"
                else:
                    status_label = "Available"
                note = model.get("upgrade_copy") or (model.get("migration_markdown") or "").split("\n")[0][:110] or "—"
                upgrade_rows.append(
                    [
                        model["id"],
                        status_label,
                        model.get("upgrade") or "—",
                        format_datetime(model.get("retirement_at")) if model.get("retirement_at") else "—",
                        note,
                    ]
                )
        if not upgrade_rows:
            upgrade_rows = [["—", "No upgrade metadata", "—", "—", "No hidden or deprecated models with upgrade metadata are present in the latest catalog."]]
        self.upgrade_table.set_rows(upgrade_rows, stretch_col=4, widths={0: 165, 1: 120, 2: 150, 3: 130})
        if catalog and catalog.models:
            for i, model in enumerate(upgrades):
                status_label = "Deprecated" if model.get("hidden") and model.get("upgrade") else "Hidden" if model.get("hidden") else "Available"
                upgrade_rows[i][1] = (status_label, tone_color("warn" if status_label == "Deprecated" else "neutral", self.colors))

        # Pending action count.
        pending = engine.db.list_recommendations(status="pending", limit=1000)
        upgrade_recs = [r for r in pending if r.get("kind") in ("official_upgrade", "removed_model_upgrade", "manual_model_review")]
        auto_count = sum(1 for r in upgrade_recs if auto_eligible(r, settings))
        if upgrade_recs:
            self.actions_metric.set(
                len(upgrade_recs),
                f"{auto_count} eligible for automatic application in {MODE_LABELS[settings.mode]}." if auto_count else f"Review in Optimization — current policy does not auto-apply these in {MODE_LABELS[settings.mode]}.",
                badge_text="PENDING",
                badge_tone="warn" if upgrade_recs else "good",
            )
        else:
            self.actions_metric.set(0, "No model migration recommendations are pending.", badge_text="NONE", badge_tone="good")

        self.banner.set_colors(self.colors)
        if not catalog or not catalog.models:
            self.banner.set_content("warn", "No catalog available for migration analysis", "Run Check Now. Without a complete catalog, Codex Manager does not infer removals, replacements or upgrade paths.")
        elif authoritative:
            self.banner.set_content(
                "good",
                "Migration decisions are backed by live, complete, authoritative metadata",
                f"Checked {format_datetime(catalog.checked_at)} · {catalog.count} models. Official upgrades can be recommended for hidden/deprecated assignments only when the target exists.",
            )
        else:
            self.banner.set_content(
                "warn",
                "Cached or non-authoritative catalog — no automatic replacement",
                catalog.note or "Only a complete live model/list snapshot can confirm removals or drive automatic upgrades. Advisory data is for review only.",
            )

        # Recent transactions.
        txs = engine.db.list_transactions(limit=12)
        tx_rows: list[list[Any]] = []
        for tx in txs:
            files = tx.get("plan", {}).get("files", [])
            reason = str(tx.get("reason") or "")
            if len(reason) > 80:
                reason = reason[:77] + "…"
            tx_rows.append([format_datetime(tx.get("created_at")), (str(tx.get("status", "")).replace("_", " ").capitalize(), tone_color(status_tone(str(tx.get("status", ""))), self.colors)), tx.get("mode", "").replace("_", " ").capitalize(), str(len(files)), reason, tx.get("backup_id") or "—"])
        self.tx_table.set_rows(tx_rows, stretch_col=4, widths={0: 130, 1: 115, 2: 170, 3: 52, 5: 250})
        self.tx_note.setText(
            "No configuration transactions have been recorded yet." if not txs else f"{len(txs)} most recent transaction(s). Every applied change has a verified backup and redacted diff."
        )

        # Rules.
        from ..widgets import clear_layout

        clear_layout(self.rules_body)
        self._rule("Codex Manager does not download or install Codex binaries. It monitors catalog metadata and the user's installed Codex version.")
        self._rule("A model is confirmed removed only when a complete live model/list catalog omits it after it appeared in the previous authoritative catalog.", "warn")
        self._rule("Official upgrades apply automatically only in Automatic Maintenance or Adaptive Optimization, and only when the hidden/deprecated model and its official target are both present in the live authoritative catalog.", "warn")
        self._rule("Cached, stale, empty, duplicate, failed or paginated-incompletely catalogs never trigger automatic replacement.", "warn")
        self._rule("Every applied update is validated before and after atomic writes; any failure restores the pre-transaction backup.", "good")
        self._rule("The user can roll back any applied transaction from Backups & Recovery as long as files have not been changed again.", "good")
