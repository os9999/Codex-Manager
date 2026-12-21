"""Subagents workspace: defaults and custom subagent overlays."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ...config_state import effective_agent_defaults
from ...settings import MODE_LABELS, ROLE_LABELS
from ..dialogs import EditTargetDialog
from ..formatting import effort_label, format_bytes
from ..widgets import Badge, Banner, Card, StyledTable
from ..tooltips import apply_tooltips
from .base import BasePage


class SubagentsPage(BasePage):
    TITLE = "Subagents"
    SUBTITLE = "Default delegation settings and custom subagent overlays in agents/*.toml."
    help_topic = "subagents"

    def __init__(self, window: Any, parent: QWidget | None = None):
        super().__init__(window, parent)
        self.banner = Banner("info", "", "")
        self.layout_.addWidget(self.banner)

        self.defaults_card = Card(
            "Delegation defaults",
            "[agents] in config.toml governs subagent enablement, concurrency and the default model/effort.",
            icon_name="subagents",
        )
        row = QHBoxLayout()
        row.setSpacing(16)
        self.enabled_value = self._block("Subagents enabled")
        self.concurrent_value = self._block("Max concurrent threads")
        self.model_value = self._block("Default subagent model")
        self.effort_value = self._block("Default reasoning effort")
        for label, layout in (self.enabled_value, self.concurrent_value, self.model_value, self.effort_value):
            row.addLayout(layout, 1)
        self.edit_defaults = QPushButton("Edit default subagent…")
        self.edit_defaults.clicked.connect(lambda: self._edit_target("subagent:default"))
        row.addWidget(self.edit_defaults, 0)
        self.defaults_card.body.addLayout(row)
        self.defaults_note = QLabel("")
        self.defaults_note.setObjectName("faint")
        self.defaults_note.setWordWrap(True)
        self.defaults_card.body.addWidget(self.defaults_note)
        self.layout_.addWidget(self.defaults_card)

        self.agents_card = Card(
            "Custom subagents",
            "Named role workers from agents/*.toml. developer_instructions are never displayed or exported; only size and configuration metadata are shown.",
        )
        self.table = StyledTable(["Subagent", "Model", "Reasoning", "Verbosity", "Role category", "Description", "Instructions", "File"])
        self.table.setMinimumHeight(320)
        self.table.cellDoubleClicked.connect(lambda *_: self._edit_selected())
        self.agents_card.body.addWidget(self.table)
        footer = QHBoxLayout()
        self.footer_note = QLabel("")
        self.footer_note.setObjectName("faint")
        self.footer_note.setWordWrap(True)
        footer.addWidget(self.footer_note, 1)
        self.edit_agent_button = QPushButton("Edit selected subagent…")
        self.edit_agent_button.clicked.connect(self._edit_selected)
        footer.addWidget(self.edit_agent_button)
        self.agents_card.body.addLayout(footer)
        self.layout_.addWidget(self.agents_card)
        self.layout_.addStretch(1)
        self._wire_tooltips()

    def _block(self, label: str) -> tuple[QLabel, QVBoxLayout]:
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
        base = state.files.get("config.toml")
        agents_table = base.get_path(("agents",), {}) if base and base.parse_ok else {}
        agents_table = agents_table if isinstance(agents_table, dict) else {}
        defaults = effective_agent_defaults(state)
        defaults_target = state.targets.get("subagent:default")
        self.banner.set_colors(self.colors)
        if settings.mode == "monitor_only":
            self.banner.set_content("info", "Read-only in Monitor Only", "Switch to Automatic Maintenance or Adaptive Optimization to edit subagent defaults or custom agent overlays.")
            self.edit_defaults.setEnabled(False)
            self.edit_agent_button.setEnabled(False)
        else:
            self.banner.set_content("warn", f"{MODE_LABELS[settings.mode]} is active", "Changes create a verified backup first and preserve unknown fields, comments and instruction text.")
            self.edit_defaults.setEnabled(defaults_target is not None)
            self.edit_agent_button.setEnabled(True)

        enabled = agents_table.get("enabled")
        self.enabled_value[0].setText("Yes" if enabled is True else "No" if enabled is False else "Default (enabled)")
        concurrent = agents_table.get("max_concurrent_threads_per_session")
        self.concurrent_value[0].setText(str(concurrent) if isinstance(concurrent, int) else "Not set")
        self.model_value[0].setText(defaults["model"] or "Inherits base")
        self.effort_value[0].setText(effort_label(defaults["reasoning_effort"]))
        if defaults_target is not None:
            self.defaults_note.setText(
                "Explicit [agents] defaults are configured. Custom agents without their own model would inherit the base model unless overridden by these defaults."
            )
        else:
            self.defaults_note.setText("No [agents] default_subagent_model is set; values shown are inherited from the base configuration.")

        agents = [t for t in state.targets.values() if t.target_type == "agent"]
        rows: list[list[Any]] = []
        for target in agents:
            description = target.description or "—"
            if len(description) > 96:
                description = description[:93] + "…"
            rows.append(
                [
                    target.name,
                    target.model or "Inherited",
                    effort_label(target.reasoning_effort),
                    effort_label(target.verbosity),
                    ROLE_LABELS.get(target.role_category, target.role_category),
                    description,
                    format_bytes(target.instructions_bytes),
                    target.relative_path,
                ]
            )
        self.table.set_rows(rows, stretch_col=5, widths={0: 150, 1: 140, 2: 95, 3: 85, 4: 180, 6: 85, 7: 140})
        if agents:
            self.table.selectRow(0)
            self.footer_note.setText(f"{len(agents)} custom subagents found. Double-click a row or use the button to edit.")
        else:
            self.footer_note.setText("No custom subagent files were found in the agents directory.")

    def _edit_selected(self) -> None:
        row = self.table.selected_row()
        if row is None:
            self.window.toast("Select a subagent first.", "warn")
            return
        state = self.engine.load_state()
        agents = [t for t in state.targets.values() if t.target_type == "agent"]
        if row >= len(agents):
            return
        self._edit_target(agents[row].target_id)

    # -- tooltip wiring -------------------------------------------------
    def _wire_tooltips(self) -> None:
        mapping = {
            "subagents.enabled_value": self.enabled_value[0],
            "subagents.concurrent_value": self.concurrent_value[0],
            "subagents.model_value": self.model_value[0],
            "subagents.effort_value": self.effort_value[0],
            "subagents.edit_defaults_button": self.edit_defaults,
            "subagents.agent_table": self.table,
            "subagents.edit_agent_button": self.edit_agent_button,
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
            self.window.toast("This subagent target is not available or its file is invalid.", "bad")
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
            self.window.toast(f"Saved {target.name} · backup {tx.get('backup_id', 'created')}", "good")

        self.window.run_task(do_edit, done, busy_text="Saving subagent configuration transactionally…")
