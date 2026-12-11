"""Brush tool — paints on the selected layer's own pixels, Photoshop-style
(plan 4.1): no dedicated "paint layer", it paints whatever layer is selected.

While the mouse is down, the stroke accumulates in a transparent ``QImage``
scratch buffer (antialiased, soft edges for free via a radial-gradient
brush) — nothing touches the layer's array until release, when the buffer's
coverage (for the touched bounding box only) is alpha-composited over the
layer once. One array mutation and one undo entry per stroke, not per
mouse-move tick (plan 4.1.4).
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QRadialGradient
from PySide6.QtWidgets import QFormLayout, QLabel, QWidget

from glitcher.canvas import _blend_normal, _composite_over, document_to_layer_point, layer_scales
from ui.tools.base import CanvasTool, ToolContext
from ui.value_slider import ValueSlider


def _qimage_alpha_to_array(img: QImage) -> np.ndarray:
    """The coverage (alpha) channel of a ``QImage``, as an (H, W) uint8 array."""
    img = img.convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8, count=h * w * 4).reshape(h, w, 4)
    return np.array(buf[..., 3])


def interpolated_points(
    last_point: tuple[float, float] | None, point: tuple[float, float], radius: float
) -> list[tuple[float, float]]:
    """Points to stamp for one move event: just ``point`` if this is the
    first dab, or several evenly spaced ones back to ``last_point`` — a
    fast drag would otherwise leave gaps between mouse-move ticks instead
    of a continuous stroke. Shared by ``BrushTool`` and
    ``MainWindow``'s Paint Mask mode (Stage 5), which stamps the exact same
    way onto a mask raster instead of a layer."""
    if last_point is None:
        return [point]
    px, py = last_point
    x, y = point
    dist = math.hypot(x - px, y - py)
    step = max(1.0, radius * 0.4)
    steps = max(1, round(dist / step))
    return [(px + (x - px) * t / steps, py + (y - py) * t / steps) for t in range(1, steps + 1)]


def stamp_gradient_dabs(
    buffer: QImage,
    points: list[tuple[float, float]],
    radius: float,
    color: tuple[int, int, int],
    alpha: int,
    hardness: float,
) -> None:
    """Paint a soft-edged (radial-gradient) dab at each of ``points`` into
    ``buffer`` — the one drawing primitive both the Brush tool and Paint
    Mask mode use, so "how a stroke feels" only has one implementation."""
    painter = QPainter(buffer)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    r, g, b = color
    hardness = max(0.0, min(0.99, hardness))
    for sx, sy in points:
        gradient = QRadialGradient(QPointF(sx, sy), radius)
        gradient.setColorAt(0.0, QColor(r, g, b, alpha))
        gradient.setColorAt(hardness, QColor(r, g, b, alpha))
        gradient.setColorAt(1.0, QColor(r, g, b, 0))
        painter.setBrush(QBrush(gradient))
        painter.drawEllipse(QPointF(sx, sy), radius, radius)
    painter.end()


def _composite_stroke(before: np.ndarray, coverage: np.ndarray, color: tuple[int, int, int]) -> np.ndarray:
    """Alpha-composite a solid ``color`` over ``before``, weighted by
    ``coverage`` (0-255) — the same source-over math ``render_document``
    uses to composite layers, reused rather than re-derived."""
    base = before.astype(np.float32) / 255.0
    base_rgb, base_a = base[..., :3], base[..., 3:4]
    src_rgb = np.empty_like(base_rgb)
    src_rgb[..., 0] = color[0] / 255.0
    src_rgb[..., 1] = color[1] / 255.0
    src_rgb[..., 2] = color[2] / 255.0
    src_a = coverage.astype(np.float32)[..., None] / 255.0
    out_rgb, out_a = _composite_over(base_rgb, base_a, src_rgb, src_a, _blend_normal)
    out = np.concatenate([out_rgb, out_a], axis=2)
    return np.clip(out * 255.0 + 0.5, 0, 255).astype(np.uint8)


class BrushTool(CanvasTool):
    name = "brush"
    label = "Brush"
    icon = "brush"
    shortcut = "B"
    cursor = Qt.CrossCursor
    hint = 'Brush: drag to paint · " [ " / " ] " to resize · X swaps colors · Alt+click samples'

    def __init__(self) -> None:
        self.size = 24.0  # diameter, in *document* pixels
        self.hardness = 0.8  # 0..1, 1 = hard edge
        self.opacity = 1.0  # 0..1
        self._buffer: QImage | None = None
        self._layer_id: str | None = None
        self._bbox: tuple[int, int, int, int] | None = None  # x0,y0,x1,y1, layer-local
        self._last_point: tuple[float, float] | None = None

    def preview_image(self) -> QImage | None:
        """The in-progress wet stroke, already painted in the current
        color+alpha — drawn over the canvas via ``PreviewLabel``'s Stage 1
        overlay mechanism (``set_paint_preview``) until release commits it
        to the layer for real."""
        return self._buffer

    def options_widget(self) -> QWidget:
        panel = QWidget()
        layout = QFormLayout(panel)

        size_slider = ValueSlider(1, 500, self.size, default=24, integer=True, suffix=" px", label="Brush size")
        size_slider.valueChanged.connect(lambda v: setattr(self, "size", float(v)))
        layout.addRow("Size", size_slider)

        hardness_slider = ValueSlider(0, 100, round(self.hardness * 100), integer=True, suffix="%", label="Brush hardness")
        hardness_slider.valueChanged.connect(lambda v: setattr(self, "hardness", v / 100))
        layout.addRow("Hardness", hardness_slider)

        opacity_slider = ValueSlider(1, 100, round(self.opacity * 100), integer=True, suffix="%", label="Brush opacity")
        opacity_slider.valueChanged.connect(lambda v: setattr(self, "opacity", v / 100))
        layout.addRow("Opacity", opacity_slider)

        hint = QLabel("[ / ] size  ·  Shift+[ / ] hardness  ·  1…0 opacity  ·  Alt+click samples a color")
        hint.setProperty("class", "muted-sm")
        hint.setWordWrap(True)
        layout.addRow(hint)
        return panel

    def press(self, ctx: ToolContext, x: float, y: float) -> None:
        layer = ctx.get_selected_layer()
        if layer is None:
            return
        self._layer_id = layer.id
        h, w = layer.source.shape[:2]
        self._buffer = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        self._buffer.fill(Qt.transparent)
        self._bbox = None
        self._last_point = None
        self._stamp_stroke(ctx, layer, x, y)

    def move(self, ctx: ToolContext, x: float, y: float) -> None:
        if self._buffer is None or self._layer_id is None:
            return
        layer = ctx.get_selected_layer()
        if layer is None or layer.id != self._layer_id:
            return
        self._stamp_stroke(ctx, layer, x, y)

    def release(self, ctx: ToolContext, x: float, y: float) -> None:
        buffer, bbox, layer_id = self._buffer, self._bbox, self._layer_id
        self._buffer = None
        self._bbox = None
        self._layer_id = None
        self._last_point = None
        if buffer is None or bbox is None or layer_id is None:
            return
        layer = ctx.get_selected_layer()
        if layer is None or layer.id != layer_id:
            return
        x0, y0, x1, y1 = bbox
        before = np.array(layer.source[y0:y1, x0:x1])
        coverage = _qimage_alpha_to_array(buffer)[y0:y1, x0:x1]
        allowed = ctx.selection_mask(layer, (x0, y0, x1, y1))  # WP5: outside the selection = untouched
        if allowed is not None:
            coverage = (coverage.astype(np.uint16) * allowed // 255).astype(np.uint8)
        after = self._apply_stroke(before, coverage, ctx)
        layer.source[y0:y1, x0:x1] = after
        ctx.commit_patch(layer_id, x0, y0, before, after)

    # Two hooks, overridden by EraserTool: the color the wet stroke is drawn
    # in, and how its coverage lands on the layer's pixels at release.
    def _stroke_color(self, ctx: ToolContext) -> tuple[int, int, int]:
        return ctx.current_color()

    def _apply_stroke(self, before: np.ndarray, coverage: np.ndarray, ctx: ToolContext) -> np.ndarray:
        return _composite_stroke(before, coverage, ctx.current_color())

    def _stamp_stroke(self, ctx: ToolContext, layer, x: float, y: float) -> None:
        lx, ly = document_to_layer_point(layer, x, y)
        radius = max(0.5, (self.size / max(math.sqrt(math.prod(layer_scales(layer))), 1e-6)) / 2)

        points = interpolated_points(self._last_point, (lx, ly), radius)
        alpha = round(255 * max(0.0, min(1.0, self.opacity)))
        stamp_gradient_dabs(self._buffer, points, radius, self._stroke_color(ctx), alpha, self.hardness)
        self._last_point = (lx, ly)

        h, w = layer.source.shape[:2]
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        x0 = max(0, int(min(xs) - radius - 2))
        y0 = max(0, int(min(ys) - radius - 2))
        x1 = min(w, int(max(xs) + radius + 3))
        y1 = min(h, int(max(ys) + radius + 3))
        if x1 > x0 and y1 > y0:
            if self._bbox is None:
                self._bbox = (x0, y0, x1, y1)
            else:
                bx0, by0, bx1, by1 = self._bbox
                self._bbox = (min(bx0, x0), min(by0, y0), max(bx1, x1), max(by1, y1))
        ctx.request_render()
