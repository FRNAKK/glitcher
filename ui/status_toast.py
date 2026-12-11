"""A status-bar toast: "Exported foo.png · Show in Folder", gone after 8 s.

Colours come from the global QSS (``muted-sm`` / ``link-sm`` classes), so it
follows the theme with no code of its own (constraint 7)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

TOAST_MS = 8000


def show_in_folder(path: Path) -> None:
    """Open the folder holding ``path`` in the file manager."""
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


class StatusToast(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path: Path | None = None
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 0, 6, 0)
        row.setSpacing(6)
        self._label = QLabel("")
        self._label.setTextFormat(Qt.PlainText)  # file names are untrusted (constraint 11)
        self._label.setProperty("class", "muted-sm")
        self._button = QPushButton("Show in Folder")
        self._button.setProperty("class", "link-sm")
        self._button.setCursor(Qt.PointingHandCursor)
        self._button.clicked.connect(self._open)
        row.addWidget(self._label)
        row.addWidget(self._button)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def notify(self, text: str, path: Path | None = None, *, msec: int = TOAST_MS) -> None:
        """``path`` = the file (or any file in the folder) the button reveals."""
        self._path = path
        self._label.setText(text)
        self._button.setVisible(path is not None)
        self.show()
        self._timer.start(msec)

    def _open(self) -> None:
        if self._path is not None:
            show_in_folder(self._path)
        self.hide()
