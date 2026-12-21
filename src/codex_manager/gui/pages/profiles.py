"""Profiles workspace: base configuration and reusable profile layers."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ...config_state import TargetState
from ...settings import MODE_LABELS, ROLE_LABELS
from ..dialogs import EditTargetDialog
from ..formatting import effort_label, format_datetime, tone_color
from ..tooltips import apply_tooltips
from ..widgets import Banner, Card, StyledTable
from .base import BasePage


class ProfilesPage(BasePage):
    TITLE = "Profiles"
    SUBTITLE = "Base configuration and reusable profile layers. Edits are validated, backed up and transactional."
    help_topic = "profiles"

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        self.banner = Banner("info", "", "")
        self.layout_.addWidget(self.banner)

        self.base_card = Card("Base configuration", "Applied when no profile flag is passed — config.toml top-level model settings.", icon_name="file")
        base_row = QHBoxLayout()
        base_row.setSpacing(18)
        self.base_model, model_block = self._value_block("Model")
        self.base_effort, effort_block = self._value_block("Reasoning effort")
        self.base_verbosity, verbosity_block = self._value_block("Verbosity")
        self.base_tier, tier_block = self._value_block("Service tier")
        for block in (model_block, effort_block, verbosity_block, tier_block):
            base_row.addLayout(block, 1)
        self.edit_base_button = QPushButton("Edit base configuration…")
        self.edit_base_button.clicked.connect(lambda: self._edit_target("base:default"))
        base_row.addWidget(self.edit_base_button, 0)
        self.base_card.body.addLayout(base_row)
        self.base_meta = QLabel("")
        self.base_meta.setObjectName("faint")
        self.base_meta.setWordWrap(True)
        self.base_card.body.addWidget(self.base_meta)
        self.layout_.addWidget(self.base_card)

        self.profiles_card = Card("Profile layers", "Files named <profile>.config.toml layered on top of the base config. Selected with: codex --profile <name>")
        self.table = StyledTable(["Profile", "Model", "Reasoning", "Verbosity", "Service tier", "Role category", "File", "Status"])
        self.table.setMinimumHeight(300)
        self.table.cellDoubleClicked.connect(lambda *_: self._edit_selected())
        self.profiles_card.body.addWidget(self.table)
        footer = QHBoxLayout()
        self.footer_note = QLabel("")
        self.footer_note.setObjectName("faint")
        self.footer_note.setWordWrap(True)
        footer.addWidget(self.footer_note, 1)
        self.edit_profile_button = QPushButton("Edit selected profile…")
        self.edit_profile_button.clicked.connect(self._edit_selected)
        footer.addWidget(self.edit_profile_button)
        self.profiles_card.body.addLayout(footer)
        self.layout_.addWidget(self.profiles_card)
        self.layout_.addStretch(1)
        self._wire_tooltips()

    def _value_block(self, label: str) -> tuple[QLabel, QVBoxLayout]:
        layout = QVBoxLayout()
        layout.setSpacing(2)
        caption = QLabel(label.upper())
        caption.setObjectName("metricLabel")
        value = QLabel("—")
        value.setObjectName("bigValue")
        layout.addWidget(caption)
        layout.addWidget(value)
        return value, layout

    def refresh(self) -> None:
        settings = self.engine.settings()
        state = self.engine.load_state()
        self.banner.set_colors(self.colors)
        if settings.mode == "monitor_only":
            self.banner.set_content(
                "info",
                "Monitor Only is active",
                "Profiles and the base configuration are read-only. Switch to Automatic Maintenance or Adaptive Optimization to enable explicit, transactional edits.",
            )
            self.edit_base_button.setEnabled(False)
            self.edit_profile_button.setEnabled(False)
        else:
            self.banner.set_content(
                "warn",
                f"{MODE_LABELS[settings.mode]} is active",
                "Explicit edits below change the active Codex configuration. Each edit creates a verified backup first; automatic maintenance may also upgrade deprecated models.",
            )
            self.edit_base_button.setEnabled(True)
            self.edit_profile_button.setEnabled(True)

        base = state.targets.get("base:default")
        if base:
            self.base_model.setText(base.model or "—")
            self.base_effort.setText(effort_label(base.reasoning_effort))
            self.base_verbosity.setText(effort_label(base.verbosity))
            self.base_tier.setText(base.service_tier or "default")
            file_state = state.files.get("config.toml")
            self.base_meta.setText(
                f"config.toml · {len(state.targets)} managed targets · parsed {format_datetime(state.loaded_at)}"
                + (f" · {file_state.text.count(chr(10)) + 1} lines" if file_state else "")
            )
        else:
            self.base_model.setText("Unavailable")
            self.base_effort.setText("—")
            self.base_verbosity.setText("—")
            self.base_tier.setText("—")
            invalid = "config.toml" in state.invalid_files
            self.base_meta.setText("config.toml could not be parsed; fix the TOML syntax before editing. Unknown fields are otherwise preserved untouched." if invalid else "config.toml was not found.")

        profiles = [t for t in state.targets.values() if t.target_type == "profile"]
        rows: list[list[Any]] = []
        for target in profiles:
            parsed_ok = not target.parse_error
            status_color = tone_color("good" if parsed_ok else "bad", self.colors)
            rows.append(
                [
                    target.display_name,
                    target.model or "—",
                    effort_label(target.reasoning_effort),
                    effort_label(target.verbosity),
                    target.service_tier or "—",
                    ROLE_LABELS.get(target.role_category, target.role_category),
                    target.relative_path,
                    ("Parsed" if parsed_ok else "Invalid", status_color),
                ]
            )
        self.table.set_rows(rows, stretch_col=5, widths={0: 135, 1: 155, 2: 100, 3: 90, 4: 95, 6: 160, 7: 80})
        if profiles:
            self.table.selectRow(0)
        else:
            self.footer_note.setText("No profile layer files (*.config.toml) were found in the Codex home.")
        if profiles:
            self.footer_note.setText("Double-click a row or select it and choose Edit. Comments, formatting and unknown TOML fields are preserved.")

    def _edit_selected(self) -> None:
        row = self.table.selected_row()
        if row is None:
            self.window.toast("Select a profile first.", "warn")
            return
        state = self.engine.load_state()
        profiles = [t for t in state.targets.values() if t.target_type == "profile"]
        if row >= len(profiles):
            return
        self._edit_target(profiles[row].target_id)

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "profiles.base_model": self.base_model,
            "profiles.base_effort": self.base_effort,
            "profiles.base_verbosity": self.base_verbosity,
            "profiles.base_tier": self.base_tier,
            "profiles.edit_base_button": self.edit_base_button,
            "profiles.profile_table": self.table,
            "profiles.edit_profile_button": self.edit_profile_button,
        }
        apply_tooltips(mapping)

    def _edit_target(self, target_id: str) -> None:
        settings = self.engine.settings()
        if settings.mode == "monitor_only":
            self.window.toast("Monitor Only never modifies configuration. Change mode first.", "warn")
            return
        state = self.engine.load_state()
        target = state.targets.get(target_id)
        if target is None:
            self.window.toast("This configuration target is not available or its file is invalid.", "bad")
            return
        catalog = self.engine.latest_catalog()
        if catalog is None or not catalog.complete or not catalog.models:
            self.window.toast("Run Check Now to capture a complete model catalog before editing.", "warn")
            return
        dialog = EditTargetDialog(target, catalog, MODE_LABELS[settings.mode], self)
        if dialog.exec() != EditTargetDialog.DialogCode.Accepted:
            return
        values = dialog.values()

        def do_edit() -> dict[str, Any]:
            return self.engine.update_target(
                target_id,
                model=values["model"],
                reasoning_effort=values["reasoning_effort"],
                verbosity=values.get("verbosity"),
                actor="user",
            )

        def done(tx: dict[str, Any]) -> None:
            self.window.refresh_all()
            self.window.toast(f"Saved {target.display_name} · backup {tx.get('backup_id', 'created')}", "good")

        self.window.run_task(do_edit, done, busy_text="Saving configuration transactionally…")
