"""Selections (WP5, D63): the Select menu, the selection state, and what a
selection does — clip Brush/Eraser/Fill, mask new effects, Delete clears pixels.

The selection is *not* part of the undo history (v1): Ctrl+Z reverts pixel
edits and effects, never a selection change. A mixin of
:class:`ui.main_window.MainWindow` (D55); state (``_selection``,
``_last_selection``) is initialised in ``MainWindow.__init__``.
"""

from __future__ import annotations

import uuid

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QInputDialog

from glitcher import selection as sel
from glitcher.canvas import Layer
from glitcher.mask import default_mask, register_painted_mask
from ui import settings
from ui.selection_overlay import SelectionOverlay
from ui.theme import get_theme_manager

NEW_EFFECTS_KEY = "editing/new_effects_use_selection"


class SelectionMixin:
    def _build_selection_actions(self) -> None:
        """Called right after ``_build_shortcut_actions`` (the keymap needs the
        attributes to exist before it is applied)."""

        def action(attr: str, label: str, tip: str, slot) -> None:
            act = QAction(label, self)
            act.setStatusTip(tip)
            act.triggered.connect(slot)
            setattr(self, attr, act)

        action("select_all_action", "All", "Select the whole canvas", self._select_all)
        action("deselect_action", "Deselect", "Drop the selection", lambda: self._set_selection(None))
        action("reselect_action", "Reselect", "Bring back the last selection", self._reselect)
        action("select_inverse_action", "Inverse", "Swap selected and unselected areas", self._select_inverse)
        action("feather_selection_action", "Feather…", "Soften the selection's edge", self._feather_selection)
        action("mask_from_selection_action", "Mask Selected Step from Selection",
               "Use the selection as the selected step's mask", self._mask_step_from_selection)

    def _install_selection(self) -> None:
        """Called once the canvas exists: overlay, Delete/Backspace, enabled state."""
        self._selection_overlay = SelectionOverlay(self._preview.request_overlay_update, self)
        self._preview.set_selection_overlay(self._paint_selection_overlay)
        # The wet stroke is clipped like the committed one, so what you see
        # while dragging is what lands on release.
        self._preview.set_paint_clip(
            lambda: self._selection_overlay.clip_region(self._preview_scale())
            if self._active_selection() is not None else None
        )
        # Only while the canvas has focus: in the Layers/Steps lists the same
        # keys remove a layer/step.
        self._clear_pixels_shortcuts = []
        for key in (QKeySequence.Delete, QKeySequence(Qt.Key_Backspace)):
            shortcut = QShortcut(key, self._preview)
            shortcut.setContext(Qt.WidgetShortcut)
            shortcut.activated.connect(self._clear_selected_pixels)
            self._clear_pixels_shortcuts.append(shortcut)
        self._update_selection_actions()

    # ---------------------------------------------------------------- state

    def _active_selection(self) -> np.ndarray | None:
        """The selection, if it still fits the document (a canvas resize or a
        new document leaves a stale raster that must never be used)."""
        doc, current = self._document, self._selection
        if current is None or doc is None or current.shape != (doc.height, doc.width):
            return None
        return current

    def _set_selection(self, new: np.ndarray | None) -> None:
        if sel.is_empty(new):
            new = None
        if self._selection is not None and new is not self._selection:
            self._last_selection = self._selection
        self._selection = new
        self._selection_overlay.set_selection(new)
        self._update_selection_actions()
        self.statusBar().showMessage("Selection cleared" if new is None else "Selection set", 2000)

    def _apply_selection(self, raster: np.ndarray, mode: str) -> None:
        self._set_selection(sel.combine(self._active_selection(), raster, mode))

    def _selection_mask(self, layer: Layer, box=None) -> np.ndarray | None:
        current = self._active_selection()
        return None if current is None else sel.to_layer_mask(current, layer, box)

    def _update_selection_actions(self) -> None:
        has_sel = self._selection is not None
        self.reselect_action.setEnabled(self._last_selection is not None)
        for action in (self.deselect_action, self.select_inverse_action, self.feather_selection_action, self.mask_from_selection_action):
            action.setEnabled(has_sel)

    def _paint_selection_overlay(self, painter) -> None:
        if self._active_selection() is not None:
            self._selection_overlay.paint(painter, self._preview_scale(), get_theme_manager().palette)

    # ------------------------------------------------------------- commands

    def _select_all(self) -> None:
        if self._document is not None:
            self._set_selection(sel.full(self._document.height, self._document.width))

    def _reselect(self) -> None:
        if self._last_selection is not None:
            self._set_selection(self._last_selection)

    def _select_inverse(self) -> None:
        current = self._active_selection()
        if current is not None:
            self._set_selection(sel.invert(current))

    def _feather_selection(self) -> None:
        current = self._active_selection()
        if current is None:
            return
        radius, ok = QInputDialog.getDouble(self, "Feather Selection", "Radius (px):", 5.0, 0.0, 500.0, 1)
        if ok:
            self._set_selection(sel.feather(current, radius))

    def _clear_selected_pixels(self) -> None:
        """Delete/Backspace on the canvas: erase (alpha → 0) the selected
        pixels of the selected layer, as one undoable pixel patch."""
        layer = self._selected_layer_for_tools()
        current = self._active_selection()
        if layer is None or current is None:
            return
        mask = sel.to_layer_mask(current, layer)
        box = sel.bounds(mask)
        if box is None:
            self.statusBar().showMessage("The selection doesn't touch the selected layer")
            return
        x0, y0, x1, y1 = box
        weight = mask[y0:y1, x0:x1].astype(np.float32) / 255.0
        before = np.array(layer.source[y0:y1, x0:x1])
        after = np.array(before)
        after[..., 3] = np.clip(before[..., 3] * (1.0 - weight) + 0.5, 0, 255).astype(np.uint8)
        if np.array_equal(before, after):
            return
        layer.source[y0:y1, x0:x1] = after
        self._commit_pixel_patch(layer.id, x0, y0, before, after, label="Delete")
        self.statusBar().showMessage("Cleared the selected pixels")

    # --------------------------------------------------------- effect masks

    def _selection_step_mask(self, layer: Layer, base: dict | None = None) -> dict | None:
        """A painted-mask dict from the current selection, registered under a
        fresh ``mask_id`` — or None if nothing is selected."""
        current = self._active_selection()
        if current is None:
            return None
        mask_id = uuid.uuid4().hex
        register_painted_mask(mask_id, sel.to_layer_mask(current, layer))
        return {**(base if base is not None else default_mask()), "shape": "painted", "mask_id": mask_id, "rev": 0}

    def _mask_for_new_step(self) -> dict | None:
        """The mask a freshly added effect should start with (None = neutral)."""
        layer = self._selected_layer_for_tools()
        if layer is None or not settings.get(NEW_EFFECTS_KEY):
            return None
        return self._selection_step_mask(layer)

    def _mask_step_from_selection(self) -> None:
        layer = self._selected_layer_for_tools()
        if layer is None or self._selected_index is None:
            return
        step = self._pipeline.steps[self._selected_index]
        mask = self._selection_step_mask(layer, dict(step.mask))
        if mask is None:
            return
        step.mask = mask
        self._set_history_label("Mask from Selection")
        self._on_selection_changed()  # rebuild the parameter panel with the new mask
        self._schedule_preview()
        self.statusBar().showMessage("Step masked by the selection")
