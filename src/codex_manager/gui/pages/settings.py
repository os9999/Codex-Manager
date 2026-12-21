"""Settings workspace: maintenance mode, policy, safety limits and appearance."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...settings import AppSettings, MODE_LABELS, MODES, MODES_DESCRIPTION, ROLE_LABELS, THEMES
from ..widgets import Banner, Card
from ..tooltips import apply_tooltips
from .base import BasePage


def _spin(minimum: int, maximum: int, suffix: str = "", step: int = 1) -> QSpinBox:
    widget = QSpinBox()
    widget.setRange(minimum, maximum)
    widget.setSingleStep(step)
    widget.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
    if suffix:
        widget.setSuffix(suffix)
    widget.setMinimumWidth(150)
    return widget


def _check(text: str) -> QCheckBox:
    box = QCheckBox(text)
    box.setMinimumHeight(22)
    return box


class SettingsPage(BasePage):
    TITLE = "Settings"
    SUBTITLE = "Maintenance mode, policy thresholds, retention, optional benchmarking and appearance. All settings are stored locally."
    help_topic = "settings-reference"

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        self._loading = False

        self.banner = Banner("info", "", "")
        self.layout_.addWidget(self.banner)

        # --- Maintenance & schedule --------------------------------------
        self.schedule_card = Card("Maintenance mode & schedule", "Controls how much authority checks have and how often the background service runs.", icon_name="clock")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(9)
        self.mode_combo = QComboBox()
        for mode in MODES:
            self.mode_combo.addItem(MODE_LABELS[mode], mode)
        self.mode_combo.currentIndexChanged.connect(self._mode_hint)
        form.addRow("Maintenance mode", self.mode_combo)
        self.mode_hint = QLabel("")
        self.mode_hint.setObjectName("faint")
        self.mode_hint.setWordWrap(True)
        form.addRow("", self.mode_hint)
        self.interval_spin = _spin(5, 10080, " min")
        form.addRow("Monitoring interval", self.interval_spin)
        self.freshness_spin = _spin(5, 43200, " min")
        form.addRow("Catalog freshness limit", self.freshness_spin)
        self.schedule_card.body.addLayout(form)
        self.layout_.addWidget(self.schedule_card)

        # --- Automatic policy -------------------------------------------
        self.policy_card = Card("Automatic maintenance policy", "Compatibility repairs can be enabled independently. They only ever run against a complete, fresh, live, authoritative catalog.", icon_name="shield")
        pform = QFormLayout()
        pform.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        pform.setHorizontalSpacing(16)
        pform.setVerticalSpacing(9)
        self.auto_official = _check("Apply validated official upgrades and confirmed-removal replacements automatically")
        self.auto_reasoning = _check("Repair unsupported reasoning effort / verbosity automatically")
        self.adaptive_auto = _check("Auto-apply benchmark-backed role optimization in Adaptive Optimization mode")
        pform.addRow("Official upgrades", self.auto_official)
        pform.addRow("Reasoning repairs", self.auto_reasoning)
        pform.addRow("Role optimization", self.adaptive_auto)
        self.adaptive_algo = QLabel(
            f"Role optimization considers {len(ROLE_LABELS)} role categories. It requires at least the minimum sample count for both the current "
            "and candidate model, a quality/usage improvement in measured benchmarks, and a higher weighted objective than the current assignment."
        )
        self.adaptive_algo.setObjectName("faint")
        self.adaptive_algo.setWordWrap(True)
        pform.addRow("", self.adaptive_algo)
        self.min_samples_spin = _spin(1, 1000)
        pform.addRow("Minimum benchmark samples", self.min_samples_spin)
        self.min_gain_spin = QDoubleSpinBox()
        self.min_gain_spin.setRange(0.0, 1.0)
        self.min_gain_spin.setSingleStep(0.01)
        self.min_gain_spin.setDecimals(2)
        self.min_gain_spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.min_gain_spin.setMinimumWidth(150)
        pform.addRow("Minimum quality gain", self.min_gain_spin)
        self.quality_spin = _spin(0, 100)
        pform.addRow("Quality priority weight", self.quality_spin)
        self.usage_spin = _spin(0, 100)
        pform.addRow("Usage/efficiency priority weight", self.usage_spin)
        self.policy_card.body.addLayout(pform)
        self.layout_.addWidget(self.policy_card)

        # --- Notifications ------------------------------------------------
        self.notify_card = Card("Desktop notifications", "Best-effort Ubuntu notifications via notify-send. Summaries never contain secrets or personal data.")
        nform = QFormLayout()
        nform.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        nform.setHorizontalSpacing(16)
        nform.setVerticalSpacing(9)
        self.notify_enabled = _check("Enable desktop notifications")
        self.notify_changes = _check("Notify when new catalog changes or recommendations are detected")
        self.notify_errors = _check("Notify when a check is degraded or fails")
        self.notify_applied = _check("Notify when changes are applied automatically")
        nform.addRow("Notifications", self.notify_enabled)
        nform.addRow("Catalog & recommendations", self.notify_changes)
        nform.addRow("Errors", self.notify_errors)
        nform.addRow("Automatic changes", self.notify_applied)
        self.notify_card.body.addLayout(nform)
        self.layout_.addWidget(self.notify_card)

        # --- Active benchmarking (optional, disabled by default) ----------
        self.bench_card = Card(
            "Active benchmarking (optional · disabled by default)",
            "No benchmark has been run by this installation unless you explicitly enabled and authorized it below. "
            "Benchmarking uses the existing Codex login and consumes ChatGPT allowance through codex exec with read-only, ephemeral, ignore-user-config flags.",
            icon_name="bolt",
        )
        self.bench_card.set_header_badge("DISABLED", "neutral")
        bform = QFormLayout()
        bform.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bform.setHorizontalSpacing(16)
        bform.setVerticalSpacing(9)
        self.bench_enabled = _check("Enable active benchmark runner (still requires authorization)")
        self.bench_authorized = _check("I authorize bounded benchmark inference against my ChatGPT allowance")
        bform.addRow("Runner", self.bench_enabled)
        bform.addRow("Authorization", self.bench_authorized)
        self.bench_runs_spin = _spin(0, 100, " runs/day")
        bform.addRow("Daily run cap", self.bench_runs_spin)
        self.bench_tokens_spin = _spin(0, 10_000_000, " tokens/day", step=1000)
        bform.addRow("Daily token budget", self.bench_tokens_spin)
        self.bench_card.body.addLayout(bform)
        self.bench_note = QLabel(
            "Never triggered automatically by Check Now, the maintenance service, startup or tests. If the server reports that ordinary usage is not allowed "
            "(allowance exhausted), do not authorize or run benchmarks. Measured samples below the minimum are ignored, never estimated."
        )
        self.bench_note.setObjectName("faint")
        self.bench_note.setWordWrap(True)
        self.bench_card.body.addWidget(self.bench_note)
        self.bench_status = QLabel("")
        self.bench_status.setObjectName("muted")
        self.bench_status.setWordWrap(True)
        self.bench_card.body.addWidget(self.bench_status)
        self.layout_.addWidget(self.bench_card)

        # --- Retention ----------------------------------------------------
        self.retention_card = Card("Storage & retention", "Old backups, events and usage snapshots are pruned to keep local storage bounded. The newest backups and safety backups are protected.")
        rform = QFormLayout()
        rform.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        rform.setHorizontalSpacing(16)
        rform.setVerticalSpacing(9)
        self.auto_prune = _check("Automatically prune old backups and history during checks")
        rform.addRow("Pruning", self.auto_prune)
        self.keep_count_spin = _spin(1, 10000, " backups")
        rform.addRow("Keep at least", self.keep_count_spin)
        self.keep_days_spin = _spin(1, 36500, " days", step=5)
        rform.addRow("Backup max age", self.keep_days_spin)
        self.usage_days_spin = _spin(1, 36500, " days", step=5)
        rform.addRow("Keep usage snapshots", self.usage_days_spin)
        self.event_days_spin = _spin(1, 36500, " days", step=5)
        rform.addRow("Keep activity events", self.event_days_spin)
        self.retention_card.body.addLayout(rform)
        self.layout_.addWidget(self.retention_card)

        # --- Appearance & Codex executable ---------------------------------
        self.appearance_card = Card("Appearance & Codex executable", "Theme preference and an optional override for locating the installed Codex CLI.")
        aform = QFormLayout()
        aform.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        aform.setHorizontalSpacing(16)
        aform.setVerticalSpacing(9)
        self.theme_combo = QComboBox()
        for theme in THEMES:
            self.theme_combo.addItem(theme.capitalize(), theme)
        aform.addRow("Theme", self.theme_combo)
        self.bin_override = QLineEdit()
        self.bin_override.setPlaceholderText("Automatic discovery (recommended)")
        self.bin_override.setClearButtonEnabled(True)
        aform.addRow("Codex executable override", self.bin_override)
        self.detected_label = QLabel("")
        self.detected_label.setObjectName("faint")
        self.detected_label.setWordWrap(True)
        self.detected_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        aform.addRow("Detected", self.detected_label)
        self.appearance_card.body.addLayout(aform)
        self.layout_.addWidget(self.appearance_card)

        # --- Actions --------------------------------------------------------
        self.actions_card = Card("Apply & support", "Settings are validated before saving. The mode change confirmation mirrors the Optimization workspace.")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.save_button = QPushButton("Save settings")
        self.save_button.setObjectName("primaryButton")
        self.save_button.clicked.connect(self._save)
        self.revert_button = QPushButton("Revert changes")
        self.revert_button.clicked.connect(self.refresh)
        self.diag_button = QPushButton("Export redacted diagnostics…")
        self.diag_button.clicked.connect(lambda: self.window.export_diagnostics())
        self.save_note = QLabel("")
        self.save_note.setObjectName("faint")
        self.save_note.setWordWrap(True)
        row.addWidget(self.save_button)
        row.addWidget(self.revert_button)
        row.addWidget(self.diag_button)
        row.addWidget(self.save_note, 1)
        self.actions_card.body.addLayout(row)
        self.layout_.addWidget(self.actions_card)
        self._wire_tooltips()
        self.layout_.addStretch(1)

    # -- helpers -------------------------------------------------------------
    def _mode_hint(self) -> None:
        mode = str(self.mode_combo.currentData() or "")
        self.mode_hint.setText(MODES_DESCRIPTION.get(mode, ""))

    def _set_combo(self, combo: QComboBox, value: Any) -> None:
        idx = combo.findData(value)
        combo.setCurrentIndex(max(0, idx))

    def refresh(self) -> None:
        self._loading = True
        try:
            settings = self.engine.settings()
            colors = self.colors
            self.banner.set_colors(colors)
            self.banner.set_content(
                "info",
                "Local, user-owned settings",
                "Settings live in the application SQLite database, not in Codex's config. Configuration edits happen only in Profiles, Subagents or Optimization under the selected mode.",
            )
            self._set_combo(self.mode_combo, settings.mode)
            self._mode_hint()
            self.interval_spin.setValue(int(settings.monitor_interval_minutes))
            self.freshness_spin.setValue(int(settings.catalog_freshness_minutes))
            self.auto_official.setChecked(bool(settings.auto_apply_official_upgrades))
            self.auto_reasoning.setChecked(bool(settings.auto_apply_reasoning_repairs))
            self.adaptive_auto.setChecked(bool(settings.adaptive_auto_apply))
            self.min_samples_spin.setValue(int(settings.adaptive_min_samples))
            self.min_gain_spin.setValue(float(settings.adaptive_min_quality_gain))
            self.quality_spin.setValue(int(settings.quality_priority))
            self.usage_spin.setValue(int(settings.usage_priority))
            self.notify_enabled.setChecked(bool(settings.notifications_enabled))
            self.notify_changes.setChecked(bool(settings.notify_on_changes))
            self.notify_errors.setChecked(bool(settings.notify_on_errors))
            self.notify_applied.setChecked(bool(settings.notify_on_applied))
            self.bench_enabled.setChecked(bool(settings.benchmark_enabled))
            self.bench_authorized.setChecked(bool(settings.benchmark_authorized))
            self.bench_runs_spin.setValue(int(settings.benchmark_max_runs_per_day))
            self.bench_tokens_spin.setValue(int(settings.benchmark_budget_tokens))
            self.auto_prune.setChecked(bool(settings.auto_prune))
            self.keep_count_spin.setValue(int(settings.backup_retention_count))
            self.keep_days_spin.setValue(int(settings.backup_retention_days))
            self.usage_days_spin.setValue(int(settings.usage_retention_days))
            self.event_days_spin.setValue(int(settings.event_retention_days))
            self._set_combo(self.theme_combo, settings.theme)
            self.bin_override.setText(settings.codex_bin_override)
            installation = self.engine.installation(settings)
            self.detected_label.setText(
                f"v{installation.version} · {installation.source} · {installation.path}" if installation else "No working Codex executable discovered."
            )
            self._refresh_benchmark_status(settings)
            self.save_note.setText("")
        finally:
            self._loading = False

    def _refresh_benchmark_status(self, settings: AppSettings) -> None:
        totals = self.engine.db.query(
            "SELECT COUNT(*) AS runs, COALESCE(SUM(tokens), 0) AS tokens FROM benchmarks"
        )[0]
        runs = int(totals.get("runs") or 0)
        tokens = int(totals.get("tokens") or 0)
        if settings.benchmark_enabled and settings.benchmark_authorized:
            self.bench_card.set_header_badge("AUTHORIZED", "warn")
        elif settings.benchmark_enabled:
            self.bench_card.set_header_badge("NOT AUTHORIZED", "warn")
        else:
            self.bench_card.set_header_badge("DISABLED", "neutral")
        self.bench_status.setText(
            f"Recorded benchmark runs: {runs} · recorded tokens: {tokens:,}. "
            "Benchmark results are measured samples used by Adaptive Optimization role scoring; zero runs means role optimization has no measured evidence."
        )

    def _collect(self) -> dict[str, Any]:
        return {
            "mode": str(self.mode_combo.currentData() or "monitor_only"),
            "monitor_interval_minutes": int(self.interval_spin.value()),
            "catalog_freshness_minutes": int(self.freshness_spin.value()),
            "auto_apply_official_upgrades": self.auto_official.isChecked(),
            "auto_apply_reasoning_repairs": self.auto_reasoning.isChecked(),
            "adaptive_auto_apply": self.adaptive_auto.isChecked(),
            "adaptive_min_samples": int(self.min_samples_spin.value()),
            "adaptive_min_quality_gain": round(float(self.min_gain_spin.value()), 4),
            "quality_priority": int(self.quality_spin.value()),
            "usage_priority": int(self.usage_spin.value()),
            "notifications_enabled": self.notify_enabled.isChecked(),
            "notify_on_changes": self.notify_changes.isChecked(),
            "notify_on_errors": self.notify_errors.isChecked(),
            "notify_on_applied": self.notify_applied.isChecked(),
            "benchmark_enabled": self.bench_enabled.isChecked(),
            "benchmark_authorized": self.bench_authorized.isChecked(),
            "benchmark_max_runs_per_day": int(self.bench_runs_spin.value()),
            "benchmark_budget_tokens": int(self.bench_tokens_spin.value()),
            "auto_prune": self.auto_prune.isChecked(),
            "backup_retention_count": int(self.keep_count_spin.value()),
            "backup_retention_days": int(self.keep_days_spin.value()),
            "usage_retention_days": int(self.usage_days_spin.value()),
            "event_retention_days": int(self.event_days_spin.value()),
            "theme": str(self.theme_combo.currentData() or "system"),
            "codex_bin_override": self.bin_override.text().strip(),
        }

    def _save(self) -> None:
        if self._loading:
            return
        values = self._collect()
        before = self.engine.settings()
        changes = {key: value for key, value in values.items() if getattr(before, key) != value}
        if not changes:
            self.save_note.setText("No changes to save.")
            self.window.toast("Settings are already up to date.", "info")
            return
        if "mode" in changes:
            new_mode = changes["mode"]
            if new_mode == "monitor_only":
                text = "Switch to Monitor Only? Codex Manager will detect and recommend only; it never modifies Codex configuration."
            elif new_mode == "automatic_maintenance":
                text = (
                    "Switch to Automatic Maintenance? Checks may automatically apply validated official upgrades and unsupported reasoning-effort repairs, "
                    "each with a verified backup and transactional rollback. Role optimization and benchmarking remain off."
                )
            else:
                text = (
                    "Switch to Adaptive Optimization? Compatibility updates may apply automatically, and benchmark-backed role changes apply only when "
                    "adaptive auto-apply is enabled and measured samples meet the thresholds. Active benchmarking remains disabled unless separately authorized."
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
        if changes.get("benchmark_enabled") or changes.get("benchmark_authorized"):
            if values["benchmark_enabled"] and values["benchmark_authorized"]:
                reply = QMessageBox.warning(
                    self,
                    "Authorize active benchmarking",
                    "Enable active benchmarking and authorize inference against your existing ChatGPT allowance?\n\n"
                    "Benchmarks run only when you explicitly invoke the benchmark command, never automatically. They consume allowance; "
                    "if ordinary usage is currently not allowed, do not authorize benchmarking.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    self.refresh()
                    return
        try:
            self.engine.update_settings(changes, actor="user")
        except Exception as exc:  # validation or storage failure
            self.save_note.setText(f"Could not save settings: {exc}")
            self.window.toast(f"Settings not saved: {exc}", "bad")
            return
        self.window.on_settings_saved()
        self.window.toast(f"Saved {len(changes)} setting(s)", "good")

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "settings.mode_combo": self.mode_combo,
            "settings.interval_spin": self.interval_spin,
            "settings.freshness_spin": self.freshness_spin,
            "settings.auto_official": self.auto_official,
            "settings.auto_reasoning": self.auto_reasoning,
            "settings.adaptive_auto": self.adaptive_auto,
            "settings.min_samples_spin": self.min_samples_spin,
            "settings.min_gain_spin": self.min_gain_spin,
            "settings.quality_spin": self.quality_spin,
            "settings.usage_spin": self.usage_spin,
            "settings.notify_enabled": self.notify_enabled,
            "settings.notify_changes": self.notify_changes,
            "settings.notify_errors": self.notify_errors,
            "settings.notify_applied": self.notify_applied,
            "settings.bench_enabled": self.bench_enabled,
            "settings.bench_authorized": self.bench_authorized,
            "settings.bench_runs_spin": self.bench_runs_spin,
            "settings.bench_tokens_spin": self.bench_tokens_spin,
            "settings.auto_prune": self.auto_prune,
            "settings.keep_count_spin": self.keep_count_spin,
            "settings.keep_days_spin": self.keep_days_spin,
            "settings.usage_days_spin": self.usage_days_spin,
            "settings.event_days_spin": self.event_days_spin,
            "settings.theme_combo": self.theme_combo,
            "settings.bin_override": self.bin_override,
            "settings.save_button": self.save_button,
            "settings.revert_button": self.revert_button,
            "settings.diag_button": self.diag_button,
        }
        apply_tooltips(mapping)
