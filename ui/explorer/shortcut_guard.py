"""While the explorer page covers the canvas, document shortcuts (opacity digits, X, tool letters,
Ctrl+Z...) must not act on the hidden document. An application-level filter, installed only for
as long as the page is showing, swallows every shortcut that is not on the allow-list."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QKeySequence


class ShortcutGuard(QObject):
    def __init__(self, allowed: list[str], is_active, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._is_active = is_active  # the window may be gone (closed) while this filter lives on
        self._allowed = {QKeySequence(s).toString() for s in allowed}

    def eventFilter(self, _watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Shortcut and self._alive():
            return event.key().toString() not in self._allowed
        return False

    def _alive(self) -> bool:
        try:
            return bool(self._is_active())
        except RuntimeError:  # the window's C++ object was deleted
            return False
