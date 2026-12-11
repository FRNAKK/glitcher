"""Dialog for creating/editing a Text-tool layer (Stage 4, plan 4.3).

Rasterization uses ``QPainter`` on a ``QImage`` — system fonts, no .ttf
files to bundle or search for.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFontComboBox,
    QFormLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from ui.value_slider import ValueSlider

DEFAULT_TEXT_SPEC: dict = {
    "text": "Text",
    "font": "",  # "" = Qt's default application font
    "size": 48,
    "color": "#ffffff",
    "align": "left",
}

_ALIGN_FLAGS = {"left": Qt.AlignLeft, "center": Qt.AlignHCenter, "right": Qt.AlignRight}


def _relative_luminance(color: QColor) -> float:
    """WCAG 2 relative luminance of an sRGB color."""
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(color.redF()) + 0.7152 * lin(color.greenF()) + 0.0722 * lin(color.blueF())


def readable_ink(color: QColor) -> str:
    """Black or white, whichever has the higher WCAG contrast against ``color``."""
    lum = _relative_luminance(color)
    return "#000000" if (lum + 0.05) / 0.05 >= 1.05 / (lum + 0.05) else "#ffffff"


class TextLayerDialog(QDialog):
    """Create a new text layer, or (``spec`` given) re-edit an existing one."""

    def __init__(self, spec: dict | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Text Layer")
        spec = {**DEFAULT_TEXT_SPEC, **(spec or {})}

        self._text_edit = QPlainTextEdit(spec["text"])
        self._text_edit.setMinimumHeight(80)
        self._text_edit.setTabChangesFocus(True)  # Tab leaves the box instead of typing a tab
        self._text_edit.setAccessibleName("Text")
        self._font_combo = QFontComboBox()
        self._font_combo.setAccessibleName("Font")
        if spec["font"]:
            self._font_combo.setCurrentFont(QFont(spec["font"]))
        self._size_spin = ValueSlider(4, 800, spec["size"], integer=True, default=DEFAULT_TEXT_SPEC["size"],
                                      suffix=" px", label="Text size")
        self._align_combo = QComboBox()
        self._align_combo.setAccessibleName("Text alignment")
        self._align_combo.addItems(["left", "center", "right"])
        self._align_combo.setCurrentText(spec["align"])
        self._color = QColor(spec["color"])
        self._color_button = QPushButton()
        self._color_button.setCursor(Qt.PointingHandCursor)
        self._color_button.setAccessibleName("Text color")
        self._update_color_button()
        self._color_button.clicked.connect(self._pick_color)

        form = QFormLayout()
        form.addRow("Text", self._text_edit)
        form.addRow("Font", self._font_combo)
        form.addRow("Size", self._size_spin)
        form.addRow("Alignment", self._align_combo)
        form.addRow("Color", self._color_button)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _update_color_button(self) -> None:
        self._color_button.setText(self._color.name())
        # the user's own color, not a theme one — and the label contrasts with it, not with the theme
        ink = readable_ink(self._color)
        self._color_button.setStyleSheet(f"background: {self._color.name()}; color: {ink};")
        self._color_button.setAccessibleDescription(f"current color {self._color.name()}")

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(self._color, self, "Text color")
        if color.isValid():
            self._color = color
            self._update_color_button()

    def spec(self) -> dict:
        return {
            "text": self._text_edit.toPlainText(),
            "font": self._font_combo.currentFont().family(),
            "size": self._size_spin.value(),
            "color": self._color.name(),
            "align": self._align_combo.currentText(),
        }


def rasterize_text(spec: dict) -> np.ndarray:
    """Rasterize a text spec (see ``DEFAULT_TEXT_SPEC``) into an
    ``(H, W, 4)`` uint8 RGBA array — the layer bounding box, an 8px margin
    on every side."""
    font = QFont(spec["font"]) if spec["font"] else QFont()
    font.setPixelSize(max(1, int(spec["size"])))
    metrics = QFontMetrics(font)
    align = _ALIGN_FLAGS.get(spec["align"], Qt.AlignLeft)
    text = spec["text"] or " "
    text_rect = metrics.boundingRect(0, 0, 4000, 4000, align | Qt.TextWordWrap, text)

    margin = 8
    w = max(1, text_rect.width() + margin * 2)
    h = max(1, text_rect.height() + margin * 2)
    image = QImage(w, h, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setFont(font)
    painter.setPen(QColor(spec["color"]))
    inner = image.rect().adjusted(margin, margin, -margin, -margin)
    painter.drawText(inner, align | Qt.TextWordWrap, text)
    painter.end()
    return _qimage_to_rgba_array(image)


def _qimage_to_rgba_array(image: QImage) -> np.ndarray:
    image = image.convertToFormat(QImage.Format_RGBA8888)
    w, h = image.width(), image.height()
    buf = np.frombuffer(image.constBits(), dtype=np.uint8, count=h * w * 4).reshape(h, w, 4)
    return np.array(buf)


def layer_name_from_text(text: str) -> str:
    """First few words of the text, for the new layer's name."""
    words = text.strip().split()
    name = " ".join(words[:4])
    return name or "Text"
