"""Canvas tools (Brush/Fill/Picker/Text), colors, and Paint Mask mode.

A mixin of :class:`ui.main_window.MainWindow` — split out of that file
verbatim (2026-10-04); it reads and writes the window's own state via
``self``.
"""

from __future__ import annotations

import functools
import math
import uuid

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QImage
from PySide6.QtWidgets import QColorDialog, QDialog, QMessageBox

from glitcher.canvas import (
    _layer_placement,
    add_layer,
    document_to_layer_point,
    find_layer,
    layer_scales,
    Layer,
    with_layer,
)
from glitcher.mask import get_painted_mask, register_painted_mask
from ui.icons import make_icon
from ui.image_qt import array_to_qimage
from ui.param_widgets import EmptyPanel
from ui.text_layer_dialog import layer_name_from_text, rasterize_text, TextLayerDialog
from ui.theme import get_theme_manager
from ui.tools import TOOL_SPECS, OverlayView, ToolContext
from ui.tools.brush import _qimage_alpha_to_array, interpolated_points, stamp_gradient_dabs
from ui.workers import ToolOpWorker

ALT_SAMPLES = {"brush", "eraser", "fill"}  # tools where Alt+click picks a color


class ToolsMixin:

    def _update_tool_hint(self) -> None:
        """Status-bar hint (plan 1.5) — a permanent widget that stretches over
        the whole left side, so it also shows the temporary `showMessage`
        text, before the hint: the status bar draws a message in the space left
        free by permanent widgets, which is none (every message was invisible).
        The message keeps its own timeout (the status bar clears it); one with
        none ("Downloading…", "Preview rendered") stays, beside the hint. The
        label is plain text: a message can carry a title from the network."""
        if not self._canvas_shown():  # welcome screen / explorer: nothing to pan or paint (D14)
            hint = ""
        elif self._painting_mask_step_index is not None:
            hint = "Paint Mask: drag to paint the mask · Esc (or the button) to stop"
        elif self._active_tool is not None:
            hint = self._active_tool.hint
        else:
            spec = self._tool_specs_by_action.get(self.tool_action_group.checkedAction())
            hint = spec.hint if spec is not None else ""
        message = self.statusBar().currentMessage()
        self._tool_hint_label.setText(f"{message}   —   {hint}" if message and hint else message or hint)

    # ------------------------------------------------------------- Stage 4:
    # canvas tools (Brush/Fill/Picker/Text) — dispatch, color, Tool Options.

    def _build_tool_actions(self) -> None:
        """Every tool action, generated from ``TOOL_SPECS`` (D61): an
        exclusive ``QActionGroup``, one checkable ``<name>_tool_action`` per
        spec (the keymap refers to them by that name), the first spec checked
        at startup. Called from ``_build_actions`` before ``_icon_actions`` is
        filled in with the other icons."""
        text_color = get_theme_manager().palette.text
        self.tool_action_group = QActionGroup(self)
        self.tool_action_group.setExclusive(True)
        self._icon_actions = {}
        self._tool_specs_by_action: dict[QAction, object] = {}
        for index, spec in enumerate(TOOL_SPECS):
            action = QAction(make_icon(spec.icon, text_color), spec.label, self)
            action.setCheckable(True)
            action.setChecked(index == 0)
            action.setStatusTip(spec.tip)
            action.setToolTip(spec.tip)
            self.tool_action_group.addAction(action)
            setattr(self, f"{spec.name}_tool_action", action)
            self._icon_actions[spec.icon] = action
            self._tool_specs_by_action[action] = spec
        self.tool_action_group.triggered.connect(self._on_tool_selected)

    def _tool_name_for_action(self, action: QAction) -> str | None:
        """The CanvasTool name behind ``action``; ``None`` for Pan/Move."""
        spec = self._tool_specs_by_action.get(action)
        return spec.name if spec is not None and spec.cls is not None else None

    def _on_tool_selected(self, action: QAction) -> None:
        """One handler for the whole exclusive tool group (connected to
        QActionGroup.triggered, which fires once per switch)."""
        ctx = self._make_tool_context()
        if action is not self.transform_tool_action:
            self._previous_tool_action = action  # where Enter/Esc on a transform go back to
        if self._active_tool is not None:
            self._active_tool.deactivate(ctx)
        self._preview.set_paint_preview(None)
        tool_name = self._tool_name_for_action(action)
        if tool_name is not None:
            self._active_tool = self._tools[tool_name]
            self._preview.set_tool_mode("paint")
            self._preview.set_paint_cursor(self._active_tool.cursor)
            self._preview.set_tool_overlay(self._paint_tool_overlay)
            self._preview.set_tool_key_handler(self._dispatch_tool_key)
            self._preview.set_tool_double_click_handler(self._dispatch_tool_double_click)
            self._active_tool.activate(ctx)
        else:
            self._active_tool = None
            self._preview.set_tool_overlay(None)
            self._preview.set_tool_key_handler(None)
            self._preview.set_tool_double_click_handler(None)
            self._preview.set_tool_mode("move" if action is self.move_tool_action else "pan")
        self._update_tool_options_panel()
        self._update_tool_hint()
        (self._tool_options_dock if self._active_tool is not None else self._parameters_dock).raise_()

    def _paint_tool_overlay(self, painter, zoom: float) -> None:
        if self._active_tool is None:
            return
        view = OverlayView(self._preview_scale(), zoom, get_theme_manager().palette)
        self._active_tool.paint_overlay(painter, view)

    def _dispatch_tool_key(self, key: int, modifiers) -> bool:
        """Offer a key press to the active tool first (``CanvasTool.key_press``);
        True if it consumed it."""
        if self._active_tool is None or self._painting_mask_step_index is not None:
            return False
        return bool(self._active_tool.key_press(self._make_tool_context(), key, modifiers))

    def _dispatch_tool_double_click(self, scene_pos) -> bool:
        if self._active_tool is None or self._painting_mask_step_index is not None:
            return False
        x, y = self._document_point_from_scene(scene_pos)
        return bool(self._active_tool.double_click(self._make_tool_context(), x, y))

    # ------------------------------------------------------ Free Transform

    def _on_free_transform(self) -> None:
        """Edit > Free Transform (Ctrl+T): start a transform session on the
        selected layer (the tool commits/cancels it, see ui/tools/transform.py)."""
        if self._selected_layer_for_tools() is None:
            self.statusBar().showMessage("Free Transform needs a layer — open an image first")
            return
        if self._active_tool is not self._tools["transform"]:
            self.transform_tool_action.trigger()

    def _tool_set_layer_props(self, layer_id: str, changes: dict) -> None:
        """Live layer change from a tool: no history entry (the session holds
        them back), Layers panel + outline follow, preview re-renders debounced."""
        if self._document is None:
            return
        self._document = with_layer(self._document, layer_id, **changes)
        self._set_history_label("Free Transform")
        self._layers_panel.update_transform(find_layer(self._document, layer_id))
        self._refresh_canvas_overlays()
        self._schedule_preview()

    def _tool_transform_session(self, active: bool) -> None:
        """While a tool holds an uncommitted edit, history pushes are held back
        (the same flag as a Move-tool drag); closing it renders once and
        records ONE history step for the whole session."""
        self._dragging_layer = active
        if not active:
            self._debounce.stop()
            self._render_preview()

    def _leave_tool(self) -> None:
        action = self._previous_tool_action or self.move_tool_action
        action.trigger()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        """Keys no focused widget wanted (Enter/arrows with focus outside the
        canvas) still reach the tool; the canvas offers them itself first."""
        if self._dispatch_tool_key(event.key(), event.modifiers()):
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_tool_hover(self, scene_pos) -> None:
        """Mouse moved over the canvas with a tool active: let it pick the
        cursor (handle cursors). Skipped mid-gesture."""
        tool = self._active_tool
        if tool is None or self._painting_mask_step_index is not None or self._preview._dragging_layer:
            return
        if scene_pos is None:
            self._preview.set_hover_cursor(None)
            return
        x, y = self._document_point_from_scene(scene_pos)
        self._preview.set_hover_cursor(tool.hover(self._make_tool_context(), x, y))

    def _update_tool_options_panel(self) -> None:
        while self._tool_options_host_layout.count():
            old = self._tool_options_host_layout.takeAt(0)
            widget = old.widget()
            if widget is not None:
                widget.hide()  # gone now, not one event-loop turn later
                widget.deleteLater()
        if self._active_tool is not None:
            widget = self._active_tool.options_widget()
            if widget is None:
                widget = EmptyPanel(f"{self._active_tool.label} has no options.")
        elif self.move_tool_action.isChecked():
            widget = EmptyPanel("Move: drag a layer on the canvas to reposition it.")
        else:
            widget = EmptyPanel("Pan: drag the canvas to look around, or scroll to zoom.")
        self._tool_options_host_layout.addWidget(widget)

    def _update_color_swatch(self) -> None:
        self._color_swatch.set_colors(self._foreground_color, self._background_color)

    def _on_pick_foreground_color(self) -> None:
        color = self._ask_color(self._foreground_color, "Foreground color")
        if color is not None:
            self._foreground_color = color
            self._update_color_swatch()

    def _on_pick_background_color(self) -> None:
        color = self._ask_color(self._background_color, "Background color")
        if color is not None:
            self._background_color = color
            self._update_color_swatch()

    def _ask_color(self, current: tuple[int, int, int], title: str) -> tuple[int, int, int] | None:
        picked = QColorDialog.getColor(QColor(*current), self, title)
        return (picked.red(), picked.green(), picked.blue()) if picked.isValid() else None

    def _swap_colors(self) -> None:
        self._foreground_color, self._background_color = self._background_color, self._foreground_color
        self._update_color_swatch()

    def _resize_brush(self, delta: float) -> None:
        tool = self._active_tool if self._active_tool in (self._tools["brush"], self._tools["eraser"]) else None
        if tool is None:
            return
        tool.size = max(1.0, min(500.0, tool.size + delta))
        self._update_tool_options_panel()
        self.statusBar().showMessage(f"{tool.label} size: {round(tool.size)}px")

    def _selected_layer_for_tools(self) -> Layer | None:
        if self._document is None or self._selected_layer_id is None:
            return None
        try:
            return find_layer(self._document, self._selected_layer_id)
        except KeyError:
            return None

    def _composited_pixel(self, x: float, y: float) -> tuple[int, int, int] | None:
        """Sample the last *rendered* (composited, effects included) preview
        array at document point ``(x, y)`` — what the Picker tool needs
        (plan 4.3: "preleva il colore dal composito renderizzato")."""
        if self._last_rendered_array is None:
            return None
        scale = self._preview_scale()
        xi, yi = round(x * scale), round(y * scale)
        h, w = self._last_rendered_array.shape[:2]
        if not (0 <= xi < w and 0 <= yi < h):
            return None
        pixel = self._last_rendered_array[yi, xi]
        return int(pixel[0]), int(pixel[1]), int(pixel[2])

    def _make_tool_context(self) -> ToolContext:
        label = self._active_tool.label if self._active_tool is not None else "Paint"
        return ToolContext(
            get_selected_layer=self._selected_layer_for_tools,
            current_color=lambda: self._foreground_color,
            set_current_color=self._set_foreground_color,
            # The entry's name is the tool that *started* the edit: a Fill
            # commits ~1.8 s later, maybe after the user switched tools.
            commit_patch=functools.partial(self._commit_pixel_patch, label=label),
            request_render=self._on_tool_request_render,
            composited_pixel=self._composited_pixel,
            request_text_layer=self._on_request_text_layer,
            status_message=lambda text: self.statusBar().showMessage(text),
            run_heavy=self._run_tool_heavy,
            modifiers=lambda: self._preview.event_modifiers,
            request_overlay_update=self._preview.request_overlay_update,
            screen_scale=lambda: self._preview_scale() * self._preview.zoom_level,
            zoom_at=self._tool_zoom_at,
            zoom_to_rect=self._tool_zoom_to_rect,
            set_layer_props=self._tool_set_layer_props,
            transform_session=self._tool_transform_session,
            leave_tool=self._leave_tool,
            document_size=lambda: None if self._document is None else (self._document.width, self._document.height),
            apply_selection=self._apply_selection,
            selection_mask=self._selection_mask,
        )

    def _tool_zoom_at(self, x: float, y: float, factor: float) -> None:
        scale = self._preview_scale()
        self._preview.zoom_at(QPointF(x * scale, y * scale), factor)

    def _tool_zoom_to_rect(self, x0: float, y0: float, x1: float, y1: float) -> None:
        scale = self._preview_scale()
        self._preview.zoom_to_rect(QRectF(QPointF(x0 * scale, y0 * scale), QPointF(x1 * scale, y1 * scale)))

    def _set_foreground_color(self, color: tuple[int, int, int]) -> None:
        self._foreground_color = color
        self._update_color_swatch()

    def _on_tool_request_render(self) -> None:
        """A paint tool needs its wet-stroke preview redrawn (Stage 4) —
        goes through PreviewLabel's overlay system (Stage 1's mechanism),
        not a real document re-render (nothing has touched the layer yet)."""
        layer = self._selected_layer_for_tools()
        image = self._active_tool.preview_image() if self._active_tool is not None else None
        if image is None or layer is None:
            self._preview.set_paint_preview(None)
            return
        scale = self._preview_scale()
        x, y, w, h = _layer_placement(layer, scale)
        self._preview.set_paint_preview(image, QRectF(x, y, w, h))

    def _document_point_from_scene(self, scene_pos) -> tuple[float, float]:
        scale = self._preview_scale()
        return scene_pos.x() / scale, scene_pos.y() / scale

    def _on_tool_pressed(self, scene_pos) -> None:
        x, y = self._document_point_from_scene(scene_pos)
        if self._painting_mask_step_index is not None:
            self._mask_paint_press(x, y)
            return
        if self._active_tool is None:
            return
        # Photoshop: Alt+click with a painting tool samples the color under
        # the cursor instead of painting.
        if self._active_tool.name in ALT_SAMPLES and self._preview.event_modifiers & Qt.AltModifier:
            color = self._composited_pixel(x, y)
            if color is not None:
                self._set_foreground_color(color)
                self.statusBar().showMessage(f"Sampled color rgb{color}")
            return
        self._active_tool.press(self._make_tool_context(), x, y)

    def _on_tool_moved(self, scene_pos) -> None:
        x, y = self._document_point_from_scene(scene_pos)
        if self._painting_mask_step_index is not None:
            self._mask_paint_move(x, y)
            return
        if self._active_tool is None:
            return
        self._active_tool.move(self._make_tool_context(), x, y)

    def _on_tool_released(self, scene_pos) -> None:
        x, y = self._document_point_from_scene(scene_pos)
        if self._painting_mask_step_index is not None:
            self._mask_paint_release(x, y)
            return
        if self._active_tool is None:
            return
        self._active_tool.release(self._make_tool_context(), x, y)
        self._preview.set_paint_preview(None)

    def _run_tool_heavy(self, compute, apply) -> None:
        """A tool's operation might be slow on a large image (plan 4.5 —
        Fill's flood-fill/whole-layer fill, measured up to ~1.8s on
        img_test/panorama.png) — run `compute()` on a `ToolOpWorker` and
        call `apply(result)` back here on the GUI thread once it's done.
        Dropped (not queued) if one is already running: a second click
        while the first fill is still computing shouldn't pile up."""
        if self._tool_worker is not None:
            return
        self._set_busy(True)
        self.statusBar().showMessage("Working…")
        worker = ToolOpWorker(compute, self)
        worker.succeeded.connect(lambda result: self._on_tool_heavy_done(apply, result))
        worker.failed.connect(self._on_tool_heavy_failed)
        self._tool_worker = worker
        worker.start()

    def _on_tool_heavy_done(self, apply, result) -> None:
        self._tool_worker = None
        self._set_busy(False)
        apply(result)
        self.statusBar().showMessage("Done")

    def _on_tool_heavy_failed(self, message: str) -> None:
        self._tool_worker = None
        self._set_busy(False)
        QMessageBox.critical(self, "Tool failed", message)

    def _on_new_empty_layer(self) -> None:
        if self._document is None:
            QMessageBox.information(self, "No image", "Open an image first.")
            return
        empty = np.zeros((self._document.height, self._document.width, 4), dtype=np.uint8)
        layer = Layer(source=empty, name="Empty Layer")
        self._document = add_layer(self._document, layer)
        self._adopt_layer(layer)
        self.statusBar().showMessage("Added an empty layer")
        self._set_history_label("New Layer")
        self._render_preview()

    def _on_request_text_layer(self, x: float, y: float) -> None:
        if self._document is None:
            QMessageBox.information(self, "No image", "Open an image first.")
            return
        dialog = TextLayerDialog(parent=self)
        if dialog.exec() != QDialog.Accepted:
            return
        spec = dialog.spec()
        if not spec["text"].strip():
            return
        pixels = rasterize_text(spec)
        h, w = pixels.shape[:2]
        layer = Layer(
            source=pixels,
            name=layer_name_from_text(spec["text"]),
            x=round(x - w / 2),
            y=round(y - h / 2),
            text_spec=spec,
        )
        self._document = add_layer(self._document, layer)
        self._adopt_layer(layer)
        self.statusBar().showMessage(f"Added text layer '{layer.name}'")
        self._set_history_label("Add Text")
        self._render_preview()

    def _on_edit_text_layer(self, layer_id: str) -> None:
        if self._document is None:
            return
        try:
            layer = find_layer(self._document, layer_id)
        except KeyError:
            return
        dialog = TextLayerDialog(spec=layer.text_spec, parent=self)
        if dialog.exec() != QDialog.Accepted:
            return
        spec = dialog.spec()
        if not spec["text"].strip():
            return
        pixels = rasterize_text(spec)
        self._layer_sources[layer_id] = pixels
        self._document = with_layer(
            self._document, layer_id, source=pixels, name=layer_name_from_text(spec["text"]), text_spec=spec
        )
        self._refresh_layers_panel()
        self.statusBar().showMessage(f"Updated text layer '{layer_name_from_text(spec['text'])}'")
        self._set_history_label("Edit Text")
        self._render_preview()

    # ------------------------------------------------------- Stage 5: Paint Mask
    # Painting a step's mask by hand, reusing the Brush's stamping engine
    # (ui/tools/brush.py's interpolated_points/stamp_gradient_dabs) but
    # targeting a grayscale raster tied to a mask_id (glitcher/mask.py's
    # painted-mask registry) instead of a layer's color pixels — different
    # enough a target (per-step, not per-layer; single-channel, not RGBA)
    # that it doesn't fit the CanvasTool/ToolContext shape, so it's driven
    # directly from MainWindow rather than forced into that abstraction.

    def _on_paint_mask_toggled(self, checked: bool) -> None:
        if checked:
            self._enter_paint_mask_mode()
        else:
            self._exit_paint_mask_mode()

    def _enter_paint_mask_mode(self) -> None:
        if self._selected_index is None or self._document is None:
            return
        layer = self._selected_layer_for_tools()
        if layer is None:
            return
        step = self._pipeline.steps[self._selected_index]
        mask = dict(step.mask)
        if mask.get("shape") != "painted" or not mask.get("mask_id"):
            mask["mask_id"] = mask.get("mask_id") or uuid.uuid4().hex
            mask["shape"] = "painted"
            mask["rev"] = 0
            step.mask = mask
        mask_id = step.mask["mask_id"]
        if get_painted_mask(mask_id) is None:
            h, w = layer.source.shape[:2]
            register_painted_mask(mask_id, np.zeros((h, w), dtype=np.uint8))
        self._painting_mask_step_index = self._selected_index
        self._preview.set_tool_mode("paint")
        self._preview.set_paint_cursor(Qt.CrossCursor)
        self.statusBar().showMessage("Paint Mask: drag to paint · Esc (or the button) to stop")
        self._refresh_canvas_overlays()
        self._update_mask_paint_overlay(layer)
        self._schedule_preview()

    def _exit_paint_mask_mode(self) -> None:
        if self._painting_mask_step_index is None:
            return
        self._painting_mask_step_index = None
        self._mask_paint_buffer = None
        self._mask_paint_last_point = None
        self._preview.set_paint_preview(None)
        if self._paint_mask_button is not None:
            self._paint_mask_button.setChecked(False)
        if self._active_tool is not None:
            self._preview.set_tool_mode("paint")
            self._preview.set_paint_cursor(self._active_tool.cursor)
        else:
            self._preview.set_tool_mode("move" if self.move_tool_action.isChecked() else "pan")
        self._update_tool_hint()

    def _mask_paint_press(self, x: float, y: float) -> None:
        layer = self._selected_layer_for_tools()
        if layer is None:
            return
        h, w = layer.source.shape[:2]
        self._mask_paint_buffer = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        self._mask_paint_buffer.fill(Qt.transparent)
        self._mask_paint_last_point = None
        self._mask_paint_stamp(layer, x, y)

    def _mask_paint_move(self, x: float, y: float) -> None:
        if self._mask_paint_buffer is None:
            return
        layer = self._selected_layer_for_tools()
        if layer is None:
            return
        self._mask_paint_stamp(layer, x, y)

    def _mask_paint_release(self, x: float, y: float) -> None:
        buffer, step_index = self._mask_paint_buffer, self._painting_mask_step_index
        self._mask_paint_buffer = None
        self._mask_paint_last_point = None
        if buffer is None or step_index is None:
            return
        layer = self._selected_layer_for_tools()
        if layer is None or step_index >= len(self._pipeline.steps):
            return
        step = self._pipeline.steps[step_index]
        mask_id = step.mask.get("mask_id")
        if not mask_id:
            return
        h, w = layer.source.shape[:2]
        coverage = _qimage_alpha_to_array(buffer)
        existing = get_painted_mask(mask_id)
        if existing is None:
            existing = np.zeros((h, w), dtype=np.uint8)
        register_painted_mask(mask_id, np.maximum(existing, coverage))
        new_mask = dict(step.mask)
        new_mask["rev"] = int(new_mask.get("rev", 0)) + 1  # busts _layer_cache_key (D36)
        step.mask = new_mask
        self._update_mask_paint_overlay(layer)
        self._set_history_label("Paint Mask")
        self._render_preview()

    def _mask_paint_stamp(self, layer: Layer, x: float, y: float) -> None:
        brush = self._tools["brush"]
        lx, ly = document_to_layer_point(layer, x, y)
        radius = max(0.5, (brush.size / max(math.sqrt(math.prod(layer_scales(layer))), 1e-6)) / 2)
        points = interpolated_points(self._mask_paint_last_point, (lx, ly), radius)
        alpha = round(255 * max(0.0, min(1.0, brush.opacity)))
        stamp_gradient_dabs(self._mask_paint_buffer, points, radius, (255, 255, 255), alpha, brush.hardness)
        self._mask_paint_last_point = (lx, ly)
        self._update_mask_paint_overlay(layer)

    def _update_mask_paint_overlay(self, layer: Layer) -> None:
        """Quick-mask red overlay (plan Stage 5: "convenzione quick-mask") —
        the accumulated painted mask plus whatever the current in-progress
        stroke adds, at 50% opacity where the mask is "on"."""
        if self._painting_mask_step_index is None:
            return
        step = self._pipeline.steps[self._painting_mask_step_index]
        mask_id = step.mask.get("mask_id")
        h, w = layer.source.shape[:2]
        existing = get_painted_mask(mask_id) if mask_id else None
        if existing is None:
            existing = np.zeros((h, w), dtype=np.uint8)
        live = _qimage_alpha_to_array(self._mask_paint_buffer) if self._mask_paint_buffer is not None else 0
        combined = np.maximum(existing, live) if isinstance(live, np.ndarray) else existing
        rgba = np.zeros((h, w, 4), dtype=np.uint8)
        rgba[..., 0] = 255
        rgba[..., 3] = (combined.astype(np.float32) * 0.5).astype(np.uint8)
        scale = self._preview_scale()
        lx, ly, lw, lh = _layer_placement(layer, scale)
        self._preview.set_paint_preview(array_to_qimage(rgba), QRectF(lx, ly, lw, lh))
