"""The selected layer's effect pipeline: add/remove/reorder steps, parameters, mood generator.

A mixin of :class:`ui.main_window.MainWindow` — split out of that file
verbatim (2026-10-04); it reads and writes the window's own state via
``self``.
"""

from __future__ import annotations

import copy
import random
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QListWidgetItem, QMessageBox, QProgressDialog, QWidget

from glitcher import (
    all_effects,
    format_recipe,
    generate_pipeline,
    get_effect,
    Pipeline,
    PipelineStep,
    randomize_values,
    reroll_unlocked,
)
from glitcher.mood import intensity_window, parse_recipe_full, recipe_mismatch
from glitcher.user_moods import USER_MOOD_PREFIX, UserMoodError, all_moods, delete_user_mood, load_user_mood
from ui.image_io import downscale_for_preview
from ui.mood_editor import MoodEditorDialog
from ui.command_palette import CommandPalette
from ui.custom_effect_editor import CustomEffectEditorDialog
from ui.effects_menu import build_effects_menu, compute_effect_thumbnails
from ui.param_widgets import build_step_panel, EmptyPanel
from ui.recent_effects import get_recent_effects, record_recent_effect
from ui.variants_dialog import VariantsDialog
from ui.workers import SurpriseWorker
from ui.window.constants import EMPTY_PANEL_TEXT, SEED_MAX

MOOD_PREVIEW_SIDE = 240  # longest side of the thumbnail the mood editor renders its previews on

SURPRISE_COUNT = 6


