"""Dock content listing the undo timeline — one row per history entry.

Dumb display widget: ``MainWindow`` pushes ``(labels, cursor)`` in via
:meth:`set_entries`; a click, or Enter/Space on the focused row, emits
:attr:`jumpRequested` with the row index. Rows after the cursor (the redo
tail) are drawn muted. Colors are drawn by hand (item foreground, icon), so the
panel re-renders on a theme change.
"""

from __future__ import annotations

from PySide6.QtCore import QItemSelectionModel, Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ui.icons import make_icon
from ui.theme import get_theme_manager

JUMP_KEYS = (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space)


class _HistoryList(QListWidget):
    """The selection highlight means "the document is in this state", so only
    :meth:`HistoryPanel.set_entries` moves it: clicks and arrow keys move the
    focus (``::item:focus`` in the QSS) and Enter/Space ask for the jump."""

    activateRequested = Signal(int)

    def selectionCommand(self, index, event=None):  # noqa: N802 (Qt naming)
        if event is not None:
            return QItemSelectionModel.NoUpdate
        return super().selectionCommand(index, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.key() in JUMP_KEYS and self.currentRow() >= 0:
            self.activateRequested.emit(self.currentRow())
            event.accept()
            return
        super().keyPressEvent(event)


class HistoryPanel(QWidget):
    jumpRequested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._labels: list[str] = []
        self._cursor = -1
        self._list = _HistoryList()
        self._list.setAccessibleName("History states")
        self._list.setObjectName("historyList")
        self._list.setToolTip(
            "Click a state (or Enter/Space on it) to jump to it — grayed entries are redo steps."
        )
        self._list.itemClicked.connect(lambda item: self.jumpRequested.emit(self._list.row(item)))
        self._list.activateRequested.connect(self.jumpRequested)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._list)
        get_theme_manager().changed.connect(self._rebuild)

    def set_entries(self, labels: list[str], cursor: int) -> None:
        if labels == self._labels and cursor == self._cursor:
            return  # every render lands here: don't rebuild, don't scroll
        self._labels = list(labels)
        self._cursor = cursor
        self._rebuild()

    def _rebuild(self) -> None:
        palette = get_theme_manager().palette
        icon, muted_icon = make_icon("history", palette.text), make_icon("history", palette.muted)
        self._list.blockSignals(True)
        self._list.clear()
        for i, label in enumerate(self._labels):
            item = QListWidgetItem(icon if i <= self._cursor else muted_icon, label)
            if i > self._cursor:
                item.setForeground(QBrush(QColor(palette.muted)))
            self._list.addItem(item)
        if 0 <= self._cursor < self._list.count():
            self._list.setCurrentRow(self._cursor)
            self._list.scrollToItem(self._list.item(self._cursor))
        self._list.blockSignals(False)
