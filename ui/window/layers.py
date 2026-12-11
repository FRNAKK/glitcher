"""The layer stack: selection, layer panel handlers, canvas overlays, layer commands.

A mixin of :class:`ui.main_window.MainWindow` — split out of that file
verbatim (2026-10-04); it reads and writes the window's own state via
``self``.
"""

from __future__ import annotations

import html

from PySide6.QtCore import QRectF, Qt
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox, QProgressDialog

from glitcher import snapshot_document
from glitcher.canvas import (
    _layer_placement,
    Document,
    document_bounds,
    duplicate_layer,
    find_layer,
    flatten,
    flip_layer,
    Layer,
    layer_at,
    merge_down,
    move_layer,
    remove_layer,
    with_canvas_size,
    with_layer,
)
from glitcher.mask import mask_overlay_geometry
from ui import settings
from ui.image_io import downscale_for_preview
from ui.param_widgets import EmptyPanel
from ui.workers import DocumentOpWorker
from ui.window.constants import EMPTY_PANEL_TEXT, IMAGE_FILTER, THUMB_MAX_SIDE

# Field names in a `mask_overlay_geometry()` dict that are lengths in
# document pixels — scaled to scene coordinates before reaching PreviewLabel.
# ("shape"/"invert" pass through unscaled; "nx"/"ny" are already unit-length
# direction components, not lengths.)
_MASK_GEOMETRY_LENGTH_FIELDS = (
    "cx", "cy", "half_w_mid", "half_h_mid", "half_w_outer", "half_h_outer",
    "r_mid", "r_outer", "offset",
)


def _scale_mask_geometry(geometry: dict, scale: float) -> dict:
    return {
        key: (value * scale if key in _MASK_GEOMETRY_LENGTH_FIELDS else value)
        for key, value in geometry.items()
    }



