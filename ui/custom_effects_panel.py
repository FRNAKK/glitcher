"""Sidebar panel for custom effects — create, insert, delete.

Replaces the old Favorites panel: a saved custom effect already covers
Favorites' job (reload a whole recipe — just insert it into an empty
pipeline) plus composability (insert it as one step among others), so
there's no need for both.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from glitcher.custom_effects import delete_custom_effect, list_custom_effects

THUMB_ICON_SIZE = 28


class CustomEffectsPanel(QWidget):
    createRequested = Signal()
    insertRequested = Signal(str)  # effect name (registry key)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._create_button = QPushButton("+ New Custom Effect")
        self._create_button.setProperty("class", "primary")
        self._create_button.setCursor(Qt.PointingHandCursor)
        self._create_button.clicked.connect(self.createRequested.emit)

        self._list = QListWidget()
        self._list.setAccessibleName("Custom effects")
        self._list.setIconSize(QSize(THUMB_ICON_SIZE, THUMB_ICON_SIZE))
        self._list.itemDoubleClicked.connect(self._on_item_double_clicked)

        self._empty_label = QLabel("No custom effects yet — compose one above.")
        self._empty_label.setProperty("class", "muted")
        self._empty_label.setAlignment(Qt.AlignCenter)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._list)
        self._stack.addWidget(self._empty_label)

        insert_btn = QPushButton("Insert")
        insert_btn.setCursor(Qt.PointingHandCursor)
        insert_btn.clicked.connect(self._on_insert_clicked)
        delete_btn = QPushButton("Delete")
        delete_btn.setProperty("class", "danger")
        delete_btn.setCursor(Qt.PointingHandCursor)
        delete_btn.clicked.connect(self._on_delete_clicked)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(insert_btn)
        buttons.addWidget(delete_btn)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.addWidget(self._create_button)
        layout.addWidget(self._stack, 1)
        layout.addLayout(buttons)

        self.refresh()

    def refresh(self) -> None:
        self._list.clear()
        entries = list_custom_effects()
        for entry in entries:
            icon = QIcon(QPixmap(str(entry.thumb_path))) if entry.thumb_path else QIcon()
            item = QListWidgetItem(icon, entry.label)
            item.setData(Qt.UserRole, entry)
            self._list.addItem(item)
        self._stack.setCurrentWidget(self._list if entries else self._empty_label)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        self.insertRequested.emit(item.data(Qt.UserRole).name)

    def _on_insert_clicked(self) -> None:
        item = self._list.currentItem()
        if item is not None:
            self.insertRequested.emit(item.data(Qt.UserRole).name)

    def _on_delete_clicked(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        delete_custom_effect(item.data(Qt.UserRole).id)
        self.refresh()
