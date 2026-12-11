"""A small "working" badge over the canvas, shown only when a render runs long.

``begin()`` arms a single-shot timer; the badge appears if ``end()`` has not
come within :data:`DELAY_MS`. The spin animation runs only while visible
(none at rest) and is replaced by a static arc with "Reduce motion". Colors
come from the theme and the badge repaints on a theme change.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui import settings
from ui.theme import get_theme_manager

DELAY_MS = 200
SIZE = 28
MARGIN = 10


class BusyIndicator(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFixedSize(SIZE, SIZE)
        self.hide()
        self._angle = 0.0
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(DELAY_MS)
        self._delay.timeout.connect(self._show_now)
        self._spin = QVariantAnimation(self)
        self._spin.setStartValue(0.0)
        self._spin.setEndValue(360.0)
        self._spin.setDuration(900)
        self._spin.setLoopCount(-1)
        self._spin.setEasingCurve(QEasingCurve.Linear)
        self._spin.valueChanged.connect(self._on_spin)
        get_theme_manager().changed.connect(self._on_theme)  # bound: dropped when destroyed

    def _on_theme(self, *_args) -> None:
        self.update()

    def begin(self) -> None:
        if not self.isVisible() and not self._delay.isActive():
            self._delay.start()

    def end(self) -> None:
        self._delay.stop()
        self._spin.stop()
        self.hide()

    def _show_now(self) -> None:
        self._place()
        self.show()
        self.raise_()
        if not settings.get("ui/reduce_motion"):
            self._spin.start()

    def _place(self) -> None:
        # Parent is the view itself (not its scrolled viewport), so panning
        # never moves the badge; it sits in the viewport's top-right corner.
        view = self.parentWidget()
        if view is not None:
            port = view.viewport().geometry()
            self.move(port.right() - SIZE - MARGIN, port.top() + MARGIN)

    def _on_spin(self, value) -> None:
        self._angle = float(value)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        palette = get_theme_manager().palette
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        bg = QColor(palette.surface)
        bg.setAlphaF(0.85)
        painter.setPen(Qt.NoPen)
        painter.setBrush(bg)
        painter.drawEllipse(self.rect())
        pen = QPen(QColor(palette.accent), 2.5)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        # Qt arcs are in 1/16 degree, counter-clockwise from 3 o'clock.
        painter.drawArc(QRectF(self.rect()).adjusted(7, 7, -7, -7), int(-self._angle * 16), 270 * 16)
        painter.end()