class LayersMixin:

    def _select_layer(self, layer_id: str | None) -> None:
        transform = self._tools.get("transform")
        if transform is not None and transform.active and layer_id != transform.layer_id:
            self._leave_tool()  # a transform belongs to one layer: commit it first
        self._selected_layer_id = layer_id
        self._sync_preview_caches()
        self._selected_index = None
        self._refresh_steps()
        self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
        self._refresh_layers_panel()

    def _sync_preview_caches(self) -> None:
        """`_preview_source`/`_thumb_source` track the *selected* layer's own
        image (used by the custom effect editor, Surprise me, and Keep as
        Custom Effect — all scoped to that layer's pipeline). The composited
        canvas preview itself renders straight from `self._document` at
        `_preview_scale()`, not from these."""
        source = self._source
        if source is None:
            self._preview_source = None
            self._thumb_source = None
            self._preview_caches_key = None
            return
        # Two downscales cost ~68 ms on a 24 MP layer (Fatti #40) and every undo, redo and layer
        # click lands here: skip them while the array and the setting are the same. The key holds
        # the array itself (`is`, no id reuse); in-place pixel writes clear it (_layer_pixels_changed).
        max_side = settings.get("editing/preview_max_side")
        key = self._preview_caches_key
        if key is not None and key[0] is source and key[1] == max_side:
            return
        self._preview_source = downscale_for_preview(source, max_side)
        self._thumb_source = downscale_for_preview(source, THUMB_MAX_SIDE)
        self._preview_caches_key = (source, max_side)

    def _thumb_dpr(self) -> float:
        """Read on the GUI thread; the workers only ever get the resulting pixel count."""
        return max(1.0, self.devicePixelRatioF())

    def _refresh_layers_panel(self) -> None:
        layers = self._document.layers if self._document is not None else []
        self._layers_panel.set_layers(layers, self._selected_layer_id, thumbnails=self._layer_thumbnails)
        self._sync_central_stack(bool(layers))
        self._update_layer_actions()
        self._refresh_canvas_overlays()
        self._update_doc_info()

    def _update_doc_info(self) -> None:
        doc = self._document
        layers = doc.layers if doc is not None else []
        selected = next((l for l in layers if l.id == self._selected_layer_id), None)
        credit = (selected.credit if selected and selected.credit else
                  next((l.credit for l in layers if l.credit), None))
        self._credit_label.setText(credit or "")
        self._credit_label.setToolTip(f"<span>{html.escape(credit)}</span>" if credit else "")  # escaped rich text: never parsed as the network's HTML
        if doc is None or not doc.layers:
            self._doc_info_label.setText("")
            return
        count = len(doc.layers)
        self._doc_info_label.setText(f"{doc.width} × {doc.height} px  ·  {count} layer{'s' if count != 1 else ''}")

    def _on_cursor_moved(self, scene_pos) -> None:
        if scene_pos is None or self._document is None:
            self._cursor_label.setText("")
            return
        x, y = self._document_point_from_scene(scene_pos)
        inside = 0 <= x < self._document.width and 0 <= y < self._document.height
        self._cursor_label.setText(f"{int(x)}, {int(y)} px" if inside else "")

    def _update_layer_actions(self) -> None:
        layers = self._document.layers if self._document is not None else []
        index = next((i for i, l in enumerate(layers) if l.id == self._selected_layer_id), None)
        for action in (self.duplicate_layer_action, self.flip_h_action, self.flip_v_action):
            action.setEnabled(index is not None)
        self.merge_down_action.setEnabled(index is not None and index > 0)
        self.flatten_action.setEnabled(len(layers) > 1)
        # D14: no layer, no effect to add — off on the welcome screen as under the explorer
        can_add = index is not None and not self._busy
        self._add_button.setEnabled(can_add)
        self.add_effect_action.setEnabled(can_add)
        self._add_button.setToolTip("" if index is not None else "Open an image first, then add effects to it")

    def _preview_scale(self) -> float:
        if self._document is None:
            return 1.0
        longest = max(self._document.width, self._document.height, 1)
        return min(1.0, settings.get("editing/preview_max_side") / longest)

    # ------------------------------------------------------ canvas overlays
    # Stage 1 of the pro-UI-tools plan: everything the artist needs to see
    # at a glance — selected layer, the mask of the selected step, cursor
    # feedback. Geometry is computed in document pixels then scaled to scene
    # coordinates here, once, so `PreviewLabel` stays document-agnostic.

    def _refresh_canvas_overlays(self) -> None:
        scale = self._preview_scale()
        layer = None
        if self._document is not None and self._selected_layer_id is not None:
            try:
                layer = find_layer(self._document, self._selected_layer_id)
            except KeyError:
                layer = None
        if layer is None:
            self._preview.set_layer_outline(None)
            self._preview.set_selected_layer_name(None)
        else:
            x, y, w, h = _layer_placement(layer, scale)
            self._preview.set_layer_outline(QRectF(x, y, w, h))
            self._preview.set_selected_layer_name(layer.name)

        mask_values = None
        if self._selected_index is not None and 0 <= self._selected_index < len(self._pipeline.steps):
            mask_values = self._pipeline.steps[self._selected_index].mask
        geometry = None
        if mask_values is not None and self._document is not None:
            geometry = mask_overlay_geometry(mask_values, self._document.width, self._document.height)
            if geometry is not None:
                geometry = _scale_mask_geometry(geometry, scale)
        self._preview.set_mask_overlay(geometry)

    def _on_layer_hovered(self, scene_pos) -> None:
        """Move-tool hover feedback (Stage 1.3) — dashes the layer under the
        cursor, skipping the one already selected (it has its own solid
        outline already)."""
        if self._document is None or scene_pos is None:
            self._preview.set_hover_outline(None)
            return
        scale = self._preview_scale()
        hit = layer_at(self._document, round(scene_pos.x() / scale), round(scene_pos.y() / scale))
        if hit is None or hit.id == self._selected_layer_id:
            self._preview.set_hover_outline(None)
            return
        x, y, w, h = _layer_placement(hit, scale)
        self._preview.set_hover_outline(QRectF(x, y, w, h))

    def _on_show_guides_toggled(self, checked: bool) -> None:
        self._preview.set_overlays_visible(checked)

    # ---------------------------------------------------------------- canvas

    def _on_canvas_size(self) -> None:
        if self._document is None:
            QMessageBox.information(self, "No document", "Open an image or add a layer first.")
            return
        width, ok = QInputDialog.getInt(
            self, "Canvas Size", "Width:", self._document.width, 1, 100_000
        )
        if not ok:
            return
        height, ok = QInputDialog.getInt(
            self, "Canvas Size", "Height:", self._document.height, 1, 100_000
        )
        if not ok:
            return
        self._document = with_canvas_size(self._document, width, height)
        self._set_history_label("Canvas Size")
        self._refresh_layers_panel()
        self.statusBar().showMessage(f"Canvas resized to {width}×{height}")
        self._schedule_preview()

    def _on_fit_canvas_to_layers(self) -> None:
        if self._document is None or not self._document.layers:
            QMessageBox.information(self, "No layers", "Add at least one layer first.")
            return
        x0, y0, x1, y1 = document_bounds(self._document)
        width, height = x1 - x0, y1 - y0
        # Shift every layer so the union of their bounds starts at (0, 0).
        if x0 or y0:
            for layer in self._document.layers:
                self._document = with_layer(self._document, layer.id, x=layer.x - x0, y=layer.y - y0)
        self._document = with_canvas_size(self._document, width, height)
        self._set_history_label("Fit Canvas to Layers")
        self._refresh_layers_panel()
        self.statusBar().showMessage(f"Canvas fit to layers: {width}×{height}")
        self._schedule_preview()

    # -------------------------------------------------------------- layers

    def _on_layer_add_requested(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Add layer(s)", "", IMAGE_FILTER)
        for path in files:
            self._import_layer(path)

    def _on_layer_selected(self, layer_id: str) -> None:
        if layer_id and layer_id != self._selected_layer_id:
            self._select_layer(layer_id)

    def _on_layer_remove_requested(self, layer_id: str) -> None:
        if self._document is None:
            return
        self._document = remove_layer(self._document, layer_id)
        self._set_history_label("Remove Layer")
        if self._selected_layer_id == layer_id:
            remaining = self._document.layers
            self._select_layer(remaining[-1].id if remaining else None)
        else:
            self._refresh_layers_panel()
        self._schedule_preview()

    def _on_layer_move_requested(self, layer_id: str, delta: int) -> None:
        if self._document is None:
            return
        index = next((i for i, l in enumerate(self._document.layers) if l.id == layer_id), None)
        if index is None:
            return
        self._document = move_layer(self._document, layer_id, index + delta)
        self._set_history_label("Arrange Layer")
        self._refresh_layers_panel()
        self._schedule_preview()

    def _on_layer_renamed(self, layer_id: str, name: str) -> None:
        if self._document is None:
            return
        self._document = with_layer(self._document, layer_id, name=name)
        self._set_history_label("Rename Layer")
        self._capture_history()  # no render follows a rename
        self._refresh_layers_panel()

    def _on_layer_visibility_toggled(self, layer_id: str, visible: bool) -> None:
        if self._document is None:
            return
        self._document = with_layer(self._document, layer_id, visible=visible)
        self._set_history_label("Show Layer" if visible else "Hide Layer")
        self._schedule_preview()

    def _on_layer_property_changed(self, layer_id: str, changes: dict) -> None:
        if self._document is None:
            return
        before = next((l for l in self._document.layers if l.id == layer_id), None)
        changed = {k for k, v in changes.items() if before is None or getattr(before, k) != v}
        self._document = with_layer(self._document, layer_id, **changes)
        # the panel always sends every field, so label by what actually changed
        self._set_history_label(
            "Layer Opacity" if changed == {"opacity"}
            else "Layer Blend Mode" if changed == {"blend_mode"}
            else "Layer Transform" if changed and changed <= {"scale", "scale_y", "rotation"}
            else "Edit Layer"
        )
        self._schedule_preview()

    # ------------------------------------------------------- layer commands

    def _adopt_layer(self, layer: Layer, source_of: str | None = None) -> None:
        """Register a newly created layer's pixels (and inherit the file path
        it came from, for Save Project) and select it."""
        self._layer_sources[layer.id] = layer.source
        if source_of is not None and source_of in self._layer_paths:
            self._layer_paths[layer.id] = self._layer_paths[source_of]
        self._select_layer(layer.id)

    def _on_duplicate_layer(self) -> None:
        if self._document is None or self._selected_layer_id is None:
            return
        original_id = self._selected_layer_id
        self._document, layer = duplicate_layer(self._document, original_id)
        self._adopt_layer(layer, source_of=original_id)
        self.statusBar().showMessage(f"Duplicated layer '{layer.name}'")
        self._set_history_label("Duplicate Layer")
        self._render_preview()

    def _on_flip_layer(self, horizontal: bool) -> None:
        if self._document is None or self._selected_layer_id is None:
            return
        original_id = self._selected_layer_id
        self._document, layer = flip_layer(self._document, original_id, horizontal)
        self._adopt_layer(layer, source_of=original_id)
        self._set_history_label("Flip Layer")
        self.statusBar().showMessage(
            f"Flipped layer {'horizontally' if horizontal else 'vertically'}"
        )
        self._render_preview()

    def _on_merge_down(self) -> None:
        if self._document is None or self._selected_layer_id is None:
            return
        index = next(
            (i for i, l in enumerate(self._document.layers) if l.id == self._selected_layer_id), None
        )
        if index is None:
            return
        if index == 0:
            QMessageBox.information(
                self, "Merge Down", "The bottom layer has nothing below it to merge into."
            )
            return
        layer_id = self._selected_layer_id
        self._run_document_op(
            "Merging layers…", lambda doc: merge_down(doc, layer_id), "Merged down"
        )

    def _on_flatten(self) -> None:
        if self._document is None or not self._document.layers:
            return
        if len(self._document.layers) > 1 and not self._confirm_flatten():
            return
        self._run_document_op("Flattening image…", flatten, "Flattened image")

    def _confirm_flatten(self) -> bool:
        answer = QMessageBox.question(
            self,
            "Flatten Image",
            "Flatten every layer into one? The individual layers and their effect "
            "pipelines are baked into the pixels (undo still works).",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        return answer == QMessageBox.Yes

    def _run_document_op(self, label: str, op, done_message: str) -> None:
        """Render-heavy document edits (merge/flatten) on a worker thread,
        with the same busy dialog Save/Batch use."""
        document = snapshot_document(self._document)
        self._set_busy(True)
        dialog = QProgressDialog(label, "", 0, 0, self)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setCancelButton(None)
        self._progress_dialog = dialog

        worker = DocumentOpWorker(lambda: op(document), self)
        worker.succeeded.connect(lambda doc, layer: self._on_document_op_done(doc, layer, done_message))
        worker.failed.connect(self._on_document_op_failed)
        self._active_worker = worker
        dialog.show()
        worker.start()

    def _on_document_op_done(self, document: Document, layer: Layer, message: str) -> None:
        self._finish_busy()
        self._document = document
        self._adopt_layer(layer)
        self._set_history_label(message)
        self.statusBar().showMessage(message)
        self._render_preview()

    def _on_document_op_failed(self, message: str) -> None:
        self._finish_busy()
        QMessageBox.critical(self, "Layer command failed", message)

    # ---------------------------------------------------- move-tool dragging

    def _on_layer_drag_started(self, scene_pos) -> None:
        if self._document is None:
            return
        scale = self._preview_scale()
        hit = layer_at(self._document, round(scene_pos.x() / scale), round(scene_pos.y() / scale))
        if hit is None:
            return
        if hit.id != self._selected_layer_id:
            self._select_layer(hit.id)
        self._dragging_layer = True
        self._drag_layer_id = hit.id
        self._drag_origin_scene = scene_pos
        self._drag_origin_xy = (hit.x, hit.y)

    def _on_layer_drag_moved(self, scene_pos) -> None:
        if not self._dragging_layer or self._drag_layer_id is None or self._document is None:
            return
        scale = self._preview_scale()
        dx = (scene_pos.x() - self._drag_origin_scene.x()) / scale
        dy = (scene_pos.y() - self._drag_origin_scene.y()) / scale
        new_x = round(self._drag_origin_xy[0] + dx)
        new_y = round(self._drag_origin_xy[1] + dy)
        self._document = with_layer(self._document, self._drag_layer_id, x=new_x, y=new_y)
        # Outline + coordinate badge track the drag in real time — cheap
        # bounding-box math, no need to wait for the debounced render.
        layer = find_layer(self._document, self._drag_layer_id)
        x, y, w, h = _layer_placement(layer, scale)
        self._preview.set_layer_outline(QRectF(x, y, w, h))
        self._preview.set_drag_badge(f"x: {new_x}, y: {new_y}", scene_pos)
        self._schedule_preview()

    def _on_layer_drag_ended(self) -> None:
        if not self._dragging_layer:
            return
        self._dragging_layer = False
        self._drag_layer_id = None
        self._preview.set_drag_badge(None)
        self._debounce.stop()
        self._set_history_label("Move Layer")
        self._render_preview()  # one history entry for the whole drag, now that _dragging_layer is clear

    def _cancel_layer_drag(self) -> bool:
        """Undo/redo/jump/Open while the mouse is still down: put the layer
        back and end the drag (the rest of the gesture's events find no
        drag and do nothing). True if a drag was cancelled."""
        layer_id = self._drag_layer_id
        if layer_id is None:
            return False
        self._dragging_layer = False
        self._drag_layer_id = None
        self._preview.set_drag_badge(None)
        self._debounce.stop()
        if self._document is not None and any(layer.id == layer_id for layer in self._document.layers):
            x, y = self._drag_origin_xy
            self._document = with_layer(self._document, layer_id, x=x, y=y)
        self._render_preview()  # back where it was: dedup records nothing
        return True
