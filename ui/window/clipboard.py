"""Edit ▸ Copy / Copy Merged / Paste / Paste as New Document (D2).

A mixin of :class:`ui.main_window.MainWindow` (D55). Clipboard images are
untrusted input: size is checked before any conversion and every failure is a
``ClipboardImageError`` with a message meant for the user.
"""

from __future__ import annotations

import logging

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QAction, QGuiApplication, QImage, QImageReader
from PySide6.QtWidgets import QMessageBox

from glitcher import snapshot_document
from glitcher.canvas import Document, Layer, add_layer, find_layer, render_document
from ui.image_qt import array_to_qimage
from ui.workers import ToolOpWorker

logger = logging.getLogger(__name__)

MAX_PIXELS = 64_000_000  # ~8000x8000: bigger clipboard images are refused, not converted
NO_IMAGE_MESSAGE = (
    "There is no image on the clipboard. (Copied files are not pasted: use File ▸ Open.)"
)


class ClipboardImageError(ValueError):
    """The clipboard image cannot be used; ``str(error)`` is user-facing."""


def qimage_to_array(image: QImage) -> np.ndarray:
    """A QImage as an owned (H, W, 4) uint8 RGBA array, honoring row padding."""
    if image.isNull():
        raise ClipboardImageError("The clipboard image could not be decoded (unsupported or corrupt data).")
    width, height = image.width(), image.height()
    if width * height > MAX_PIXELS:
        raise _too_large(width, height)
    rgba = image.convertToFormat(QImage.Format_RGBA8888)  # un-premultiplies too
    if rgba.isNull():
        raise ClipboardImageError("The clipboard image format is not supported.")
    stride = rgba.bytesPerLine()
    flat = np.frombuffer(rgba.constBits(), dtype=np.uint8, count=stride * height)
    return flat.reshape(height, stride)[:, : width * 4].reshape(height, width, 4).copy()


def _too_large(width: int, height: int) -> ClipboardImageError:
    return ClipboardImageError(
        f"The clipboard image is too large ({width}×{height} px, limit {MAX_PIXELS // 1_000_000} megapixels)."
    )


def peek_size(mime) -> tuple[int, int] | None:
    """The encoded image's size from its header alone (no pixel decode), or None."""
    for fmt in mime.formats():
        if fmt.startswith("image/"):
            data = QByteArray(mime.data(fmt))
            buffer = QBuffer(data)
            if buffer.open(QIODevice.ReadOnly):
                size = QImageReader(buffer).size()
                if size.isValid():
                    return size.width(), size.height()
    return None


def read_clipboard_qimage(clipboard) -> QImage:
    """Decode the clipboard image (GUI thread), refusing oversized ones before the decode when
    the header says so. The heavy RGBA conversion is ``qimage_to_array``, run on a worker."""
    mime = clipboard.mimeData()
    if mime is None or not mime.hasImage():
        raise ClipboardImageError(NO_IMAGE_MESSAGE)
    size = peek_size(mime)
    if size is not None and size[0] * size[1] > MAX_PIXELS:
        raise _too_large(*size)
    image = clipboard.image()
    if image.isNull():
        raise ClipboardImageError("The clipboard image could not be decoded (unsupported or corrupt data).")
    return image


