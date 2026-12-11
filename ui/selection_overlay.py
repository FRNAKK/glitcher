"""Marching-ants outline of the current selection, drawn over the canvas.

The outline is traced once per (selection, preview scale) into a
``QPainterPath`` in scene coordinates — not on every frame — and the ants
animate with a ``QTimer`` that only runs while a selection exists. Colors come
from the theme palette at paint time, so a theme switch just works.
"""

from __future__ import annotations

import numpy as np
from PIL import Image
from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtGui import QBitmap, QColor, QImage, QPainter, QPainterPath, QPen, QRegion

ANT_MS = 110
DASH = 4.0  # dash length, in pen widths (cosmetic 1 px pen -> screen pixels)


def _runs(edges: np.ndarray):
    """``(row, start, end)`` of every horizontal run of True in a 2-D bool array."""
    padded = np.zeros((edges.shape[0], edges.shape[1] + 2), dtype=np.int8)
    padded[:, 1:-1] = edges
    delta = np.diff(padded, axis=1)
    starts, ends = np.argwhere(delta == 1), np.argwhere(delta == -1)
    return [(int(r), int(s), int(e)) for (r, s), (_, e) in zip(starts, ends)]


def _scene_mask(selection: np.ndarray, scale: float) -> np.ndarray:
    """``selection > 50%`` resampled to preview-scene size, as a bool array."""
    h, w = selection.shape
    sw, sh = max(1, round(w * scale)), max(1, round(h * scale))
    small = selection
    if (sw, sh) != (w, h):
        small = np.asarray(Image.fromarray(selection, mode="L").resize((sw, sh), Image.BILINEAR))
    return small > 127


def clip_region_for(selection: np.ndarray, scale: float) -> QRegion:
    """The selected area as a clip region in preview-scene coordinates."""
    selected = _scene_mask(selection, scale)
    # QRegion(QBitmap) keeps the color1 (black) pixels: selected -> 0.
    gray = np.ascontiguousarray(np.where(selected, 0, 255).astype(np.uint8))
    image = QImage(gray.data, gray.shape[1], gray.shape[0], gray.strides[0], QImage.Format_Grayscale8)
    return QRegion(QBitmap.fromImage(image))


def trace_outline(selection: np.ndarray, scale: float) -> QPainterPath:
    """Boundary of ``selection > 50%`` as a path in preview-scene coordinates."""
    mask = np.pad(_scene_mask(selection, scale), 1)
    horizontal = mask[:-1, 1:-1] != mask[1:, 1:-1]  # (sh + 1, sw): edge above row y
    vertical = mask[1:-1, :-1] != mask[1:-1, 1:]  # (sh, sw + 1): edge left of column x
    path = QPainterPath()
    for y, x0, x1 in _runs(horizontal):
        path.moveTo(x0, y)
        path.lineTo(x1, y)
    for x, y0, y1 in _runs(vertical.T):
        path.moveTo(x, y0)
        path.lineTo(x, y1)
    return path


class SelectionOverlay(QObject):
    def __init__(self, request_update, parent=None) -> None:
        super().__init__(parent)
        self._request_update = request_update
        self._selection: np.ndarray | None = None
        self._paths: dict[float, QPainterPath] = {}
        self._regions: dict[float, QRegion] = {}
        self._offset = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(ANT_MS)
        self._timer.timeout.connect(self._tick)

    @property
    def animating(self) -> bool:
        return self._timer.isActive()

    def set_selection(self, selection: np.ndarray | None) -> None:
        self._selection = selection
        self._paths = {}
        self._regions = {}
        if selection is None:
            self._timer.stop()
        elif not self._timer.isActive():
            self._timer.start()
        self._request_update()

    def clip_region(self, scale: float) -> QRegion | None:
        """Where the selection lets paint through, cached like the outline —
        used to clip a paint tool's wet stroke while it is being dragged."""
        if self._selection is None:
            return None
        region = self._regions.get(scale)
        if region is None:
            region = self._regions[scale] = clip_region_for(self._selection, scale)
        return region

    def _tick(self) -> None:
        self._offset = (self._offset + 1.0) % (2 * DASH)
        self._request_update()

    def paint(self, painter: QPainter, scale: float, palette) -> None:
        if self._selection is None:
            return
        path = self._paths.get(scale)
        if path is None:
            path = self._paths[scale] = trace_outline(self._selection, scale)
        under = QPen(QColor(palette.bg), 1.0)
        under.setCosmetic(True)
        painter.setPen(under)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
        ants = QPen(QColor(palette.text), 1.0, Qt.CustomDashLine)
        ants.setDashPattern([DASH, DASH])
        ants.setDashOffset(self._offset)
        ants.setCosmetic(True)
        painter.setPen(ants)
        painter.drawPath(path)
