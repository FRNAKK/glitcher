"""Mood picker: built-in moods, a separator, then the user's saved moods.

The user moods are re-read from disk each time the popup opens (and on
:meth:`reload`, e.g. after a save), so a file added elsewhere shows up at once.
"""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QWidget

from glitcher import MOODS
from glitcher.user_moods import all_moods


class MoodCombo(QComboBox):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.reload()

    def reload(self) -> None:
        """Rebuild the items, keeping the current mood selected if it still exists."""
        current = self.currentData()
        self.blockSignals(True)
        self.clear()
        separated = False
        for mood in all_moods().values():
            if not separated and mood.id not in MOODS:
                self.insertSeparator(self.count())
                separated = True
            self.addItem(mood.label, mood.id)
        index = self.findData(current) if current is not None else 0
        self.setCurrentIndex(max(index, 0))
        self.blockSignals(False)

    def select(self, mood_id: str) -> bool:
        index = self.findData(mood_id)
        if index < 0:
            self.reload()
            index = self.findData(mood_id)
        if index >= 0:
            self.setCurrentIndex(index)
        return index >= 0

    def showPopup(self) -> None:  # noqa: N802 (Qt naming)
        self.reload()
        super().showPopup()
