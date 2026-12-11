"""A small modal dialog for the export knobs shared by Save Image As… and
Batch Export: format + filename suffix (batch only — Save Image As… already
picks a format via its file dialog), JPEG/WebP quality, an optional resize
cap, and (Save Image As… only) exporting every layer as its own extra file.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QWidget,
)

from ui import settings
from ui.export_options import ExportOptions
from ui.value_slider import ValueSlider

_METADATA_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}  # formats save_image can tag with EXIF
_QUALITY_EXTENSIONS = {".jpg", ".jpeg", ".webp"}
_FORMAT_CHOICES = (
    (".png", "PNG"),
    (".jpg", "JPEG"),
    (".webp", "WebP"),
    (".tiff", "TIFF"),
)


def default_extension() -> str:
    """The user's preferred export format (Settings ▸ Export) as a ".ext"."""
    return "." + settings.get("export/default_format")


class ExportOptionsDialog(QDialog):
    def __init__(
        self,
        extension: str | None = None,
        *,
        layer_count: int = 0,
        suffix: str | None = None,
        metadata_source: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """``extension=None`` means "let the user pick a format" (Batch
        Export, which has no filename of its own yet) — pass a concrete
        extension (e.g. from an already-chosen Save-As filename) otherwise.
        ``suffix`` only makes sense alongside ``extension=None`` (batch)."""
        super().__init__(parent)
        self.setWindowTitle("Export Options")

        layout = QFormLayout(self)

        self._format_combo: QComboBox | None = None
        self._suffix_edit: QLineEdit | None = None
        if extension is None:
            self._format_combo = QComboBox()
            self._format_combo.setAccessibleName("Export format")
            for ext, label in _FORMAT_CHOICES:
                self._format_combo.addItem(label, ext)
            self._format_combo.setCurrentIndex(max(0, self._format_combo.findData(default_extension())))
            self._format_combo.currentIndexChanged.connect(lambda _index: self._refresh_quality_enabled())
            layout.addRow("Format:", self._format_combo)

            self._suffix_edit = QLineEdit(suffix or "_glitched")
            layout.addRow("Filename suffix:", self._suffix_edit)

        self._fixed_extension = extension
        self._quality_spin = ValueSlider(1, 100, settings.get("export/jpeg_quality"), integer=True, label="JPEG quality")
        layout.addRow("Quality:", self._quality_spin)
        self._refresh_quality_enabled()

        # 0 = original size
        self._resize_spin = ValueSlider(0, 100_000, 0, integer=True, default=0, suffix=" px", label="Resize longest side")
        self._resize_spin.setToolTip("Longest side in pixels; 0 keeps the original size")
        layout.addRow("Resize to:", self._resize_spin)

        self._layers_checkbox = QCheckBox("Also export each layer separately")
        self._layers_checkbox.setEnabled(layer_count > 1)
        if layer_count > 1:
            layout.addRow(self._layers_checkbox)

        self._metadata_checkbox = QCheckBox("Keep EXIF metadata (camera, date, GPS location)")
        self._metadata_checkbox.setChecked(settings.get("export/keep_metadata"))
        self._metadata_checkbox.setToolTip("Off: the file carries no metadata, not even the GPS position.")
        offered = extension is not None and metadata_source is not None and extension.lower() in _METADATA_EXTENSIONS
        self._metadata_source = metadata_source if offered else None  # a hidden checkbox never opts in
        if offered:
            layout.addRow(self._metadata_checkbox)

        self._overwrite_checkbox = QCheckBox("Overwrite existing files")
        self._overwrite_checkbox.setToolTip("Off: a taken name gets _1, _2… instead of being replaced.")
        if extension is None:
            layout.addRow(self._overwrite_checkbox)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _current_extension(self) -> str:
        if self._format_combo is not None:
            return self._format_combo.currentData()
        return self._fixed_extension

    def _refresh_quality_enabled(self) -> None:
        self._quality_spin.setEnabled(self._current_extension().lower() in _QUALITY_EXTENSIONS)

    def extension(self) -> str | None:
        """The chosen output format, or ``None`` if this dialog didn't offer
        a choice (a fixed extension was passed in — Save Image As… mode)."""
        return self._format_combo.currentData() if self._format_combo is not None else None

    def suffix(self) -> str | None:
        return self._suffix_edit.text() if self._suffix_edit is not None else None

    def options(self) -> ExportOptions:
        return ExportOptions(
            quality=int(self._quality_spin.value()) if self._quality_spin.isEnabled() else None,
            resize_max_side=int(self._resize_spin.value()) or None,
            export_layers_separately=self._layers_checkbox.isChecked(),
            overwrite=self._overwrite_checkbox.isChecked(),
            metadata_source=self._metadata_source if self._metadata_checkbox.isChecked() else None,
        )
