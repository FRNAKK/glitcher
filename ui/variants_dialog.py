"""Generic grid dialog: show N thumbnails, let the user pick one.

Knows nothing about pipelines or effects — just an opaque payload paired
with a QPixmap to display for it.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)



class _Tile(QFrame):
    def __init__(self, index: int, pixmap: QPixmap, dialog: "VariantsDialog") -> None:
        super().__init__()
        self._index = index
        self._dialog = dialog
        self.setFrameShape(QFrame.Box)
        self.setProperty("class", "variant-tile")  # look lives in the QSS (theme.py), [selected] flips it
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(f"Variant {index + 1}")
        self.set_selected(False)

        label = QLabel()
        label.setPixmap(pixmap)
        label.setAlignment(Qt.AlignCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(label)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.setAccessibleDescription("selected" if selected else "")
        self.style().unpolish(self)
        self.style().polish(self)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt naming)
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self._dialog._select(self._index)
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt naming)
        self._dialog._select(self._index)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt naming)
        self._dialog._select(self._index)
        self._dialog.accept()


class VariantsDialog(QDialog):
    def __init__(
        self,
        items: list[tuple[object, QPixmap]],
        title: str = "Choose a variant",
        columns: int = 3,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)

        self._payloads = [payload for payload, _pixmap in items]
        self._selected_index: int | None = None

        layout = QVBoxLayout(self)
        grid_widget = QWidget()
        grid = QGridLayout(grid_widget)
        self._tiles: list[_Tile] = []
        for i, (_payload, pixmap) in enumerate(items):
            tile = _Tile(i, pixmap, self)
            self._tiles.append(tile)
            grid.addWidget(tile, i // columns, i % columns)
        layout.addWidget(grid_widget)

        buttons = QHBoxLayout()
        self._use_button = QPushButton("Use this")
        self._use_button.setEnabled(False)
        self._use_button.clicked.connect(self.accept)
        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        buttons.addStretch()
        buttons.addWidget(self._use_button)
        buttons.addWidget(cancel_button)
        layout.addLayout(buttons)

    def _select(self, index: int) -> None:
        self._selected_index = index
        for i, tile in enumerate(self._tiles):
            tile.set_selected(i == index)
        self._use_button.setEnabled(True)

    def selected_payload(self) -> object | None:
        if self._selected_index is None:
            return None
        return self._payloads[self._selected_index]
