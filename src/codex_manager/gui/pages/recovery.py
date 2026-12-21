"""Backups & Recovery workspace: verified backups, manifests, diffs and rollback."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from ..formatting import format_age, format_bytes, format_datetime, status_tone, tone_color
from ..widgets import Badge, Banner, Card, MetricCard, StyledTable, clear_layout
from ..tooltips import apply_tooltips
from .base import BasePage


class RecoveryPage(BasePage):
    TITLE = "Backups & Recovery"
    SUBTITLE = "Verified pre-change backups, redacted diffs and one-click rollback for managed Codex files only."
    help_topic = "backups-recovery"

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        self._backups: list[dict[str, Any]] = []
        self._txs: list[dict[str, Any]] = []

        metrics = QHBoxLayout()
        metrics.setSpacing(14)
        self.count_metric = MetricCard("Verified backups")
        self.size_metric = MetricCard("Backup storage")
        self.latest_metric = MetricCard("Latest backup")
        self.db_metric = MetricCard("State database")
        for card in (self.count_metric, self.size_metric, self.latest_metric, self.db_metric):
            metrics.addWidget(card, 1)
        self.layout_.addLayout(metrics)

        self.banner = Banner("info", "", "Only managed Codex configuration, profile layers, custom agents and AGENTS.md are copied. Credentials, auth.json, the SQLite history and unrelated files are never included.")
        self.layout_.addWidget(self.banner)

        self.backup_card = Card("Verified backups", "Each backup stores a SHA-256 manifest and private copies of managed files. Verify on demand or restore with an automatic safety backup.")
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.create_button = QPushButton("Create Backup Now")
        self.create_button.setObjectName("primaryButton")
        self.create_button.clicked.connect(self._create_backup)
        self.verify_button = QPushButton("Verify selected")
        self.verify_button.clicked.connect(self._verify_backup)
        self.restore_button = QPushButton("Restore selected…")
        self.restore_button.clicked.connect(self._restore_backup)
        self.backup_note = QLabel("")
        self.backup_note.setObjectName("faint")
        self.backup_note.setWordWrap(True)
        actions.addWidget(self.create_button)
        actions.addWidget(self.verify_button)
        actions.addWidget(self.restore_button)
        actions.addWidget(self.backup_note, 1)
        self.backup_card.body.addLayout(actions)
        self.backup_table = StyledTable(["Backup ID", "Created", "Files", "Size", "Status", "Reason"])
        self.backup_table.setMinimumHeight(180)
        self.backup_table.itemSelectionChanged.connect(self._backup_selected)
        self.backup_card.body.addWidget(self.backup_table)
        self.backup_detail = QLabel("Select a backup to inspect its verified manifest.")
        self.backup_detail.setObjectName("mono")
        self.backup_detail.setWordWrap(True)
        self.backup_detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.backup_card.body.addWidget(self.backup_detail)
        self.layout_.addWidget(self.backup_card)

        self.tx_card = Card("Configuration transactions", "Every applied change has a verified backup and a redacted unified diff. Rollback is refused if files changed after the transaction.")
        tx_actions = QHBoxLayout()
        tx_actions.setSpacing(8)
        self.tx_verify_button = QPushButton("Verify selected")
        self.tx_verify_button.clicked.connect(self._verify_tx)
        self.rollback_button = QPushButton("Rollback selected…")
        self.rollback_button.setObjectName("dangerButton")
        self.rollback_button.clicked.connect(self._rollback_tx)
        self.tx_note = QLabel("")
        self.tx_note.setObjectName("faint")
        self.tx_note.setWordWrap(True)
        tx_actions.addWidget(self.tx_verify_button)
        tx_actions.addWidget(self.rollback_button)
        tx_actions.addWidget(self.tx_note, 1)
        self.tx_card.body.addLayout(tx_actions)
        self.tx_table = StyledTable(["Transaction ID", "Created", "Status", "Mode", "Files", "Backup", "Reason"])
        self.tx_table.setMinimumHeight(180)
        self.tx_table.itemSelectionChanged.connect(self._tx_selected)
        self.tx_card.body.addWidget(self.tx_table)
        diff_label = QLabel("REDACTED DIFF (stored before apply)")
        diff_label.setObjectName("sectionLabel")
        self.tx_card.body.addWidget(diff_label)
        self.tx_diff = QPlainTextEdit()
        self.tx_diff.setObjectName("codeView")
        self.tx_diff.setReadOnly(True)
        self.tx_diff.setMinimumHeight(180)
        self.tx_diff.setMaximumHeight(230)
        self.tx_diff.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.tx_diff.setPlaceholderText("Select a transaction to view its redacted diff.")
        self.tx_card.body.addWidget(self.tx_diff)
        self.layout_.addWidget(self.tx_card)
        self.layout_.addStretch(1)
        self._wire_tooltips()
        self._update_buttons()

    def refresh(self) -> None:
        from PySide6.QtCore import Qt

        self.banner.set_colors(self.colors)
        self.banner.set_content(
            "info",
            "Credential-excluding, integrity-verified backups",
            "Only managed Codex configuration, profile layers, custom agents and AGENTS.md are copied. Credentials, auth.json, the SQLite history and unrelated files are never included.",
        )
        db = self.engine.db
        self._backups = db.list_backups(limit=500)
        integrity_ok, integrity_detail = db.integrity_check()
        verified = sum(1 for b in self._backups if b.get("status") == "verified")
        total_bytes = sum(int(b.get("total_bytes") or 0) for b in self._backups)
        self.count_metric.set(
            len(self._backups),
            f"{verified} verified · {len(self._backups) - verified} need attention",
            badge_text="SHA-256" if verified == len(self._backups) else "CHECK",
            badge_tone="good" if verified == len(self._backups) else "warn",
        )
        self.size_metric.set(format_bytes(total_bytes), "Managed text files only · no credentials or media.", badge_text="PRIVATE", badge_tone="good")
        if self._backups:
            latest = self._backups[0]
            self.latest_metric.set(format_age(latest.get("created_at")), f"{format_datetime(latest.get('created_at'))} · {latest.get('file_count', 0)} files", badge_text=str(latest.get("status", "")).upper(), badge_tone=status_tone(str(latest.get("status", ""))))
        else:
            self.latest_metric.set("None", "Create a backup before making any change.", badge_text="EMPTY", badge_tone="neutral")
        self.db_metric.set("OK" if integrity_ok else "FAILED", f"SQLite integrity_check: {integrity_detail}", badge_text="INTEGRITY", badge_tone="good" if integrity_ok else "bad")

        b_rows: list[list[Any]] = []
        for backup in self._backups:
            b_status = str(backup.get("status", "")).replace("_", " ").capitalize()
            b_rows.append(
                [
                    backup["id"],
                    format_datetime(backup.get("created_at")),
                    backup.get("file_count", len(backup.get("files", []))),
                    format_bytes(backup.get("total_bytes", 0)),
                    (b_status, tone_color(status_tone(b_status), self.colors)),
                    backup.get("reason", ""),
                ]
            )
        self.backup_table.set_rows(b_rows, stretch_col=5, widths={0: 285, 1: 135, 2: 56, 3: 80, 4: 92})
        if self._backups:
            self.backup_table.selectRow(0)
        else:
            self.backup_detail.setText("No backups yet. Create one now or apply a change — every transaction creates a verified backup first.")

        self._txs = db.list_transactions(limit=500)
        tx_rows: list[list[Any]] = []
        for tx in self._txs:
            reason = str(tx.get("reason") or "")
            tx_status = str(tx.get("status", "")).replace("_", " ").capitalize()
            tx_rows.append(
                [
                    tx["id"],
                    format_datetime(tx.get("created_at")),
                    (tx_status, tone_color(status_tone(tx_status), self.colors)),
                    str(tx.get("mode", "")).replace("_", " ").title(),
                    len(tx.get("plan", {}).get("files", [])),
                    tx.get("backup_id") or "—",
                    reason,
                ]
            )
        self.tx_table.set_rows(tx_rows, stretch_col=6, widths={0: 285, 1: 130, 2: 105, 3: 155, 4: 50, 5: 270})
        if self._txs:
            self.tx_table.selectRow(0)
            self.tx_note.setText(f"{len(self._txs)} transaction(s). Diffs are redacted before storage.")
        else:
            self.tx_diff.setPlainText("")
            self.tx_note.setText("No configuration transactions yet. Only transactional edits create entries here.")
        self._update_buttons()

    def _selected_backup(self) -> dict[str, Any] | None:
        row = self.backup_table.selected_row()
        if row is None or row >= len(self._backups):
            return None
        return self._backups[row]

    def _selected_tx(self) -> dict[str, Any] | None:
        from PySide6.QtCore import Qt

        row = self.tx_table.selected_row()
        if row is None or row >= len(self._txs):
            return None
        return self._txs[row]

    def _backup_selected(self) -> None:
        backup = self._selected_backup()
        if backup is None:
            self.backup_detail.setText("Select a backup to inspect its verified manifest.")
        else:
            files = backup.get("files") or []
            lines = [f"Manifest: {backup.get('manifest_path', '—')}"]
            shown = []
            for entry in files:
                if entry.get("existed"):
                    digest = str(entry.get("sha256") or "")
                    shown.append(f"  {entry.get('path')} · {entry.get('bytes', 0)} B · sha256 {digest[:16]}…")
            lines.append("Files (" + str(len(shown)) + "):\n" + ("\n".join(shown) if shown else "  (no files existed at backup time)"))
            self.backup_detail.setText("\n".join(lines))
        self._update_buttons()

    def _tx_selected(self) -> None:
        tx = self._selected_tx()
        if tx is None:
            self.tx_diff.setPlainText("")
            self.tx_note.setText("Select a transaction to inspect its redacted diff.")
        else:
            self.tx_diff.setPlainText(tx.get("diff_text") or "(no diff stored)")
            extra = f" · error: {tx['error']}" if tx.get("error") else ""
            if tx.get("rolled_back_at"):
                extra += f" · rolled back {format_datetime(tx['rolled_back_at'])}"
            self.tx_note.setText(f"Backup {tx.get('backup_id') or '—'} · validation {(tx.get('validation') or {}).get('post_write', '—')}{extra}")
        self._update_buttons()

    def _update_buttons(self) -> None:
        backup = self._selected_backup()
        tx = self._selected_tx()
        self.verify_button.setEnabled(backup is not None)
        self.restore_button.setEnabled(backup is not None)
        self.tx_verify_button.setEnabled(tx is not None)
        self.rollback_button.setEnabled(tx is not None and tx.get("status") == "applied")
        if tx is not None and tx.get("status") != "applied":
            self.rollback_button.setToolTip("Only applied transactions can be rolled back.")
        else:
            self.rollback_button.setToolTip("")

    def _create_backup(self) -> None:
        def done(manifest: dict[str, Any]) -> None:
            self.window.refresh_all()
            self.window.toast(f"Verified backup created · {manifest.get('file_count', 0)} files", "good")

        self.window.run_task(lambda: self.engine.backups.create("Manual backup from desktop app"), done, busy_text="Creating verified backup…")

    def _verify_backup(self) -> None:
        backup = self._selected_backup()
        if backup is None:
            return
        ok, detail = self.engine.backups.verify(backup["id"])
        self.window.refresh_all()
        self.window.toast(("Backup verified · manifest and every SHA-256 match" if ok else f"Backup verification failed: {detail}"), "good" if ok else "bad")

    def _restore_backup(self) -> None:
        backup = self._selected_backup()
        if backup is None:
            return
        reply = QMessageBox.warning(
            self,
            "Restore verified backup",
            "Restore this backup into the Codex configuration?\n\n"
            f"Backup: {backup['id']}\nCreated: {format_datetime(backup.get('created_at'))}\n\n"
            "A new safety backup of the current managed files is created first. Only files recorded in this backup are restored; "
            "files created after it are left in place. Review the result afterwards.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        def done(info: dict[str, Any]) -> None:
            self.window.refresh_all()
            self.window.toast(f"Restored {len(info.get('restored_files', []))} file(s) · safety backup {info.get('safety_backup_id', 'created')}", "good")

        self.window.run_task(lambda: self.engine.restore_backup(backup["id"], actor="user"), done, busy_text="Restoring backup safely…")

    def _verify_tx(self) -> None:
        tx = self._selected_tx()
        if tx is None:
            return
        ok, detail = self.engine.transactions.verify_transaction(tx["id"])
        self.window.toast("Applied files match the transaction checksums." if ok else f"Transaction verification: {detail}", "good" if ok else "warn")

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "recovery.metrics": self.count_metric,
            "recovery.create_button": self.create_button,
            "recovery.verify_button": self.verify_button,
            "recovery.restore_button": self.restore_button,
            "recovery.backup_table": self.backup_table,
            "recovery.tx_table": self.tx_table,
            "recovery.tx_verify_button": self.tx_verify_button,
            "recovery.rollback_button": self.rollback_button,
        }
        apply_tooltips(mapping)

    def _rollback_tx(self) -> None:
        tx = self._selected_tx()
        if tx is None:
            return
        reply = QMessageBox.warning(
            self,
            "Roll back transaction",
            "Roll back this applied transaction?\n\n"
            f"Transaction: {tx['id']}\nReason: {tx.get('reason', '—')}\n\n"
            "Each touched file is restored from the verified pre-transaction backup (or removed if the transaction created it). "
            "Rollback is refused if any file changed after the transaction.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        def done(result: dict[str, Any]) -> None:
            self.window.refresh_all()
            self.window.toast("Transaction rolled back from its verified backup.", "good")

        self.window.run_task(lambda: self.engine.rollback_transaction(tx["id"], actor="user"), done, busy_text="Rolling back transaction from verified backup…")
