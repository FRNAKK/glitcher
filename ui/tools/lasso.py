"""Freehand lasso (L): drag around an area; releasing closes the outline.

Same Shift / Alt / Shift+Alt combine modes as the Marquee (decided at press),
a bare click deselects, Esc cancels."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter, QPolygonF

from glitcher import selection
from ui.tools.base import CanvasTool, OverlayView, ToolContext
from ui.tools.selecting import DRAG_THRESHOLD_PX, commit, mode_from_modifiers, rubber_pen


class LassoTool(CanvasTool):
    name = "lasso"
    label = "Lasso"
    icon = "lasso"
    shortcut = "L"
    cursor = Qt.CrossCursor
    hint = "Lasso: drag around an area · Shift adds · Alt subtracts · Shift+Alt intersects · click deselects · Esc cancels"

    def __init__(self) -> None:
        self._points: list[tuple[float, float]] = []
        self._mode = "replace"

    def press(self, ctx: ToolContext, x: float, y: float) -> None:
        self._points = [(x, y)]
        self._mode = mode_from_modifiers(ctx.modifiers())

    def move(self, ctx: ToolContext, x: float, y: float) -> None:
        if not self._points:
            return
        lx, ly = self._points[-1]
        if math.hypot(x - lx, y - ly) * ctx.screen_scale() >= 1.0:
            self._points = [*self._points, (x, y)]
            ctx.request_overlay_update()

    def release(self, ctx: ToolContext, x: float, y: float) -> None:
        points, self._points = self._points, []
        ctx.request_overlay_update()
        size = ctx.document_size()
        if not points or size is None:
            return
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        extent = max(max(xs) - min(xs), max(ys) - min(ys)) * ctx.screen_scale()
        is_click = len(points) < 3 or extent < DRAG_THRESHOLD_PX
        commit(ctx, None if is_click else selection.polygon(size[1], size[0], points), self._mode, is_click)

    def key_press(self, ctx: ToolContext, key: int, modifiers: Qt.KeyboardModifier) -> bool:
        if key == Qt.Key_Escape and self._points:
            self._points = []
            ctx.request_overlay_update()
            return True
        return False

    def deactivate(self, ctx: ToolContext) -> None:
        self._points = []

    def paint_overlay(self, painter: QPainter, view: OverlayView) -> None:
        if len(self._points) < 2:
            return
        poly = QPolygonF([QPointF(view.doc_to_scene(*p)) for p in self._points])
        painter.setPen(rubber_pen(view))
        painter.setBrush(Qt.NoBrush)
        painter.drawPolyline(poly)
