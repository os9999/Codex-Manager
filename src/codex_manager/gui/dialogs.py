"""Dialogs for explicit configuration edits."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ..catalog import CatalogSnapshot
from ..config_state import TargetState
from ..policy import _supported_levels, display_target


class EditTargetDialog(QDialog):
    """Edit model/reasoning/verbosity for one managed target with catalog validation."""

    def __init__(
        self,
        target: TargetState,
        catalog: CatalogSnapshot | None,
        current_mode_label: str,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.target = target
        self.catalog = catalog
        self.setWindowTitle("Edit configuration target")
        self.setModal(True)
        self.setMinimumWidth(520)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)
        title = QLabel(display_target(target))
        title.setObjectName("pageTitle")
        title.setStyleSheet("font-size: 17px;")
        root.addWidget(title)
        subtitle = QLabel(
            f"Explicit edit in {current_mode_label}. A verified backup is created and the change is validated + transactionally rolled back on failure."
        )
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)
        self.model_combo = QComboBox()
        self.effort_combo = QComboBox()
        self.verbosity_combo = QComboBox()
        for value, label in (("low", "Low"), ("medium", "Medium"), ("high", "High")):
            self.verbosity_combo.addItem(label, value)
        models = sorted(catalog.models, key=lambda m: (bool(m.get("hidden")), 0 if m.get("is_default") else 1, m["id"])) if catalog else []
        for model in models:
            tags = []
            if model.get("is_default"):
                tags.append("default")
            if model.get("hidden"):
                tags.append("hidden")
            if model.get("upgrade"):
                tags.append(f"upgrade → {model['upgrade']}")
            label = model["id"] + (f"  ·  {', '.join(tags)}" if tags else "")
            self.model_combo.addItem(label, model["id"])
        index = self.model_combo.findData(target.model)
        if index >= 0:
            self.model_combo.setCurrentIndex(index)
            # Keep the target's current effort selectable even if the model is missing.
        # If current model is not in catalog (deprecated/removed), add it so the
        # dialog reflects reality; user must choose a catalog model to save.
        if index < 0 and target.model:
            self.model_combo.insertItem(0, f"{target.model}  ·  not in current catalog", target.model)
            self.model_combo.setCurrentIndex(0)
        self.model_combo.currentIndexChanged.connect(self._model_changed)
        form.addRow("Model", self.model_combo)
        form.addRow("Reasoning effort", self.effort_combo)
        if target.verbosity_path is not None:
            vidx = self.verbosity_combo.findData(target.verbosity or "low")
            self.verbosity_combo.setCurrentIndex(max(0, vidx))
            form.addRow("Verbosity", self.verbosity_combo)
        else:
            self.verbosity_combo.hide()
        root.addLayout(form)

        self.note = QLabel("")
        self.note.setObjectName("faint")
        self.note.setWordWrap(True)
        root.addWidget(self.note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        save = buttons.button(QDialogButtonBox.StandardButton.Save)
        save.setText("Save transaction")
        save.setObjectName("primaryButton")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancel")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._populate_efforts(current=True)

    def _current_meta(self) -> dict[str, Any] | None:
        if not self.catalog:
            return None
        return self.catalog.by_id.get(str(self.model_combo.currentData() or ""))

    def _model_changed(self) -> None:
        self._populate_efforts(current=False)

    def _populate_efforts(self, *, current: bool) -> None:
        self.effort_combo.clear()
        meta = self._current_meta()
        levels = _supported_levels(meta)
        if not levels:
            # Unknown model: preserve existing effort so save validation reports
            # the unsupported model instead of silently inventing a value.
            levels = [self.target.reasoning_effort] if self.target.reasoning_effort else ["medium"]
            self.note.setText("This model is not present in the current catalog. Choose a catalog model before saving.")
        else:
            self.note.setText(f"{meta.get('id')} supports: {', '.join(levels)}.")
        from .formatting import effort_label

        for level in levels:
            self.effort_combo.addItem(effort_label(level), level)
        desired = self.target.reasoning_effort if current else (meta.get("default_reasoning_effort") if meta else "")
        if desired:
            idx = self.effort_combo.findData(desired)
            if idx < 0:
                idx = self.effort_combo.findData(meta.get("default_reasoning_effort") if meta else "")
            self.effort_combo.setCurrentIndex(max(0, idx))

    def _on_accept(self) -> None:
        meta = self._current_meta()
        if meta is None:
            self.note.setText("The selected model is not in the current catalog and cannot be saved safely.")
            return
        self.accept()

    def values(self) -> dict[str, str]:
        result = {
            "model": str(self.model_combo.currentData() or ""),
            "reasoning_effort": str(self.effort_combo.currentData() or ""),
        }
        if self.target.verbosity_path is not None:
            result["verbosity"] = str(self.verbosity_combo.currentData() or "low")
        return result
