"""Optimization workspace: maintenance mode, recommendations and apply controls."""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from ...policy import auto_eligible, manual_eligible
from ...settings import MODE_LABELS, MODES, MODES_DESCRIPTION
from ..formatting import effort_label, format_datetime, kind_label, risk_label, risk_tone, status_tone, tone_color
from ..widgets import Badge, Banner, Card, EmptyState, SearchField, StyledTable, clear_layout
from ..tooltips import apply_tooltips
from .base import BasePage


class OptimizationPage(BasePage):
    TITLE = "Optimization"
    SUBTITLE = "Evidence-backed recommendations. Monitor Only never edits configuration; automatic modes apply only validated policy."
    help_topic = "optimization"

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        self._recs: list[dict[str, Any]] = []

        self.banner = Banner("info", "", "")
        self.layout_.addWidget(self.banner)

        self.mode_card = Card("Maintenance mode", "Choose how much authority Codex Manager has during checks.")
        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        self.mode_combo = QComboBox()
        for mode in MODES:
            self.mode_combo.addItem(MODE_LABELS[mode], mode)
        self.mode_combo.currentIndexChanged.connect(self._mode_combo_changed)
        self.mode_button = QPushButton("Change mode…")
        self.mode_button.setObjectName("primaryButton")
        self.mode_button.clicked.connect(self._change_mode)
        self.mode_note = QLabel("")
        self.mode_note.setObjectName("muted")
        self.mode_note.setWordWrap(True)
        mode_row.addWidget(self.mode_combo, 0)
        mode_row.addWidget(self.mode_button, 0)
        mode_row.addWidget(self.mode_note, 1)
        self.mode_card.body.addLayout(mode_row)
        self.layout_.addWidget(self.mode_card)

        self.recs_card = Card("Recommendations", "Compatibility and evidence-based role changes. Stale items are rejected safely at apply time.")
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.status_filter = QComboBox()
        for label, value in (
            ("Pending", "pending"),
            ("Applied", "applied"),
            ("Rejected", "rejected"),
            ("Deferred", "deferred"),
            ("Superseded", "superseded"),
            ("All statuses", "all"),
        ):
            self.status_filter.addItem(label, value)
        self.status_filter.currentIndexChanged.connect(self.refresh)
        self.search = SearchField("Search target, type or reason…")
        self.search.textChanged.connect(self._apply_filter)
        self.count_label = QLabel("")
        self.count_label.setObjectName("faint")
        toolbar.addWidget(self.status_filter)
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.count_label)
        self.recs_card.body.addLayout(toolbar)

        self.table = StyledTable(["ID", "Priority", "Type", "Target", "Current → Proposed", "Risk", "Status", "Reason"], multi=True)
        self.table.setMinimumHeight(260)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.recs_card.body.addWidget(self.table)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.apply_button = QPushButton("Apply selected")
        self.apply_button.setObjectName("primaryButton")
        self.apply_button.clicked.connect(self._apply_selected)
        self.reject_button = QPushButton("Reject")
        self.reject_button.clicked.connect(lambda: self._set_status_selected("rejected", "Recommendation rejected"))
        self.defer_button = QPushButton("Defer")
        self.defer_button.clicked.connect(lambda: self._set_status_selected("deferred", "Recommendation deferred"))
        self.reopen_button = QPushButton("Reopen")
        self.reopen_button.clicked.connect(lambda: self._set_status_selected("pending", "Recommendation reopened", allowed_from=("rejected", "deferred")))
        self.action_note = QLabel("")
        self.action_note.setObjectName("faint")
        self.action_note.setWordWrap(True)
        actions.addWidget(self.apply_button)
        actions.addWidget(self.reject_button)
        actions.addWidget(self.defer_button)
        actions.addWidget(self.reopen_button)
        actions.addWidget(self.action_note, 1)
        self.recs_card.body.addLayout(actions)
        self.layout_.addWidget(self.recs_card)
        self.empty_state = EmptyState(
            "No recommendations",
            "Run Check Now to evaluate the current configuration against native catalog "
            "metadata. In Monitor Only, checks record recommendations but never modify "
            "configuration; switch mode to apply changes.",
            icon_name="info",
        )
        self.empty_state.hide()
        self.layout_.addWidget(self.empty_state)

        self.detail_card = Card("Selected recommendation", "Full rationale and evidence stored for the highlighted item.")
        self.detail_body = QVBoxLayout()
        self.detail_body.setSpacing(7)
        self.detail_card.body.addLayout(self.detail_body)
        self.layout_.addWidget(self.detail_card)
        self.layout_.addStretch(1)
        self._wire_tooltips()
        self._refresh_buttons()

    # -- mode --------------------------------------------------------------
    def _mode_combo_changed(self) -> None:
        selected = str(self.mode_combo.currentData() or "")
        settings = self.engine.settings()
        self.mode_button.setEnabled(selected != settings.mode)
        self.mode_note.setText(MODES_DESCRIPTION.get(selected, ""))
        self.mode_button.setText("Change mode…" if selected != settings.mode else "Current mode")

    def _change_mode(self) -> None:
        target_mode = str(self.mode_combo.currentData() or "")
        settings = self.engine.settings()
        if target_mode == settings.mode:
            return
        if target_mode == "monitor_only":
            text = "Switch to Monitor Only? Codex Manager will detect and recommend only; it will never modify configuration."
        elif target_mode == "automatic_maintenance":
            text = (
                "Switch to Automatic Maintenance? Checks may automatically apply validated official upstream upgrades and unsupported reasoning-effort repairs, "
                "each with a verified backup and transactional rollback. Role optimization and benchmarking remain off."
            )
        else:
            text = (
                "Switch to Adaptive Optimization? Compatibility updates may apply automatically, and benchmark-backed role changes may apply only when you have "
                "enabled adaptive auto-apply and sufficient measured samples. Active benchmarking remains disabled unless separately authorized."
            )
        reply = QMessageBox.question(
            self,
            "Change maintenance mode",
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Yes:
            self.refresh()
            return
        self.engine.update_settings({"mode": target_mode}, actor="user")
        self.window.on_settings_saved()
        self.window.toast(f"Maintenance mode set to {MODE_LABELS[target_mode]}", "good")

    # -- table -------------------------------------------------------------
    def refresh(self) -> None:
        settings = self.engine.settings()
        status = str(self.status_filter.currentData() or "pending") if self.status_filter.currentIndex() >= 0 else "pending"
        self._recs = self.engine.db.list_recommendations(status=None if status == "all" else status, limit=1000)
        if not self._recs and status == "pending":
            # Keep an empty list; the detail card explains there is nothing pending.
            pass
        colors = self.colors
        self.banner.set_colors(colors)
        if settings.mode == "monitor_only":
            self.banner.set_content(
                "info",
                "Monitor Only is active",
                "Checks collect metadata and record recommendations only. No configuration file is modified automatically, and Apply is disabled.",
            )
        elif settings.mode == "automatic_maintenance":
            self.banner.set_content(
                "warn",
                "Automatic Maintenance is active",
                "Validated official upgrades and reasoning repairs may be applied automatically when the live catalog is complete, fresh and authoritative. Role optimization is not applied.",
            )
        else:
            extra = "Adaptive auto-apply is enabled for benchmark-backed role changes." if settings.adaptive_auto_apply else "Adaptive auto-apply for role changes is off; benchmark-backed role items require explicit approval."
            self.banner.set_content(
                "warn",
                "Adaptive Optimization is active",
                "Compatibility repairs may apply automatically. " + extra + " Active benchmarking remains disabled unless separately enabled and authorized.",
            )
        self.mode_combo.blockSignals(True)
        idx = self.mode_combo.findData(settings.mode)
        self.mode_combo.setCurrentIndex(max(0, idx))
        self.mode_combo.blockSignals(False)
        self._mode_combo_changed()
        # Mode change button remains enabled only when user picks another mode.
        self.mode_button.setEnabled(str(self.mode_combo.currentData()) != settings.mode)
        self._apply_filter()

    def _filtered(self) -> list[dict[str, Any]]:
        query = self.search.text().strip().lower()
        if not query:
            return self._recs
        result = []
        for rec in self._recs:
            hay = " ".join(str(rec.get(k, "")) for k in ("target_name", "kind", "reason", "target_file", "role_category")).lower()
            if query in hay:
                result.append(rec)
        return result

    def _apply_filter(self) -> None:
        if self.search is None:
            return
        recs = self._filtered()
        rows: list[list[Any]] = []
        for rec in recs:
            cur = rec.get("current") or {}
            prop = rec.get("proposed") or {}
            cur_text = f"{cur.get('model', '—')} @ {effort_label(cur.get('reasoning_effort', ''))}" if cur.get("model") else "—"
            if prop:
                new_model = prop.get("model", cur.get("model", "—"))
                new_effort = prop.get("reasoning_effort", cur.get("reasoning_effort", ""))
                extra = [f"{k}={v}" for k, v in prop.items() if k not in ("model", "reasoning_effort")]
                prop_text = f"{new_model} @ {effort_label(new_effort)}" + (" · " + ", ".join(extra) if extra else "")
            else:
                prop_text = "Manual review"
            change = f"{cur_text}  →  {prop_text}"
            reason = str(rec.get("reason") or "")
            if len(reason) > 110:
                reason = reason[:107] + "…"
            rows.append([rec["id"], rec.get("priority", 100), kind_label(rec.get("kind", "")), rec.get("target_name", ""), change, (risk_label(rec.get("risk_level", "")), tone_color(risk_tone(rec.get("risk_level", "")), self.colors)), (rec.get("status", "pending").capitalize(), tone_color(status_tone(rec.get("status", "pending")), self.colors)), reason])
        self.table.set_rows(rows, stretch_col=7, widths={0: 46, 1: 62, 2: 155, 3: 190, 4: 245, 5: 95, 6: 85})
        self.count_label.setText(f"{len(recs)} item(s)")
        if recs:
            self.table.setVisible(True)
            self.empty_state.hide()
            self.table.selectRow(0)
        else:
            self.table.setVisible(False)
            self.empty_state.show()
            self._show_detail(None)
        self._refresh_buttons()

    def _selected_recs(self) -> list[dict[str, Any]]:
        rows = self.table.selected_rows()
        recs = self._filtered()
        return [recs[r] for r in rows if r < len(recs)]

    def _selection_changed(self) -> None:
        selected = self._selected_recs()
        self._show_detail(selected[0] if selected else None)
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        settings = self.engine.settings()
        selected = self._selected_recs()
        pending = [r for r in selected if r.get("status") == "pending"]
        if not selected:
            self.apply_button.setEnabled(False)
            self.reject_button.setEnabled(False)
            self.defer_button.setEnabled(False)
            self.reopen_button.setEnabled(False)
            self.action_note.setText("Select pending recommendations to review actions.")
            return
        if pending and len(pending) == len(selected):
            reasons = [manual_eligible(rec, settings) for rec in pending]
            allowed = all(ok for ok, _ in reasons)
            self.apply_button.setEnabled(allowed)
            self.apply_button.setToolTip("" if allowed else next((why for ok, why in reasons if not ok), ""))
            self.reject_button.setEnabled(True)
            self.defer_button.setEnabled(True)
            self.reopen_button.setEnabled(False)
            if allowed:
                auto_count = sum(1 for r in pending if auto_eligible(r, settings))
                self.action_note.setText(
                    f"{len(pending)} selected · {auto_count} eligible for automatic application in the next pass" if auto_count else f"{len(pending)} selected · explicit transactional apply available"
                )
            else:
                self.action_note.setText(next((why for ok, why in reasons if not ok), ""))
        elif all(r.get("status") in ("rejected", "deferred") for r in selected):
            self.apply_button.setEnabled(False)
            self.reject_button.setEnabled(False)
            self.defer_button.setEnabled(False)
            self.reopen_button.setEnabled(True)
            self.action_note.setText("Reopen moves the selection back to Pending for future evaluation.")
        else:
            self.apply_button.setEnabled(False)
            self.reject_button.setEnabled(False)
            self.defer_button.setEnabled(False)
            self.reopen_button.setEnabled(False)
            self.action_note.setText("No actions available for the selected status.")

    def _show_detail(self, rec: dict[str, Any] | None) -> None:
        clear_layout(self.detail_body)
        if rec is None:
            text = QLabel("No recommendation selected. Run Check Now to evaluate the current configuration against native metadata.")
            text.setObjectName("muted")
            text.setWordWrap(True)
            self.detail_body.addWidget(text)
            return
        colors = self.colors
        header = QHBoxLayout()
        title = QLabel(f"#{rec['id']} · {kind_label(rec.get('kind', ''))} · {rec.get('target_name', '')}")
        title.setStyleSheet("font-weight: 700; font-size: 14px;")
        title.setWordWrap(True)
        header.addWidget(title, 1)
        header.addWidget(Badge(rec.get("status", "pending").capitalize(), status_tone(rec.get("status", "pending"))))
        header.addWidget(Badge(risk_label(rec.get("risk_level", "")), risk_tone(rec.get("risk_level", ""))))
        self.detail_body.addLayout(header)
        reason = QLabel(rec.get("reason", ""))
        reason.setWordWrap(True)
        self.detail_body.addWidget(reason)
        cur = rec.get("current") or {}
        prop = rec.get("proposed") or {}
        if prop:
            cur_text = f"{cur.get('model', '—')} @ {effort_label(cur.get('reasoning_effort', ''))}"
            prop_parts = []
            for key, value in prop.items():
                if key == "reasoning_effort":
                    prop_parts.append(f"reasoning={effort_label(str(value))}")
                else:
                    prop_parts.append(f"{key}={value}")
            row = QLabel(f"<b>Current:</b> {cur_text} &nbsp;&nbsp;→&nbsp;&nbsp; <b>Proposed:</b> {', '.join(prop_parts)}")
            row.setTextFormat(Qt.TextFormat.RichText)
            row.setWordWrap(True)
            self.detail_body.addWidget(row)
        else:
            manual = QLabel("No validated replacement is proposed. Review this target manually; no automatic change will be made.")
            manual.setWordWrap(True)
            manual.setObjectName("muted")
            self.detail_body.addWidget(manual)
        evidence = rec.get("evidence") or {}
        if evidence:
            ev_title = QLabel("EVIDENCE")
            ev_title.setObjectName("sectionLabel")
            self.detail_body.addWidget(ev_title)
            lines: list[str] = []
            basis = evidence.get("basis")
            if basis:
                lines.append(f"Basis: {basis} · measured, not estimated")
            for key in ("role_category", "min_samples", "min_quality_gain", "model", "catalog_source", "catalog_checked_at", "catalog_authoritative", "upgrade_target", "retirement_at", "unsupported_effort", "supported_efforts", "effort_note"):
                if key in evidence and evidence[key] not in (None, "", [], {}):
                    value = evidence[key]
                    if isinstance(value, list):
                        value = ", ".join(str(v) for v in value)
                    elif isinstance(value, bool):
                        value = "yes" if value else "no"
                    lines.append(f"{key.replace('_', ' ')}: {value}")
            if isinstance(evidence.get("current"), dict) and isinstance(evidence.get("candidate"), dict):
                c, n = evidence["current"], evidence["candidate"]
                lines.append(
                    f"measured current: {c.get('samples')} samples, quality {c.get('avg_quality')}, avg tokens {c.get('avg_tokens')}, efficiency {c.get('efficiency')}, score {c.get('score')}"
                )
                lines.append(
                    f"measured candidate: {n.get('samples')} samples, quality {n.get('avg_quality')}, avg tokens {n.get('avg_tokens')}, efficiency {n.get('efficiency')}, score {n.get('score')}"
                )
            if "upgrade_info" in evidence and isinstance(evidence["upgrade_info"], dict):
                info = evidence["upgrade_info"]
                for key in ("migration_markdown", "upgrade_copy"):
                    if info.get(key):
                        lines.append(f"{key.replace('_', ' ')}: {info[key]}")
            for line in lines:
                lbl = QLabel(line)
                lbl.setObjectName("mono")
                lbl.setWordWrap(True)
                self.detail_body.addWidget(lbl)
        foot = QLabel(
            f"File: {rec.get('target_file', '—')} · fingerprint {rec.get('fingerprint', '—')} · created {format_datetime(rec.get('created_at'))}"
            + (f" · transaction {rec.get('transaction_id')}" if rec.get("transaction_id") else "")
        )
        foot.setObjectName("faint")
        foot.setWordWrap(True)
        foot.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail_body.addWidget(foot)

    # -- actions -----------------------------------------------------------
    def _apply_selected(self) -> None:
        settings = self.engine.settings()
        selected = self._selected_recs()
        if not selected or any(not manual_eligible(r, settings)[0] for r in selected):
            self.window.toast("The selected recommendations cannot be applied in the current mode.", "warn")
            return
        ids = [int(r["id"]) for r in selected]
        reply = QMessageBox.question(
            self,
            "Apply recommendations",
            f"Apply {len(ids)} selected recommendation(s)?\n\nA verified backup is created first. Files are validated and atomically replaced; failure triggers automatic rollback.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        def done(tx: dict[str, Any]) -> None:
            self.window.refresh_all()
            self.window.toast(f"Applied transactionally · backup {tx.get('backup_id', 'verified')}", "good")

        self.window.run_task(lambda: self.engine.apply_recommendations(ids, actor="user"), done, busy_text="Applying recommendations transactionally…")

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "optimization.mode_card": self.mode_combo,
            "optimization.recs_table": self.table,
            "optimization.status_filter": self.status_filter,
            "optimization.search": self.search,
            "optimization.apply_button": self.apply_button,
            "optimization.reject_button": self.reject_button,
            "optimization.defer_button": self.defer_button,
            "optimization.reopen_button": self.reopen_button,
            "optimization.detail_card": self.detail_card,
        }
        apply_tooltips(mapping)

    def _set_status_selected(self, status: str, label: str, *, allowed_from: tuple[str, ...] = ("pending",)) -> None:
        selected = [r for r in self._selected_recs() if r.get("status") in allowed_from]
        if not selected:
            self.window.toast("No eligible recommendations selected.", "warn")
            return
        for rec in selected:
            self.engine.db.update_recommendation_status(int(rec["id"]), status)
        self.engine.db.add_event(
            "info",
            "recommendation",
            label + ("s" if len(selected) > 1 else ""),
            f"{len(selected)} recommendation(s) #{', #'.join(str(r['id']) for r in selected)} → {status}",
            {"ids": [int(r["id"]) for r in selected], "status": status},
            actor="user",
        )
        self.window.refresh_all()
        self.window.toast(f"{label}: {len(selected)} item(s)", "good")
