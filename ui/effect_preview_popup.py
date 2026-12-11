"""A bigger hover preview for the "+ Add effect" menu.

The menu's own icon (see ``ui/effects_menu.py``, 48px) is a useful hint but
too small to actually judge an effect by — this floats a larger render next
to whichever item the mouse is currently over.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCursor, QGuiApplication, QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

_CURSOR_OFFSET = QPoint(24, 12)
_POPUP_TEXT_WIDTH = 220  # px — description wraps to roughly the preview's own width


class EffectPreviewPopup(QWidget):
    """Borderless floating widget positioned next to the mouse cursor.
    Styling (background/border) comes from the app-wide QSS via
    ``#effectPreviewPopup`` (``ui/theme.py``) — updates with theme toggles
    like every other QSS-driven widget, no manual repaint needed."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.ToolTip | Qt.FramelessWindowHint)
        self.setObjectName("effectPreviewPopup")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)
        self._image_label = QLabel()
        self._name_label = QLabel()
        self._name_label.setAlignment(Qt.AlignHCenter)
        self._description_label = QLabel()
        self._description_label.setProperty("class", "muted-sm")
        self._description_label.setAlignment(Qt.AlignHCenter)
        self._description_label.setWordWrap(True)
        self._description_label.setFixedWidth(_POPUP_TEXT_WIDTH)
        layout.addWidget(self._image_label)
        layout.addWidget(self._name_label)
        layout.addWidget(self._description_label)

    def show_preview(self, pixmap: QPixmap, label: str, description: str = "") -> None:
        self._image_label.setPixmap(pixmap)
        self._name_label.setText(label)
        # Stage 6 ("hint everywhere"): the effect's own description under
        # the name, so hovering tells you what it does, not just what it
        # looks like on this one image.
        self._description_label.setText(description)
        self._description_label.setVisible(bool(description))
        self.adjustSize()
        self._move_near_cursor()
        self.show()

    def _move_near_cursor(self) -> None:
        cursor_pos = QCursor.pos()
        pos = cursor_pos + _CURSOR_OFFSET
        screen = QGuiApplication.screenAt(cursor_pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            bounds = screen.availableGeometry()
            pos.setX(min(pos.x(), bounds.right() - self.width()))
            pos.setY(min(pos.y(), bounds.bottom() - self.height()))
        self.move(pos)
