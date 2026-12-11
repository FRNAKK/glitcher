"""A QStackedWidget whose minimum size is the *current* page's, not the max of all pages.

Qt's default made the (wide) explorer page constrain the central area even while the canvas
was showing, so after one visit to the explorer the side docks stayed squeezed for the session."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QStackedWidget


class CurrentPageStack(QStackedWidget):
    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        page = self.currentWidget()
        return page.minimumSizeHint() if page is not None else QSize(0, 0)