class StepsMixin:

    # ------------------------------------------------------------- step edits

    def _ensure_effect_thumbnails(self) -> dict[str, Any]:
        if self._thumb_source is None:
            return {}
        key = id(self._thumb_source)
        if self._effect_thumb_cache_key != key:
            self._effect_thumb_cache = compute_effect_thumbnails(self._thumb_source)
            self._effect_thumb_cache_key = key
        return self._effect_thumb_cache

    def _open_add_menu(self, anchor: QWidget | None = None) -> None:
        anchor = anchor or self._add_button
        menu = build_effects_menu(
            self,
            self._add_step,
            recent_names=get_recent_effects(),
            thumbnails=self._ensure_effect_thumbnails(),
            preview_source=self._preview_source,
        )
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _open_add_menu_from_toolbar(self) -> None:
        self._open_add_menu(self._toolbar.widgetForAction(self.add_effect_action))

    def _open_custom_effect_editor(self) -> None:
        dialog = CustomEffectEditorDialog(self._preview_source, self)
        if dialog.exec() == QDialog.Accepted:
            self._custom_effects_panel.refresh()

    def _on_insert_custom_effect(self, name: str) -> None:
        try:
            cls = get_effect(name)
        except KeyError:
            QMessageBox.critical(self, "Insert failed", "That custom effect no longer exists.")
            self._custom_effects_panel.refresh()
            return
        self._add_step(cls)

    def _open_command_palette(self) -> None:
        if self._busy:  # Fill / Proof / Save hold the document: no new step under their feet
            return
        palette = CommandPalette(all_effects(), self)
        palette.exec()
        if palette.selected is not None:
            self._add_step(palette.selected)

    def _add_step(self, cls: type) -> None:
        self._append_step(PipelineStep.from_effect(cls()))
        record_recent_effect(cls.name)

    def _append_step(self, step: PipelineStep) -> None:
        """The one place a new effect enters the pipeline (menu, Ctrl+K,
        Adjustments, custom effects): with a selection active it starts masked
        by it, if Settings says so."""
        mask = self._mask_for_new_step()
        if mask is not None:
            step.mask = mask
        self._pipeline.steps.append(step)
        self._set_history_label(f"Add {step.effect.label}")
        self._refresh_steps()
        self._step_list.setCurrentRow(len(self._pipeline.steps) - 1)
        self._schedule_preview()

    def _refresh_steps(self) -> None:
        self._step_list.blockSignals(True)
        self._step_list.clear()
        for step in self._pipeline.steps:
            text = f"🔒 {step.effect.label}" if step.locked else step.effect.label
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if step.enabled else Qt.Unchecked)
            item.setData(Qt.UserRole, id(step))
            self._step_list.addItem(item)
        self._step_list.blockSignals(False)
        self._update_step_buttons()

    def _on_item_check(self, item: QListWidgetItem) -> None:
        idx = self._step_list.row(item)
        if 0 <= idx < len(self._pipeline.steps):
            self._pipeline.steps[idx].enabled = item.checkState() == Qt.Checked
            self._set_history_label(f"Toggle {self._pipeline.steps[idx].effect.label}")
            self._schedule_preview()

    def _on_selection_changed(self) -> None:
        items = self._step_list.selectedItems()
        if not items:
            self._exit_paint_mask_mode()
            self._selected_index = None
            self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
            self._update_step_buttons()
            return
        idx = self._step_list.row(items[0])
        if not (0 <= idx < len(self._pipeline.steps)):
            return
        if self._painting_mask_step_index is not None and idx != self._painting_mask_step_index:
            self._exit_paint_mask_mode()
        self._selected_index = idx
        step = self._pipeline.steps[idx]
        panel = build_step_panel(step, self._on_params_changed, self._on_step_mask_changed, self._on_paint_mask_toggled)
        self._paint_mask_button = panel.paint_mask_button
        self._replace_param_panel(panel)
        self._update_step_buttons()

    def _replace_param_panel(self, panel: QWidget) -> None:
        while self._param_host_layout.count():
            old = self._param_host_layout.takeAt(0)
            w = old.widget()
            if w is not None:
                w.hide()  # gone now, not one event-loop turn later
                w.deleteLater()
        self._param_host_layout.addWidget(panel)
        # Every call site sets `_selected_index` (or clears it) just before
        # replacing the panel — refresh the mask overlay here once instead
        # of at each of those call sites (plan 1.2).
        self._refresh_canvas_overlays()

    def _on_params_changed(self, values: dict[str, Any]) -> None:
        if self._selected_index is None:
            return
        step = self._pipeline.steps[self._selected_index]
        step.values = copy.deepcopy(values)
        self._set_history_label(f"Edit {step.effect.label}")
        self._schedule_preview()

    def _on_step_mask_changed(self, values: dict[str, Any]) -> None:
        if self._selected_index is None:
            return
        step = self._pipeline.steps[self._selected_index]
        step.mask = copy.deepcopy(values)
        self._set_history_label(f"Edit {step.effect.label} Mask")
        # The overlay is pure geometry — it must track the slider in real
        # time, not wait for the debounced render (plan 1.2).
        self._refresh_canvas_overlays()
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
        self._set_history_label(f"Move {steps[new_idx].effect.label}")
        self._refresh_steps()
        self._step_list.setCurrentRow(new_idx)
        self._schedule_preview()

    def _on_rows_moved(self, *args: Any) -> None:
        """Sync the pipeline order after a drag-and-drop reorder of the list."""
        tokens = [
            self._step_list.item(i).data(Qt.UserRole)
            for i in range(self._step_list.count())
        ]
        by_token = {id(s): s for s in self._pipeline.steps}
        new_steps = [by_token[t] for t in tokens if t in by_token]
        if len(new_steps) != len(self._pipeline.steps):
            return  # unexpected — leave the model untouched
        self._pipeline.steps = new_steps
        self._set_history_label("Move Step")
        row = self._step_list.currentRow()
        self._selected_index = row if 0 <= row < len(new_steps) else None
        self._update_step_buttons()
        self._schedule_preview()

    def _remove_selected(self) -> None:
        if self._selected_index is None:
            return
        self._set_history_label(f"Remove {self._pipeline.steps[self._selected_index].effect.label}")
        del self._pipeline.steps[self._selected_index]
        self._selected_index = None
        self._refresh_steps()
        self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
        self._schedule_preview()

    def _reset_pipeline(self) -> None:
        self._pipeline = Pipeline()
        self._set_history_label("Reset Pipeline")
        self._selected_index = None
        self._refresh_steps()
        self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
        self._schedule_preview()

    # ------------------------------------------------------- mood randomizer

    def _update_mood_buttons(self, *_: object) -> None:
        is_user = str(self._mood_combo.currentData() or "").startswith(USER_MOOD_PREFIX)
        self._mood_delete_button.setEnabled(is_user)
        self._mood_edit_button.setEnabled(self._mood_combo.currentData() is not None)
        self._mood_dup_button.setEnabled(self._mood_combo.currentData() is not None)

    def _open_mood_editor(self, existing=None, start_from: str | None = None) -> None:
        source = self._preview_source if self._preview_source is not None else self._thumb_source
        thumb = None if source is None else downscale_for_preview(source, MOOD_PREVIEW_SIDE)
        dialog = MoodEditorDialog(existing=existing, start_from=start_from, thumb=thumb, parent=self)
        if dialog.exec() == QDialog.Accepted and dialog.saved_mood_id:
            self._mood_combo.reload()
            self._mood_combo.select(dialog.saved_mood_id)
            self.statusBar().showMessage(f"Mood '{self._mood_combo.currentText()}' saved")

    def _on_new_mood(self) -> None:
        self._open_mood_editor()

    def _on_duplicate_mood(self) -> None:
        self._open_mood_editor(start_from=self._mood_combo.currentData())

    def _on_edit_mood(self) -> None:
        mood_id = self._mood_combo.currentData()
        if mood_id is None:
            return
        if not mood_id.startswith(USER_MOOD_PREFIX):  # built-ins are read-only: edit a copy
            self._open_mood_editor(start_from=mood_id)
            return
        try:
            existing = load_user_mood(mood_id[len(USER_MOOD_PREFIX):])
        except UserMoodError as exc:
            self._mood_combo.reload()
            self.statusBar().showMessage(f"Cannot edit this mood: {exc}")
            return
        self._open_mood_editor(existing=existing)

    def _on_delete_mood(self) -> None:
        mood_id = self._mood_combo.currentData()
        if mood_id is None or not mood_id.startswith(USER_MOOD_PREFIX):
            return
        name = self._mood_combo.currentText()
        box = QMessageBox(
            QMessageBox.Question, "Delete mood",
            f"Delete the mood \u201c{name}\u201d? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No, self,
        )
        box.setTextFormat(Qt.PlainText)  # the label comes from a file on disk
        box.setDefaultButton(QMessageBox.No)
        box.exec()
        if box.standardButton(box.clickedButton()) != QMessageBox.Yes:
            return
        try:
            delete_user_mood(mood_id[len(USER_MOOD_PREFIX):])
        except UserMoodError as exc:
            self.statusBar().showMessage(f"Cannot delete: {exc}")
            return
        self._mood_combo.reload()  # the deleted one was selected: falls back to the first built-in
        self._update_mood_buttons()
        self.statusBar().showMessage(f"Mood '{name}' deleted; using '{self._mood_combo.currentText()}'")

    def _on_new_seed(self) -> None:
        self._seed_spin.setValue(random.randint(0, SEED_MAX))

    def _mood_intensity(self) -> tuple[float, float] | None:
        """The intensity override from the panel; ``None`` when Auto is checked."""
        if self._intensity_auto.isChecked():
            return None
        return intensity_window(self._intensity_slider.value() / 100)

    def _on_generate_pipeline(self) -> None:
        self._generate(self._mood_intensity())

    def _generate(self, intensity: tuple[float, float] | None, warning: str | None = None) -> None:
        mood_id = self._mood_combo.currentData()
        if mood_id is None:
            return
        seed = self._seed_spin.value()
        moods = all_moods()
        try:
            pipeline = generate_pipeline(mood_id, seed, intensity=intensity, moods=moods)
        except ValueError as exc:  # e.g. the user mood file was deleted since the combo loaded
            self._mood_combo.reload()
            self.statusBar().showMessage(str(exc))
            return
        self._pipeline = pipeline
        self._set_history_label(f"Generate {self._mood_combo.currentText()}")
        self._selected_index = None
        self._refresh_steps()
        self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
        self._recipe_edit.setText(format_recipe(mood_id, seed, intensity, moods))
        message = f"Generated '{self._mood_combo.currentText()}' · seed {seed}"
        self.statusBar().showMessage(f"{message} · {warning}" if warning else message)
        self._schedule_preview()

    def _on_recipe_submitted(self) -> None:
        moods = all_moods()
        try:
            recipe = parse_recipe_full(self._recipe_edit.text(), moods)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc))
            return
        self._mood_combo.select(recipe.mood_id)
        self._seed_spin.setValue(recipe.seed)
        # The recipe's own intensity is used once, exactly; the Intensity controls are
        # left alone so the next Generate keeps whatever the user had set.
        self._generate(recipe.intensity, recipe_mismatch(recipe, moods))

    def _on_copy_recipe(self) -> None:
        QApplication.clipboard().setText(self._recipe_edit.text())
        self.statusBar().showMessage("Recipe copied to clipboard")

    def _reroll_unlocked(self) -> None:
        if not self._pipeline.steps:
            return
        self._pipeline = reroll_unlocked(self._pipeline)
        self._set_history_label("Reroll Steps")
        self._refresh_steps()
        if self._selected_index is not None:
            self._step_list.setCurrentRow(self._selected_index)
        self._schedule_preview()

    def _on_surprise_me(self) -> None:
        """Render a few freshly generated sets of effects on top of the current
        steps and let the user pick one: the picked set is appended to the
        effect list, never replacing what is already there."""
        mood_id = self._mood_combo.currentData()
        if mood_id is None:
            return
        thumb_source = self._thumb_source if self._thumb_source is not None else self._preview_source
        if thumb_source is None:
            QMessageBox.information(self, "No image", "Open an image first.")
            return
        intensity = self._mood_intensity()
        moods = all_moods()
        try:
            additions = [
                generate_pipeline(mood_id, random.randint(0, SEED_MAX), intensity=intensity, moods=moods)
                for _ in range(SURPRISE_COUNT)
            ]
        except ValueError as exc:
            self._mood_combo.reload()
            self.statusBar().showMessage(str(exc))
            return
        # Each variant is previewed as it will look: the current steps followed by
        # the new ones. The current steps are copied so the worker thread never
        # touches the live pipeline.
        base_steps = self._pipeline.steps
        self._surprise_base_len = len(base_steps)
        candidates = [Pipeline(steps=copy.deepcopy(base_steps) + extra.steps) for extra in additions]

        self._set_busy(True)
        dialog = QProgressDialog("Rendering variants…", "", 0, 0, self)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setCancelButton(None)
        self._progress_dialog = dialog

        worker = SurpriseWorker(candidates, thumb_source, self)
        worker.succeeded.connect(self._on_surprise_rendered)
        worker.failed.connect(self._on_surprise_failed)
        self._active_worker = worker
        dialog.show()
        worker.start()

    def _on_surprise_rendered(self, items: list) -> None:
        self._finish_busy()
        pixmap_items = [(candidate, QPixmap.fromImage(image)) for candidate, image in items]
        dialog = VariantsDialog(pixmap_items, title="Pick a variant", parent=self)
        if dialog.exec() != QDialog.Accepted:
            return
        chosen = dialog.selected_payload()
        if chosen is None:
            return
        self._add_surprise_steps(chosen.steps[self._surprise_base_len:])

    def _add_surprise_steps(self, new_steps: list[PipelineStep]) -> None:
        """Append the picked Surprise me effects after the existing ones, as one
        undoable History entry, and select the last one added."""
        if not new_steps:
            return
        self._pipeline.steps.extend(new_steps)
        labels = ", ".join(step.effect.label for step in new_steps)
        self._set_history_label(f"Surprise Me: {labels}")
        self._refresh_steps()
        self._step_list.setCurrentRow(len(self._pipeline.steps) - 1)
        self.statusBar().showMessage(f"Surprise me added {len(new_steps)} effect(s): {labels}")
        self._schedule_preview()

    def _on_surprise_failed(self, message: str) -> None:
        self._finish_busy()
        QMessageBox.warning(self, "Surprise me failed", message)

    def _update_step_buttons(self) -> None:
        has_sel = self._selected_index is not None
        count = len(self._pipeline.steps)
        self._remove_button.setEnabled(has_sel)
        self._duplicate_button.setEnabled(has_sel)
        self._randomize_button.setEnabled(has_sel)
        self._lock_button.setEnabled(has_sel)
        self._up_button.setEnabled(has_sel and (self._selected_index or 0) > 0)
        self._down_button.setEnabled(
            has_sel and self._selected_index is not None and self._selected_index < count - 1
        )
        self._lock_button.blockSignals(True)
        self._lock_button.setChecked(has_sel and self._pipeline.steps[self._selected_index].locked)
        self._lock_button.blockSignals(False)

    def _duplicate_selected(self) -> None:
        if self._selected_index is None:
            return
        idx = self._selected_index
        original = self._pipeline.steps[idx]
        duplicate = PipelineStep(
            effect=original.effect,
            values=copy.deepcopy(original.values),
            enabled=original.enabled,
            mask=copy.deepcopy(original.mask),
        )
        self._pipeline.steps.insert(idx + 1, duplicate)
        self._set_history_label(f"Duplicate {original.effect.label}")
        self._refresh_steps()
        self._step_list.setCurrentRow(idx + 1)
        self._schedule_preview()

    def _randomize_selected(self) -> None:
        if self._selected_index is None:
            return
        step = self._pipeline.steps[self._selected_index]
        step.values = randomize_values(step.effect.params)
        self._set_history_label(f"Randomize {step.effect.label}")
        self._on_selection_changed()
        self._schedule_preview()

    def _toggle_lock_selected(self) -> None:
        if self._selected_index is None:
            return
        idx = self._selected_index
        step = self._pipeline.steps[idx]
        step.locked = not step.locked
        self._refresh_steps()
        self._step_list.setCurrentRow(idx)
