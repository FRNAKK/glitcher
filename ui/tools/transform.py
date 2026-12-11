"""Free Transform (Ctrl+T): move / scale / rotate the selected layer with a box.

Entered from Edit > Free Transform (no toolbar button).  The whole session is
one history step: while it lasts nothing is pushed (``ctx.transform_session``),
Enter / double-click / switching tool commits it, Esc restores the layer as it
was.  The geometry lives in ``transform_math`` (pure, tested); this file is the
gesture state machine, the overlay and the Tool Options panel.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen, QPolygonF
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from ui.icons import IconButton
from ui.tools.base import CanvasTool, OverlayView, ToolContext
from ui.tools.transform_math import (
    CORNERS,
    Box,
    box_from_layer,
    hit_handle,
    layer_changes,
    near_corner,
    resize,
    rotate,
)
from ui.value_slider import ValueSlider

HANDLE_HIT_PX = 9.0
ROTATE_ZONE_PX = 24.0
HANDLE_SIZE_PX = 9.0
ARROW_STEP = 1
ARROW_STEP_BIG = 10
_SIZE_CURSORS = (Qt.SizeHorCursor, Qt.SizeBDiagCursor, Qt.SizeVerCursor, Qt.SizeFDiagCursor)  # 0,45,90,135 deg


class TransformTool(CanvasTool):
    name = "transform"
    label = "Free Transform"
    icon = "transform"
    cursor = Qt.ArrowCursor
    hint = ("Free Transform: drag a handle to scale (Shift = free, Alt = from center) · drag outside a corner to "
            "rotate (Shift = 15° steps) · drag inside to move · arrows nudge · Enter commits · Esc cancels")

    def __init__(self) -> None:
        self._layer_id: str | None = None
        self._orig: dict | None = None  # the layer's fields to restore on Esc
        self._box: Box | None = None
        self._gesture: dict | None = None
        self._ctx: ToolContext | None = None
        self._opts: dict[str, ValueSlider] = {}
        self._lock_button: IconButton | None = None

    # --------------------------------------------------------- session

    @property
    def active(self) -> bool:
        return self._box is not None

    @property
    def layer_id(self) -> str | None:
        return self._layer_id

    def activate(self, ctx: ToolContext) -> None:
        layer = ctx.get_selected_layer()
        if layer is None:
            ctx.status_message("Free Transform needs a layer — open an image first")
            return
        self._ctx = ctx
        self._layer_id = layer.id
        self._orig = {
            "x": layer.x, "y": layer.y, "scale": layer.scale, "scale_y": layer.scale_y, "rotation": layer.rotation,
        }
        self._box = box_from_layer(layer)
        self._gesture = None
        ctx.transform_session(True)
        ctx.request_overlay_update()

    def deactivate(self, ctx: ToolContext) -> None:
        self._finish(ctx, keep=True)

    def _finish(self, ctx: ToolContext, keep: bool) -> None:
        """Close the session: keep the changes (one history step) or restore."""
        if self._box is None:
            return
        if not keep and self._orig is not None and self._layer_id is not None:
            ctx.set_layer_props(self._layer_id, dict(self._orig))
        self._box = self._gesture = self._orig = self._layer_id = None
        self._opts = {}
        self._lock_button = None
        ctx.transform_session(False)
        ctx.request_overlay_update()

    def _apply(self, ctx: ToolContext, box: Box) -> None:
        self._box = box
        ctx.set_layer_props(self._layer_id, layer_changes(box))
        self._sync_options()
        ctx.request_overlay_update()

    # -------------------------------------------------------- gestures

    def press(self, ctx: ToolContext, x: float, y: float) -> None:
        box = self._box
        if box is None:
            return
        scale = ctx.screen_scale()
        handle = hit_handle(box, x, y, scale, HANDLE_HIT_PX)
        if handle is not None:
            kind = "resize"
        elif box.contains(x, y):
            kind = "move"
        elif near_corner(box, x, y, scale, ROTATE_ZONE_PX):
            kind = "rotate"
        else:
            return
        self._gesture = {"kind": kind, "handle": handle, "box": box, "press": (x, y)}

    def move(self, ctx: ToolContext, x: float, y: float) -> None:
        g = self._gesture
        if g is None:
            return
        start, mods = g["box"], ctx.modifiers()
        shift, alt = bool(mods & Qt.ShiftModifier), bool(mods & Qt.AltModifier)
        if g["kind"] == "move":
            dx, dy = x - g["press"][0], y - g["press"][1]
            box = Box(start.cx + dx, start.cy + dy, start.sx, start.sy, start.rot, start.w0, start.h0)
        elif g["kind"] == "resize":
            box = resize(start, g["handle"], (x, y), proportional=not shift, from_center=alt)
        else:
            box = rotate(start, g["press"], (x, y), snap=shift)
        self._apply(ctx, box)

    def release(self, ctx: ToolContext, x: float, y: float) -> None:
        self._gesture = None

    def double_click(self, ctx: ToolContext, x: float, y: float) -> bool:
        if self._box is None:
            return False
        self.commit(ctx)
        return True

    def commit(self, ctx: ToolContext) -> None:
        self._finish(ctx, keep=True)
        ctx.leave_tool()

    def cancel(self, ctx: ToolContext) -> None:
        self._finish(ctx, keep=False)
        ctx.leave_tool()

    def key_press(self, ctx: ToolContext, key: int, modifiers: Qt.KeyboardModifier) -> bool:
        if self._box is None:
            return False
        if key in (Qt.Key_Return, Qt.Key_Enter):
            self.commit(ctx)
            return True
        if key == Qt.Key_Escape:
            self.cancel(ctx)
            return True
        step = ARROW_STEP_BIG if modifiers & Qt.ShiftModifier else ARROW_STEP
        delta = {Qt.Key_Left: (-step, 0), Qt.Key_Right: (step, 0), Qt.Key_Up: (0, -step), Qt.Key_Down: (0, step)}.get(key)
        if delta is None:
            return False
        b = self._box
        self._apply(ctx, Box(b.cx + delta[0], b.cy + delta[1], b.sx, b.sy, b.rot, b.w0, b.h0))
        return True

    def hover(self, ctx: ToolContext, x: float, y: float):
        box = self._box
        if box is None:
            return None
        handle = hit_handle(box, x, y, ctx.screen_scale(), HANDLE_HIT_PX)
        if handle is not None:
            hx, hy = box.handle_doc(handle)
            angle = math.degrees(math.atan2(-(hy - box.cy), hx - box.cx)) % 180
            return _SIZE_CURSORS[round(angle / 45) % 4]
        if box.contains(x, y):
            return Qt.SizeAllCursor
        if near_corner(box, x, y, ctx.screen_scale(), ROTATE_ZONE_PX):
            return Qt.OpenHandCursor  # ponytail: a drawn curved-arrow cursor if this reads badly
        return None

    # --------------------------------------------------------- overlay

    def paint_overlay(self, painter, view: OverlayView) -> None:
        box = self._box
        if box is None:
            return
        accent, bg = QColor(view.palette.accent), QColor(view.palette.bg)
        pen = QPen(accent, 1.5)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPolygon(QPolygonF([view.doc_to_scene(*box.handle_doc(c)) for c in CORNERS]))
        half = view.screen_px(HANDLE_SIZE_PX) / 2
        painter.setBrush(bg)
        for handle in (*CORNERS, (0, -1), (1, 0), (0, 1), (-1, 0)):
            c = view.doc_to_scene(*box.handle_doc(handle))
            painter.drawRect(QRectF(c.x() - half, c.y() - half, half * 2, half * 2))
        centre = view.doc_to_scene(box.cx, box.cy)
        arm = view.screen_px(6)
        painter.drawLine(QPointF(centre.x() - arm, centre.y()), QPointF(centre.x() + arm, centre.y()))
        painter.drawLine(QPointF(centre.x(), centre.y() - arm), QPointF(centre.x(), centre.y() + arm))

    # --------------------------------------------------- tool options

    def options_widget(self) -> QWidget:
        panel = QWidget()
        form = QFormLayout(panel)
        spec = (  # key, label, min, max, default, suffix
            ("x", "X", -50000, 50000, 0, " px"),
            ("y", "Y", -50000, 50000, 0, " px"),
            ("w", "W", 5, 1000, 100, "%"),
            ("h", "H", 5, 1000, 100, "%"),
            ("angle", "Angle", -180, 180, 0, "°"),
        )
        self._opts = {}
        for key, label, lo, hi, default, suffix in spec:
            slider = ValueSlider(lo, hi, default, integer=True, default=default, suffix=suffix, label=f"Transform {label}")
            slider.valueChanged.connect(lambda v, k=key: self._on_option(k, v))
            self._opts[key] = slider
            if key == "h":
                row = QHBoxLayout()
                row.addWidget(slider, 1)
                self._lock_button = IconButton("link", "Keep the proportions: W and H change together")
                self._lock_button.setCheckable(True)
                self._lock_button.setChecked(True)
                row.addWidget(self._lock_button)
                form.addRow(label, row)
            else:
                form.addRow(label, slider)
        buttons = QHBoxLayout()
        commit, cancel = QPushButton("Commit"), QPushButton("Cancel")
        commit.setToolTip("Apply the transform (Enter)")
        cancel.setToolTip("Discard the transform (Esc)")
        commit.clicked.connect(lambda: self._ctx and self.commit(self._ctx))
        cancel.clicked.connect(lambda: self._ctx and self.cancel(self._ctx))
        buttons.addWidget(commit)
        buttons.addWidget(cancel)
        form.addRow(buttons)
        hint = QLabel("X / Y are the center of the layer, in document pixels.")
        hint.setProperty("class", "muted-sm")
        hint.setWordWrap(True)
        form.addRow(hint)
        self._sync_options()
        return panel

    def _sync_options(self) -> None:
        """Handles -> sliders (``setValue`` does not emit)."""
        b = self._box
        if b is None or not self._opts:
            return
        values = {"x": b.cx, "y": b.cy, "w": b.sx * 100, "h": b.sy * 100, "angle": ((b.rot + 180) % 360) - 180}
        for key, slider in self._opts.items():
            slider.setValue(round(values[key]))

    def _on_option(self, key: str, value: float) -> None:
        """Sliders -> box."""
        b, ctx = self._box, self._ctx
        if b is None or ctx is None:
            return
        locked = self._lock_button is not None and self._lock_button.isChecked()
        if key == "x":
            box = Box(value, b.cy, b.sx, b.sy, b.rot, b.w0, b.h0)
        elif key == "y":
            box = Box(b.cx, value, b.sx, b.sy, b.rot, b.w0, b.h0)
        elif key == "angle":
            box = Box(b.cx, b.cy, b.sx, b.sy, value % 360, b.w0, b.h0)
        else:
            new = value / 100.0
            sx, sy = (new, b.sy * new / b.sx) if key == "w" and locked else (new, b.sy) if key == "w" else \
                (b.sx * new / b.sy, new) if locked else (b.sx, new)
            box = Box(b.cx, b.cy, sx, sy, b.rot, b.w0, b.h0)
        self._apply(ctx, box)