class ClipboardMixin:
    def _build_clipboard_actions(self) -> None:
        """Before the menus and the keymap place these actions."""
        for attr, label, tip, slot in (
            ("copy_action", "Copy", "Copy the selected layer's pixels to the clipboard", self._on_copy_layer),
            ("copy_merged_action", "Copy Merged", "Copy the whole rendered document to the clipboard",
             self._on_copy_merged),
            ("paste_action", "Paste", "Paste the clipboard image as a new layer", self._on_paste),
            ("paste_new_document_action", "Paste as New Document", "Open the clipboard image as a new document",
             self._on_paste_new_document),
        ):
            act = QAction(label, self)
            act.setStatusTip(tip)
            act.triggered.connect(slot)
            setattr(self, attr, act)
        QGuiApplication.clipboard().dataChanged.connect(self._refresh_clipboard_actions)
        # Busy, document/selection and explorer changes already funnel through these three;
        # wrap them on the instance (their files belong to other work packages) so the
        # enabled state follows without opening a menu.
        for name in ("_set_busy", "_update_layer_actions", "_on_central_changed"):
            setattr(self, name, self._then_refresh_clipboard(getattr(self, name)))

    def _then_refresh_clipboard(self, original):
        def wrapper(*args, **kwargs):
            result = original(*args, **kwargs)
            self._refresh_clipboard_actions()
            return result
        return wrapper

    # ------------------------------------------------------------ enabling

    def _clipboard_blocker(self, kind: str) -> str | None:
        """Why ``kind`` (copy/merged/paste/new) cannot run now, or None. The one
        source for both the actions' enabled state and the handlers."""
        if self._busy:
            return "Wait for the running operation to finish"
        if self._explorer_active():
            return "Close the explorer first"
        layers = self._document.layers if self._document is not None else []
        if kind == "copy" and (not layers or self._selected_layer_id is None):
            return "Nothing to copy: select a layer first"
        if kind == "merged" and not layers:
            return "Nothing to copy: open an image first"
        if kind in ("paste", "new"):
            mime = QGuiApplication.clipboard().mimeData()
            if mime is None or not mime.hasImage():
                return NO_IMAGE_MESSAGE
        return None

    def _refresh_clipboard_actions(self) -> None:
        for attr, kind in (("copy_action", "copy"), ("copy_merged_action", "merged"),
                           ("paste_action", "paste"), ("paste_new_document_action", "new")):
            getattr(self, attr).setEnabled(self._clipboard_blocker(kind) is None)

    # ---------------------------------------------------------------- copy

    def _on_copy_layer(self) -> None:
        reason = self._clipboard_blocker("copy")
        if reason:
            self.statusBar().showMessage(reason, 4000)
            return
        layer = find_layer(self._document, self._selected_layer_id)
        pixels = self._layer_sources.get(layer.id, layer.source)
        QGuiApplication.clipboard().setImage(array_to_qimage(pixels))
        self.statusBar().showMessage(f"Copied layer '{layer.name}' ({pixels.shape[1]}×{pixels.shape[0]})", 4000)

    def _on_copy_merged(self) -> None:
        reason = self._clipboard_blocker("merged")
        if reason:
            self.statusBar().showMessage(reason, 4000)
            return
        document = snapshot_document(self._document)
        self._set_busy(True)
        worker = ToolOpWorker(lambda: render_document(document, scale=1.0), self)
        worker.succeeded.connect(self._on_copy_merged_done)
        worker.failed.connect(self._on_copy_merged_failed)
        self._active_worker = worker
        self.statusBar().showMessage("Rendering for the clipboard…")
        worker.start()

    def _on_copy_merged_done(self, pixels) -> None:
        self._finish_busy()
        QGuiApplication.clipboard().setImage(array_to_qimage(pixels))
        self.statusBar().showMessage(f"Copied the document ({pixels.shape[1]}×{pixels.shape[0]})", 4000)

    def _on_copy_merged_failed(self, message: str) -> None:
        self._finish_busy()
        QMessageBox.critical(self, "Copy failed", message)

    # --------------------------------------------------------------- paste

    def _read_clipboard_async(self, kind: str, then) -> None:
        """Decode on the GUI thread (the platform requires it), convert off it (vincolo 6),
        then call ``then(pixels)`` back on the GUI thread."""
        reason = self._clipboard_blocker(kind)
        if reason:
            self.statusBar().showMessage(reason, 4000)
            return
        try:
            image = read_clipboard_qimage(QGuiApplication.clipboard())
        except ClipboardImageError as exc:
            QMessageBox.warning(self, "Paste", str(exc))
            return
        self._set_busy(True)
        worker = ToolOpWorker(lambda: qimage_to_array(image), self)
        worker.succeeded.connect(lambda pixels: self._on_clipboard_converted(pixels, then))
        worker.failed.connect(self._on_clipboard_convert_failed)
        self._active_worker = worker
        worker.start()

    def _on_clipboard_converted(self, pixels, then) -> None:
        self._finish_busy()
        then(pixels)

    def _on_clipboard_convert_failed(self, message: str) -> None:
        self._finish_busy()
        QMessageBox.warning(self, "Paste", message)

    def _on_paste(self) -> None:
        self._read_clipboard_async("paste", self._paste_as_layer)

    def _paste_as_layer(self, pixels: np.ndarray) -> None:
        self._end_live_edit()
        height, width = pixels.shape[:2]
        if self._document is None or not self._document.layers:
            layer = Layer(source=pixels, name="Pasted")
            document = Document.from_layer(layer)
            fresh = True
        else:  # centered on the canvas, like Photoshop
            layer = Layer(source=pixels, name="Pasted",
                          x=(self._document.width - width) // 2, y=(self._document.height - height) // 2)
            document = add_layer(self._document, layer)
            fresh = False
        self._layer_sources[layer.id] = pixels
        self._document = document
        self._select_layer(layer.id)
        if fresh:
            self._preview.reset_view()
        self.statusBar().showMessage(f"Pasted a {width}×{height} layer", 4000)
        self._set_history_label("Paste")
        self._render_preview()

    def _on_paste_new_document(self) -> None:
        if self._document is not None and not self._confirm_discard_document("pasting a new document"):
            return
        self._read_clipboard_async("new", self._adopt_pasted_document)

    def _adopt_pasted_document(self, pixels: np.ndarray) -> None:
        """Replace the document like an open does — but it stays "unsaved" (no snapshot reset):
        pasted pixels exist nowhere on disk, so autosave and the quit prompt must still see them."""
        self._end_live_edit()
        layer = Layer(source=pixels, name="Pasted")
        self._layer_sources[layer.id] = pixels
        self._document = Document.from_layer(layer)
        self._project_path = None
        self._update_title()
        self._select_layer(layer.id)  # resets the step selection, steps list and parameter panel
        self._preview.reset_view()
        self.statusBar().showMessage(f"New document {pixels.shape[1]}×{pixels.shape[0]} from the clipboard", 4000)
        self._reset_history("Paste as New Document")
        self._render_preview()
