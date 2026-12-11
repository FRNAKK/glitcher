"""Zoom tool (Z): click = zoom in x2 centered on the point, Alt+click = zoom
out, drag = zoom to the dragged rectangle.

Also the reference user of the WP3 tool hooks: ``ctx.modifiers()``,
``hover`` (the Alt cursor swaps to the minus lens), ``paint_overlay`` (the
rubber band), ``key_press`` (Esc cancels a drag in progress) and
``deactivate`` (drops a half-made drag).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen, QPixmap

from ui.tools.base import CanvasTool, OverlayView, ToolContext

ZOOM_IN_FACTOR = 2.0
DRAG_THRESHOLD_PX = 4.0  # screen pixels: a shorter press-release is a click


def _lens_cursor(minus: bool) -> QCursor:
    """A magnifier with a +/- badge. Drawn white with a black halo so it reads
    on any image and in both themes (a cursor can't follow the theme)."""
    size = 32
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)

    def draw(color: str, width: float, dx: float, dy: float) -> None:
        pen = QPen(QColor(color), width)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(13 + dx, 13 + dy), 8, 8)
        painter.drawLine(QPointF(19 + dx, 19 + dy), QPointF(27 + dx, 27 + dy))
        painter.drawLine(QPointF(9 + dx, 13 + dy), QPointF(17 + dx, 13 + dy))
        if not minus:
            painter.drawLine(QPointF(13 + dx, 9 + dy), QPointF(13 + dx, 17 + dy))

    draw("#000000", 4.0, 0, 0)
    draw("#ffffff", 1.8, 0, 0)
    painter.end()
    return QCursor(pixmap, 13, 13)


class ZoomTool(CanvasTool):
    name = "zoom"
    label = "Zoom"
    icon = "zoom"
    shortcut = "Z"
    hint = "Zoom: click to zoom in · Alt+click to zoom out · drag a rectangle to zoom to it · Esc cancels a drag"

    def __init__(self) -> None:
        self._start: tuple[float, float] | None = None
        self._current: tuple[float, float] | None = None
        self._cursors: dict[bool, QCursor] = {}

    @property
    def cursor(self) -> QCursor:  # type: ignore[override]
        return self._cursor(False)

    def _cursor(self, minus: bool) -> QCursor:
        if minus not in self._cursors:
            self._cursors[minus] = _lens_cursor(minus)
        return self._cursors[minus]

    # ------------------------------------------------------------ gestures

    def press(self, ctx: ToolContext, x: float, y: float) -> None:
        self._start = self._current = (x, y)

    def move(self, ctx: ToolContext, x: float, y: float) -> None:
        if self._start is None:
            return
        self._current = (x, y)
        ctx.request_overlay_update()

    def release(self, ctx: ToolContext, x: float, y: float) -> None:
        start, self._start, self._current = self._start, None, None
        ctx.request_overlay_update()
        if start is None:  # cancelled with Esc mid-drag
            return
        dragged_px = max(abs(x - start[0]), abs(y - start[1])) * ctx.screen_scale()
        if dragged_px < DRAG_THRESHOLD_PX:
            factor = 1 / ZOOM_IN_FACTOR if ctx.modifiers() & Qt.AltModifier else ZOOM_IN_FACTOR
            ctx.zoom_at(x, y, factor)
        else:
            ctx.zoom_to_rect(start[0], start[1], x, y)

    def hover(self, ctx: ToolContext, x: float, y: float):
        return self._cursor(True) if ctx.modifiers() & Qt.AltModifier else None

    def key_press(self, ctx: ToolContext, key: int, modifiers: Qt.KeyboardModifier) -> bool:
        if key == Qt.Key_Escape and self._start is not None:
            self._start = self._current = None
            ctx.request_overlay_update()
            return True
        return False

    def deactivate(self, ctx: ToolContext) -> None:
        self._start = self._current = None

    # ------------------------------------------------------------- overlay

    def paint_overlay(self, painter: QPainter, view: OverlayView) -> None:
        if self._start is None or self._current is None:
            return
        a = view.doc_to_scene(*self._start)
        b = view.doc_to_scene(*self._current)
        rect = QRectF(a, b).normalized()
        accent = QColor(view.palette.accent)
        fill = QColor(accent)
        fill.setAlphaF(0.15)
        pen = QPen(accent, 1.0, Qt.DashLine)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(fill)
        painter.drawRect(rect)
