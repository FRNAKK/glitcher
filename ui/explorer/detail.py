"""Detail panel for the selected explorer item, and the Image Credits dialog.

Dumb widgets: they only emit intent; the explorer mixin does the downloading and opening.
"""

from __future__ import annotations

import html

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from ui.explorer.models import ImageItem
from ui.explorer.providers import PROVIDERS

PREVIEW_HEIGHT = 190
PANEL_WIDTH = 290
LABEL_WIDTH = PANEL_WIDTH - 12  # the panel's left margin


def plain_tooltip(text: str) -> str:
    """A tooltip that shows ``text`` literally: text from the network must never be read as rich
    text (a title like ``<img src=...>`` would otherwise load a remote image)."""
    return "<p style='white-space:pre'>" + html.escape(text) + "</p>"


def plain_label(text: str = "", css_class: str | None = None) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    if css_class:
        label.setProperty("class", css_class)
    return label


def open_url(url: str) -> None:
    if url.startswith("https://"):
        QDesktopServices.openUrl(QUrl(url))


def _link_button(tooltip: str) -> QPushButton:
    button = QPushButton()
    button.setProperty("class", "recent")  # themed flat text button (QSS), used as a link
    button.setCursor(Qt.PointingHandCursor)
    button.setToolTip(tooltip)
    return button


class DetailPanel(QWidget):
    openRequested = Signal(object, bool)  # item, as_layer
    openSourcePage = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(PANEL_WIDTH)
        self._item: ImageItem | None = None

        self._hint = plain_label("Select an image to see its details.", "muted")
        self._hint.setWordWrap(True)
        self._hint.setAlignment(Qt.AlignTop | Qt.AlignLeft)

        self._preview = plain_label()
        self._preview.setAlignment(Qt.AlignCenter)
        self._preview.setFixedHeight(PREVIEW_HEIGHT)
        self._title = plain_label()
        self._title.setWordWrap(True)
        font = QFont(self._title.font())
        font.setBold(True)
        self._title.setFont(font)
        self._author = _link_button("Open the author's page")
        self._source = plain_label("", "muted-sm")
        self._license = _link_button("Open the license text")
        self._size = plain_label("", "muted-sm")
        self._author.setProperty("class", "link")  # no side padding: aligned with the title
        self._license.setProperty("class", "link-sm")

        self.open_button = QPushButton("Open as New Document")
        self.open_button.setProperty("class", "primary")
        self.open_button.setToolTip("Download the full image and open it as a new document (Enter)")
        self.open_button.clicked.connect(lambda: self._emit(False))
        self.layer_button = QPushButton("Add as Layer")
        self.layer_button.setToolTip("Download the full image and add it as a layer of the current document")
        self.layer_button.clicked.connect(lambda: self._emit(True))
        self.page_button = QPushButton("Open Source Page")
        self.page_button.setToolTip("Open the image's page in your browser")
        self.page_button.clicked.connect(lambda: self._item and open_url(self._item.page_url))
        self.credit_button = QPushButton("Copy Credit")
        self.credit_button.setToolTip("Copy the attribution text to the clipboard")
        self.credit_button.clicked.connect(self._copy_credit)
        self._author.clicked.connect(lambda: self._item and open_url(self._item.author_url))
        self._license.clicked.connect(lambda: self._item and open_url(self._item.license_url))

        self._body = QWidget()
        body = QVBoxLayout(self._body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(6)
        for widget in (self._preview, self._title, self._author, self._source, self._license, self._size):
            body.addWidget(widget)
        body.addSpacing(8)
        for button in (self.open_button, self.layer_button, self.page_button, self.credit_button):
            body.addWidget(button)
        body.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 0, 0, 0)
        layout.addWidget(self._hint)
        layout.addWidget(self._body, 1)
        self.set_item(None, None)

    def current_item(self) -> ImageItem | None:
        return self._item

    def set_item(self, item: ImageItem | None, pixmap: QPixmap | None) -> None:
        self._item = item
        self._hint.setVisible(item is None)
        self._body.setVisible(item is not None)
        if item is None:
            return
        self._title.setText(item.title or "Untitled")
        self._title.setToolTip(plain_tooltip(item.title))
        author = item.author or "Unknown author"
        elided = self._author.fontMetrics().elidedText(author, Qt.ElideRight, LABEL_WIDTH - 4)
        self._author.setText(elided.replace("&", "&&"))  # "&" would become an Alt shortcut
        self._author.setToolTip(plain_tooltip(f"{author}\nOpen the author's page"))
        self._author.setEnabled(item.author_url.startswith("https://"))
        module = PROVIDERS.get(item.source_id)
        self._source.setText(f"Source: {module.LABEL if module else item.source_id}")
        self._license.setText(f"License: {item.license_name or 'see source'}")
        self._license.setToolTip(plain_tooltip(f"{item.license_name}\nOpen the license text"))
        self.page_button.setEnabled(item.page_url.startswith("https://"))
        self._license.setEnabled(item.license_url.startswith("https://"))
        self._size.setText(f"{item.width} × {item.height} px" if item.width else "Resolution known after download")
        self.set_pixmap(pixmap)

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        if pixmap is None or pixmap.isNull():
            self._preview.setPixmap(QPixmap())
            self._preview.setText("loading…")
            return
        self._preview.setText("")
        ratio = self.devicePixelRatioF()
        target = (self.width() - 12) * ratio, PREVIEW_HEIGHT * ratio
        scaled = pixmap.scaled(int(target[0]), int(target[1]), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        self._preview.setPixmap(scaled)

    def set_busy(self, busy: bool) -> None:
        for button in (self.open_button, self.layer_button):
            button.setEnabled(not busy)

    def _emit(self, as_layer: bool) -> None:
        if self._item is not None:
            self.openRequested.emit(self._item, as_layer)

    def _copy_credit(self) -> None:
        if self._item is not None:
            QGuiApplication.clipboard().setText(self._item.credit_text)


class CreditsDialog(QDialog):
    """File > Image Credits…: the attribution of every explorer image used in the document."""

    def __init__(self, lines: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Image Credits")
        self.resize(560, 320)
        self._text = QPlainTextEdit()
        self._text.setReadOnly(True)
        self._text.setPlainText("\n\n".join(lines) if lines else
                                "No layer of this document comes from the image explorer.")
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        copy = buttons.addButton("Copy All", QDialogButtonBox.ActionRole)
        copy.setEnabled(bool(lines))
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self._text.toPlainText()))
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self._text)
        layout.addWidget(buttons)
