"""The application icon, drawn at runtime like every other icon (D4) — no
binary asset to keep in sync with the theme accents.

A dark rounded tile with a bold frame split into its cyan/magenta channels
and sliced horizontally, as if the image were mid-glitch.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap

from ui.theme import DARK

ICON_SIZES = (16, 32, 64, 128, 256, 512, 1024)
# (top, bottom, horizontal shift) of each displaced slice, in 0-1 units of
# the tile — the "glitch". Hand-tuned to read at both 16px and 1024px.
_SLICES = ((0.30, 0.36, 0.07), (0.52, 0.56, -0.05), (0.68, 0.73, 0.04))


def _frame_layer(size: int, color: str, dx: float) -> QImage:
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), size * 0.11)
    pen.setJoinStyle(Qt.MiterJoin)
    painter.setPen(pen)
    inset = size * 0.29
    painter.drawRect(QRectF(inset + dx * size, inset, size - 2 * inset, size - 2 * inset))
    painter.end()
    return image


def render_app_icon(size: int) -> QImage:
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(DARK.bg))
    radius = size * 0.22
    painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)

    frame = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    frame.fill(Qt.transparent)
    channels = QPainter(frame)
    channels.setCompositionMode(QPainter.CompositionMode_Plus)
    channels.drawImage(0, 0, _frame_layer(size, DARK.accent_alt, -0.035))
    channels.drawImage(0, 0, _frame_layer(size, DARK.accent, 0.035))
    channels.drawImage(0, 0, _frame_layer(size, DARK.text, 0.0))
    channels.end()

    painter.drawImage(0, 0, frame)
    for top, bottom, shift in _SLICES:
        y0, y1 = int(top * size), max(int(top * size) + 1, int(bottom * size))
        band = QRectF(0, y0, size, y1 - y0)
        painter.setBrush(QColor(DARK.bg))
        painter.drawRect(band)
        painter.drawImage(band.translated(shift * size, 0), frame, band)
    painter.end()
    return image


def make_app_icon() -> QIcon:
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(QPixmap.fromImage(render_app_icon(size)))
    return icon
