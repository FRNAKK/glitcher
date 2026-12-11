"""Rectangular and elliptical marquee (M / Shift+M): drag to select.

Shift adds, Alt subtracts, Shift+Alt intersects (decided at press); once
released and re-pressed during the drag Shift constrains to a square/circle
and Alt draws from the centre. A bare click deselects. Esc cancels."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter

from glitcher import selection
from ui.tools.base import CanvasTool, OverlayView, ToolContext
from ui.tools.selecting import DRAG_THRESHOLD_PX, ModifierTracker, commit, mode_from_modifiers, rubber_pen


class MarqueeTool(CanvasTool):
    name = "marquee"
    label = "Marquee"
    icon = "marquee"
    shortcut = "M"
    cursor = Qt.CrossCursor
    hint = "Marquee: drag to select · Shift adds · Alt subtracts · Shift+Alt intersects · click deselects · Esc cancels"
    shape = "rect"

    def __init__(self) -> None:
        self._start: tuple[float, float] | None = None
        self._current: tuple[float, float] | None = None
        self._mode = "replace"
        self._mods = ModifierTracker()
        self._square = False
        self._centered = False

    def press(self, ctx: ToolContext, x: float, y: float) -> None:
        modifiers = ctx.modifiers()
        self._start = self._current = (x, y)
        self._mode = mode_from_modifiers(modifiers)
        self._mods.reset(modifiers)
        self._square = self._centered = False

    def move(self, ctx: ToolContext, x: float, y: float) -> None:
        if self._start is None:
            return
        self._current = (x, y)
        self._square, self._centered = self._mods.update(ctx.modifiers())
        x0, y0, x1, y1 = self._box()
        ctx.status_message(f"{round(abs(x1 - x0))} × {round(abs(y1 - y0))} px")
        ctx.request_overlay_update()

    def release(self, ctx: ToolContext, x: float, y: float) -> None:
        if self._start is None:  # cancelled with Esc
            return
        self._current = (x, y)
        self._square, self._centered = self._mods.update(ctx.modifiers())
        x0, y0, x1, y1 = self._box()
        self._start = self._current = None
        ctx.request_overlay_update()
        size = ctx.document_size()
        if size is None:
            return
        is_click = max(abs(x1 - x0), abs(y1 - y0)) * ctx.screen_scale() < DRAG_THRESHOLD_PX
        make = selection.ellipse if self.shape == "ellipse" else selection.rect
        commit(ctx, None if is_click else make(size[1], size[0], x0, y0, x1, y1), self._mode, is_click)

    def _box(self) -> tuple[float, float, float, float]:
        sx, sy = self._start
        cx, cy = self._current
        dx, dy = cx - sx, cy - sy
        if self._square:
            side = max(abs(dx), abs(dy))
            dx, dy = side * (1 if dx >= 0 else -1), side * (1 if dy >= 0 else -1)
        if self._centered:
            return sx - dx, sy - dy, sx + dx, sy + dy
        return sx, sy, sx + dx, sy + dy

    def key_press(self, ctx: ToolContext, key: int, modifiers: Qt.KeyboardModifier) -> bool:
        if key == Qt.Key_Escape and self._start is not None:
            self._start = self._current = None
            ctx.request_overlay_update()
            return True
        return False

    def deactivate(self, ctx: ToolContext) -> None:
        self._start = self._current = None

    def paint_overlay(self, painter: QPainter, view: OverlayView) -> None:
        if self._start is None or self._current is None:
            return
        x0, y0, x1, y1 = self._box()
        rect = QRectF(view.doc_to_scene(x0, y0), view.doc_to_scene(x1, y1)).normalized()
        painter.setPen(rubber_pen(view))
        painter.setBrush(Qt.NoBrush)
        if self.shape == "ellipse":
            painter.drawEllipse(rect)
        else:
            painter.drawRect(rect)


class EllipseMarqueeTool(MarqueeTool):
    name = "ellipse_marquee"
    label = "Ellipse Marquee"
    icon = "ellipse_marquee"
    shortcut = "Shift+M"
    hint = "Ellipse Marquee: drag to select · Shift adds · Alt subtracts · Shift+Alt intersects · click deselects"
    shape = "ellipse"
