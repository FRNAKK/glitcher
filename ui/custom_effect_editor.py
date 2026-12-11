"""Compose built-in effects into a new, reusable named effect.

``CustomEffectEditorDialog`` is a small, self-contained pipeline builder —
narrower than ``MainWindow`` on purpose (no lock/mood/undo, just compose +
preview + save). Listing/deleting what's been saved lives in
``ui/custom_effects_panel.py``.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from glitcher import Pipeline, PipelineStep, pipeline_from_dict, pipeline_to_dict
from glitcher.canvas import Document, Layer
from glitcher.custom_effects import add_custom_effect, register_custom_effect

from ui.effects_menu import build_effects_menu, compute_effect_thumbnails
from ui.param_widgets import EmptyPanel, build_step_panel
from ui.preview import PreviewLabel
from ui.recent_effects import get_recent_effects, record_recent_effect
from ui.workers import PreviewWorker

DEBOUNCE_MS = 80
# a plain str on purpose: the NoStepText variant adds a second "+ Add effect" (QA m10), and the
# real one is right above the list in this dialog
EMPTY_PANEL_TEXT = "No effect selected. Pick a step in the list to edit its parameters."


class CustomEffectEditorDialog(QDialog):
    def __init__(self, preview_source: np.ndarray | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._base_title = "New Custom Effect"
        self.setWindowTitle(self._base_title)
        self.resize(780, 560)

        self._preview_source = preview_source
        # Computed lazily on first "+ Add effect" click — the dialog's own
        # preview_source never changes after construction, so no cache-key
        # tracking is needed (unlike MainWindow, which can switch layers).
        self._effect_thumb_cache: dict | None = None
        self._pipeline = Pipeline()
        self._selected_index: int | None = None
        self._preview_worker: PreviewWorker | None = None
        self._preview_render_pending = False
        self._preview_chain_active = False

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(DEBOUNCE_MS)
        self._debounce.timeout.connect(self._render_preview)

        self._build_ui()
        self._render_preview()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)

        form_row = QHBoxLayout()
        form_row.setSpacing(8)
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText('Name (e.g. "Retro TV")')
        self._description_edit = QLineEdit()
        self._description_edit.setPlaceholderText("Description (optional)")
        form_row.addWidget(self._name_edit, 1)
        form_row.addWidget(self._description_edit, 2)
        outer.addLayout(form_row)

        splitter = QSplitter(Qt.Horizontal, self)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        self._add_button = QPushButton("+ Add effect")
        self._add_button.setProperty("class", "primary")
        self._add_button.setCursor(Qt.PointingHandCursor)
        self._add_button.clicked.connect(self._open_add_menu)
        left_layout.addWidget(self._add_button)

        self._step_list = QListWidget()
        self._step_list.setAccessibleName("Custom effect steps")
        self._step_list.itemSelectionChanged.connect(self._on_selection_changed)
        left_layout.addWidget(self._step_list, 1)

        row = QHBoxLayout()
        row.setSpacing(6)
        self._up_button = QPushButton("▲")
        self._down_button = QPushButton("▼")
        self._remove_button = QPushButton("Remove")
        self._remove_button.setProperty("class", "danger")
        self._remove_button.setCursor(Qt.PointingHandCursor)
        self._up_button.clicked.connect(lambda: self._move_selected(-1))
        self._down_button.clicked.connect(lambda: self._move_selected(1))
        self._remove_button.clicked.connect(self._remove_selected)
        row.addWidget(self._up_button)
        row.addWidget(self._down_button)
        row.addWidget(self._remove_button)
        left_layout.addLayout(row)

        self._param_host = QWidget()
        self._param_host_layout = QVBoxLayout(self._param_host)
        self._param_host_layout.setContentsMargins(0, 0, 0, 0)
        self._param_host_layout.addWidget(EmptyPanel(EMPTY_PANEL_TEXT))
        left_layout.addWidget(self._param_host, 1)

        self._preview = PreviewLabel()

        splitter.addWidget(left)
        splitter.addWidget(self._preview)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([320, 460])
        outer.addWidget(splitter, 1)

        self._update_buttons()

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch()
        save_button = QPushButton("Save")
        save_button.setProperty("class", "primary")
        save_button.setCursor(Qt.PointingHandCursor)
        save_button.clicked.connect(self._on_save)
        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        buttons.addWidget(save_button)
        buttons.addWidget(cancel_button)
        outer.addLayout(buttons)

    # ------------------------------------------------------------ steps

    def _open_add_menu(self, anchor: QWidget | None = None) -> None:
        if not isinstance(anchor, QWidget):  # `clicked` passes its checked bool
            anchor = self._add_button
        if self._effect_thumb_cache is None:
            self._effect_thumb_cache = (
                compute_effect_thumbnails(self._preview_source) if self._preview_source is not None else {}
            )
        menu = build_effects_menu(
            self,
            self._add_step,
            recent_names=get_recent_effects(),
            thumbnails=self._effect_thumb_cache,
            preview_source=self._preview_source,
        )
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _add_step(self, cls: type) -> None:
        step = PipelineStep.from_effect(cls())
        self._pipeline.steps.append(step)
        record_recent_effect(cls.name)
        self._refresh_steps()
        self._step_list.setCurrentRow(len(self._pipeline.steps) - 1)
        self._schedule_preview()

    def _refresh_steps(self) -> None:
        self._step_list.blockSignals(True)
        self._step_list.clear()
        for step in self._pipeline.steps:
            self._step_list.addItem(QListWidgetItem(step.effect.label))
        self._step_list.blockSignals(False)
        self._update_buttons()

    def _on_selection_changed(self) -> None:
        items = self._step_list.selectedItems()
        if not items:
            self._selected_index = None
            self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
            self._update_buttons()
            return
        idx = self._step_list.row(items[0])
        self._selected_index = idx
        step = self._pipeline.steps[idx]
        self._replace_param_panel(
            build_step_panel(step, self._on_params_changed, self._on_step_mask_changed)
        )
        self._update_buttons()

    def _replace_param_panel(self, panel: QWidget) -> None:
        while self._param_host_layout.count():
            old = self._param_host_layout.takeAt(0)
            w = old.widget()
            if w is not None:
                w.hide()  # gone now, not one event-loop turn later
                w.deleteLater()
        self._param_host_layout.addWidget(panel)

    def _on_params_changed(self, values: dict[str, Any]) -> None:
        if self._selected_index is None:
            return
        step = self._pipeline.steps[self._selected_index]
        step.values = dict(values)
        self._schedule_preview()

    def _on_step_mask_changed(self, values: dict[str, Any]) -> None:
        if self._selected_index is None:
            return
        self._pipeline.steps[self._selected_index].mask = dict(values)
        self._schedule_preview()

    def _move_selected(self, delta: int) -> None:
        if self._selected_index is None:
            return
        idx = self._selected_index
        new_idx = idx + delta
        if not (0 <= new_idx < len(self._pipeline.steps)):
            return
        steps = self._pipeline.steps
        steps[idx], steps[new_idx] = steps[new_idx], steps[idx]
        self._refresh_steps()
        self._step_list.setCurrentRow(new_idx)
        self._schedule_preview()

    def _remove_selected(self) -> None:
        if self._selected_index is None:
            return
        del self._pipeline.steps[self._selected_index]
        self._selected_index = None
        self._refresh_steps()
        self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
        self._schedule_preview()

    def _update_buttons(self) -> None:
        has_sel = self._selected_index is not None
        count = len(self._pipeline.steps)
        self._remove_button.setEnabled(has_sel)
        self._up_button.setEnabled(has_sel and (self._selected_index or 0) > 0)
        self._down_button.setEnabled(
            has_sel and self._selected_index is not None and self._selected_index < count - 1
        )

    # ---------------------------------------------------------- preview

    def _schedule_preview(self) -> None:
        self._debounce.start()

    def _render_preview(self) -> None:
        if self._preview_source is None:
            self._preview_render_pending = False
            self._preview.set_image(None)
            return
        # Same freeze this dialog used to accept as a tradeoff ("preview is
        # already downscaled") no longer holds now that heavier effects
        # (decompose_paint, fm...) are choosable from its own +Add effect
        # menu — render off-thread, coalescing like MainWindow's preview.
        if self._preview_worker is not None:
            self._preview_render_pending = True
            return
        self._preview_render_pending = False
        # See MainWindow._start_preview_render: setOverrideCursor stacks, so
        # push exactly once per render *chain*, not once per coalesced link,
        # or the single restoreOverrideCursor() below leaves it stuck busy.
        if not self._preview_chain_active:
            self._preview_chain_active = True
            self.setWindowTitle(f"{self._base_title} — Rendering…")
            QApplication.setOverrideCursor(Qt.BusyCursor)
        snapshot = pipeline_from_dict(pipeline_to_dict(self._pipeline))
        document = Document.from_layer(Layer(source=self._preview_source, pipeline=snapshot))
        worker = PreviewWorker(document, 1.0, None, None, self)
        worker.succeeded.connect(self._on_preview_rendered)
        worker.failed.connect(self._on_preview_failed)
        self._preview_worker = worker
        worker.start()

    def _end_preview_chain_if_done(self) -> bool:
        if self._preview_render_pending:
            self._render_preview()
            return False
        if self._preview_chain_active:
            self._preview_chain_active = False
            QApplication.restoreOverrideCursor()
        return True

    def _on_preview_rendered(self, out: np.ndarray, _thumbnails: list, _layer_thumbnails: dict, _clean) -> None:
        self._preview_worker = None
        if self._preview_source is not None:
            self._preview.set_image(out)
        if not self._end_preview_chain_if_done():
            return
        self.setWindowTitle(self._base_title)

    def _on_preview_failed(self, _message: str) -> None:
        self._preview_worker = None  # leave the last good preview showing
        if not self._end_preview_chain_if_done():
            return
        self.setWindowTitle(self._base_title)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._preview_chain_active:
            QApplication.restoreOverrideCursor()
        super().closeEvent(event)

    # -------------------------------------------------------------- save

    def _on_save(self) -> None:
        name = self._name_edit.text().strip()
        if not name:
            QMessageBox.information(self, "Name required", "Give your custom effect a name.")
            return
        if not self._pipeline.steps:
            QMessageBox.information(self, "Empty", "Add at least one effect first.")
            return

        thumbnail = None
        if self._preview_source is not None:
            try:
                thumbnail = self._pipeline.apply(self._preview_source)
            except Exception:  # noqa: BLE001 — save without a thumbnail rather than fail
                thumbnail = None

        definition = add_custom_effect(
            name, self._description_edit.text().strip(), self._pipeline, thumbnail=thumbnail
        )
        register_custom_effect(definition)
        self.accept()
