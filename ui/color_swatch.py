"""Foreground/background color swatch for the vertical tools bar (Photoshop-style).

Two overlapping squares (foreground on top) and two mini buttons below: swap (X)
and default colors (D). The chosen colors are the user's own, so they are inline
backgrounds; the border and the focus ring come from the global QSS
(``QPushButton[class="swatch"]``), so the widget follows the theme by itself. The
"default colors" glyph is the only hand-drawn bit and redraws on ``ThemeManager.changed``.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QPushButton, QToolButton, QWidget

from ui.icons import make_icon
from ui.theme import get_theme_manager
from ui.window.shortcuts import DEFAULT_BACKGROUND, DEFAULT_FOREGROUND

SQUARE = 22  # one swatch square, px
MINI = 17  # one mini button, px
WIDTH = 36


class ColorSwatch(QWidget):
    foreground_clicked = Signal()
    background_clicked = Signal()
    swap_clicked = Signal()
    default_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(WIDTH, WIDTH + MINI + 4)
        self._background = self._square("Background color (click to change)", self.background_clicked)
        self._background.setGeometry(QRect(WIDTH - SQUARE, WIDTH - SQUARE, SQUARE, SQUARE))
        self._foreground = self._square("Foreground color for Brush/Fill/Text (click to change)", self.foreground_clicked)
        self._foreground.setGeometry(QRect(0, 0, SQUARE, SQUARE))
        self._foreground.raise_()
        self._swap = self._mini("Swap foreground and background (X)", self.swap_clicked)
        self._swap.setGeometry(QRect(0, WIDTH + 4, MINI, MINI))
        self._default = self._mini("Default colors: white on black (D)", self.default_clicked)
        self._default.setGeometry(QRect(WIDTH - MINI, WIDTH + 4, MINI, MINI))
        self._refresh_icons()
        get_theme_manager().changed.connect(self._refresh_icons)

    def _square(self, tip: str, signal: Signal) -> QPushButton:
        button = QPushButton(self)
        button.setProperty("class", "swatch")
        button.setToolTip(tip)
        button.setStatusTip(tip)
        button.setAccessibleName(tip.split(" (")[0])
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.TabFocus)
        button.clicked.connect(signal)
        return button

    def _mini(self, tip: str, signal: Signal) -> QToolButton:
        button = QToolButton(self)
        button.setToolTip(tip)
        button.setStatusTip(tip)
        button.setAccessibleName(tip.split(" (")[0])
        button.setProperty("class", "swatch-mini")
        button.setIconSize(QSize(13, 13))
        button.setFocusPolicy(Qt.TabFocus)
        button.clicked.connect(signal)
        return button

    def set_colors(self, foreground: tuple[int, int, int], background: tuple[int, int, int]) -> None:
        for button, (r, g, b) in ((self._foreground, foreground), (self._background, background)):
            button.setStyleSheet(f"background: rgb({r},{g},{b});")  # the painted color itself, not a theme color
            button.setAccessibleDescription(f"RGB {r}, {g}, {b}")

    def _refresh_icons(self) -> None:
        palette = get_theme_manager().palette
        self._swap.setIcon(make_icon("swap", palette.text, 13))
        self._default.setIcon(self._default_icon(palette.text))

    @staticmethod
    def _default_icon(color: str) -> QIcon:
        """The real defaults (DEFAULT_FOREGROUND over DEFAULT_BACKGROUND), the way the swatch itself shows
        them (hand-drawn: no Phosphor equivalent). Outlined in the text color so it reads on both themes."""
        pixmap = QPixmap(39, 39)  # drawn at 3x so it stays crisp on HiDPI
        pixmap.setDevicePixelRatio(3)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setPen(QPen(QColor(color), 1))
        for (r, g, b), x in ((DEFAULT_BACKGROUND, 5), (DEFAULT_FOREGROUND, 1)):  # fg on top, like the real swatch
            painter.setBrush(QColor(r, g, b))
            painter.drawRect(x, x, 7, 7)
        painter.end()
        return QIcon(pixmap)
