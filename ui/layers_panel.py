"""Sidebar panel for the document's layer stack — select, reorder, add,
remove, and edit each layer's compositing properties (visibility, opacity,
blend mode, scale, rotation).

Dumb display widget, same shape as ``ui/custom_effects_panel.py``:
``MainWindow`` owns the ``Document`` and pushes state in via
:meth:`set_layers`; this panel only emits signals for user intent, it never
mutates a ``Document``/``Layer`` itself (they're frozen — see
``glitcher/canvas.py``).
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from glitcher.canvas import BLEND_MODES, Layer, layer_scales
from ui.icons import IconButton
from ui.image_qt import array_to_qimage
from ui.value_slider import ValueSlider

EMPTY_TEXT = "No layers yet — open an image, or add one with +."
LAYER_THUMB_SIZE = 36  # logical px
ROW_HEIGHT = 40


def thumb_icon(array: np.ndarray, logical_side: int) -> QIcon:
    """An icon whose long side is ``logical_side`` logical px whatever the array's size: the pixmap
    carries ``array side / logical_side`` as its DPR, so a screen with a higher DPR upscales it
    instead of the render getting any bigger."""
    pixmap = QPixmap.fromImage(array_to_qimage(array))
    pixmap.setDevicePixelRatio(max(array.shape[0], array.shape[1]) / logical_side)
    return QIcon(pixmap)


class LayersPanel(QWidget):
    addRequested = Signal()
    selected = Signal(str)  # layer id
    removeRequested = Signal(str)
    moveRequested = Signal(str, int)  # layer id, delta in Document.layers order (+1 = up/top)
    renameRequested = Signal(str, str)  # layer id, new name
    editTextRequested = Signal(str)  # layer id — double-clicked a text-tool layer (Stage 4)
    visibilityToggled = Signal(str, bool)
    propertyChanged = Signal(str, dict)  # layer id, {opacity/blend_mode/scale/scale_y/rotation: value}

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layers: list[Layer] = []
        self._selected_id: str | None = None
        self._dims = (1.0, 1.0)
        self._updating = False  # guards property widgets while set_layers() refreshes them

        self._list = QListWidget()
        self._list.setAccessibleName("Layers")
        self._list.setIconSize(QSize(LAYER_THUMB_SIZE, LAYER_THUMB_SIZE))
        self._list.itemSelectionChanged.connect(self._on_selection_changed)
        self._list.itemChanged.connect(self._on_item_check)
        self._list.itemDoubleClicked.connect(self._on_item_double_clicked)
        for key in (QKeySequence.Delete, QKeySequence(Qt.Key_Backspace)):
            delete_shortcut = QShortcut(key, self._list)
            delete_shortcut.setContext(Qt.WidgetShortcut)
            delete_shortcut.activated.connect(self._emit_remove)

        self._empty_label = QLabel(EMPTY_TEXT)
        self._empty_label.setProperty("class", "muted")
        self._empty_label.setAlignment(Qt.AlignCenter)
        self._empty_label.setWordWrap(True)

        # Bottom icon row, Photoshop-style: add on the left, delete on the right. Its own widget,
        # not part of this panel's layout: the window docks it below the scroll area, so a short
        # window scrolls the list and the form but never cuts the buttons (QA D4).
        self.button_bar = QWidget()
        row = QHBoxLayout(self.button_bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self._add_button = IconButton("add", "Add image(s) as new layers")
        self._up_button = IconButton("arrow_up", "Raise layer (toward the top of the stack)")
        self._down_button = IconButton("arrow_down", "Lower layer (toward the bottom of the stack)")
        self._remove_button = IconButton("trash", "Delete the selected layer")
        self._remove_button.setProperty("class", "danger")
        self._add_button.clicked.connect(self.addRequested.emit)
        self._up_button.clicked.connect(lambda: self._emit_move(1))
        self._down_button.clicked.connect(lambda: self._emit_move(-1))
        self._remove_button.clicked.connect(self._emit_remove)
        row.addWidget(self._add_button)
        row.addWidget(self._up_button)
        row.addWidget(self._down_button)
        row.addStretch(1)
        row.addWidget(self._remove_button)

        self._opacity_slider = ValueSlider(0, 100, 100, integer=True, suffix="%", label="Layer opacity")
        self._opacity_slider.valueChanged.connect(self._emit_property_change)

        self._blend_combo = QComboBox()
        self._blend_combo.setAccessibleName("Blend mode")
        self._blend_combo.addItems(list(BLEND_MODES))
        self._blend_combo.setToolTip("Blend mode — how this layer mixes with the layers below")
        self._blend_combo.currentTextChanged.connect(self._emit_property_change)

        self._w_slider = ValueSlider(5, 1000, 100, integer=True, default=100, suffix="%", label="Layer width")
        self._w_slider.setToolTip("Layer width (percent of the original)")
        self._h_slider = ValueSlider(5, 1000, 100, integer=True, default=100, suffix="%", label="Layer height")
        self._h_slider.setToolTip("Layer height (percent of the original)")
        self._link_button = IconButton("link", "Keep the proportions: width and height change together")
        self._link_button.setCheckable(True)
        self._link_button.setChecked(True)
        self._w_slider.valueChanged.connect(lambda _v: self._on_dimension_changed(width=True))
        self._h_slider.valueChanged.connect(lambda _v: self._on_dimension_changed(width=False))

        self._angle_slider = ValueSlider(-180, 180, 0, integer=True, default=0, suffix="°", label="Layer rotation")
        self._angle_slider.setToolTip("Layer rotation (counter-clockwise)")
        self._angle_slider.valueChanged.connect(self._emit_property_change)

        size_row = QHBoxLayout()
        size_row.setSpacing(4)
        size_row.addWidget(self._w_slider, 1)
        size_row.addWidget(self._link_button)
        size_row.addWidget(self._h_slider, 1)

        form = QFormLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        form.addRow("Blend", self._blend_combo)
        form.addRow("Opacity", self._opacity_slider)
        form.addRow("W · H", size_row)
        form.addRow("Angle", self._angle_slider)
        self._property_widgets = [
            self._opacity_slider,
            self._blend_combo,
            self._w_slider,
            self._h_slider,
            self._link_button,
            self._angle_slider,
        ]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(form)
        layout.addWidget(self._list, 1)
        layout.addWidget(self._empty_label, 1)
        self.set_layers([], None)  # the empty state: form disabled, hint visible, row buttons off

    # ------------------------------------------------------------- state in

    def set_layers(
        self, layers: list[Layer], selected_id: str | None, thumbnails: dict[str, np.ndarray] | None = None
    ) -> None:
        self._layers = layers
        self._selected_id = selected_id

        self._list.blockSignals(True)
        self._list.clear()
        # Photoshop convention: the topmost layer (last in Document.layers,
        # painted last) is shown first in the panel.
        displayed = list(reversed(layers))
        for layer in displayed:
            item = QListWidgetItem(layer.name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if layer.visible else Qt.Unchecked)
            item.setData(Qt.UserRole, layer.id)
            item.setSizeHint(QSize(0, ROW_HEIGHT))
            if thumbnails is not None:
                thumb = thumbnails.get(layer.id)
                if thumb is not None:
                    item.setIcon(thumb_icon(thumb, LAYER_THUMB_SIZE))
            self._list.addItem(item)
            if layer.id == selected_id:
                item.setSelected(True)
        self._list.blockSignals(False)

        selected = next((l for l in layers if l.id == selected_id), None)
        self._updating = True
        self._set_property_widgets_enabled(selected is not None)
        if selected is not None:
            self._opacity_slider.setValue(round(selected.opacity * 100))
            self._blend_combo.setCurrentText(selected.blend_mode)
            self._show_transform(selected)
        self._updating = False

        has_layers = bool(layers)
        self._list.setVisible(has_layers)
        self._empty_label.setVisible(not has_layers)
        display_index = next((i for i, l in enumerate(displayed) if l.id == selected_id), None)
        self._up_button.setEnabled(display_index is not None and display_index > 0)
        self._down_button.setEnabled(display_index is not None and display_index < len(displayed) - 1)
        self._remove_button.setEnabled(display_index is not None)

    def update_transform(self, layer: Layer) -> None:
        """Follow a transform done elsewhere (Free Transform) without rebuilding
        the list; no property signal is emitted."""
        if layer.id != self._selected_id:
            return
        self._layers = [layer if l.id == layer.id else l for l in self._layers]
        self._updating = True
        self._show_transform(layer)
        self._updating = False

    def _show_transform(self, layer: Layer) -> None:
        sx, sy = layer_scales(layer)
        self._dims = (sx, sy)  # what the link keeps in proportion
        self._w_slider.setValue(round(sx * 100))
        self._h_slider.setValue(round(sy * 100))
        self._angle_slider.setValue(((round(layer.rotation) + 180) % 360) - 180)

    def _on_dimension_changed(self, width: bool) -> None:
        """W/H sliders: while the link is on, the other one keeps the ratio the
        layer had before this change."""
        if self._updating:
            return
        if self._link_button.isChecked():
            sx, sy = self._dims
            old, other = (sx, sy) if width else (sy, sx)
            new = (self._w_slider if width else self._h_slider).value() / 100.0
            target = self._h_slider if width else self._w_slider
            self._updating = True
            target.setValue(round(other * new / old * 100))
            self._updating = False
        self._dims = (self._w_slider.value() / 100.0, self._h_slider.value() / 100.0)
        self._emit_property_change()

    def update_thumbnails(self, thumbnails: dict[str, np.ndarray]) -> None:
        """Refresh icons in place, without rebuilding the list (Stage 7.2) —
        called on every render tick as the pipeline changes, so it must not
        pay for a full ``set_layers`` (item recreation, selection restore)
        each time. Same ``blockSignals`` pattern as the Steps list, and for
        the same reason: ``QListWidgetItem.setIcon`` emits ``itemChanged``
        like a checkbox toggle would (D28)."""
        self._list.blockSignals(True)
        for i in range(self._list.count()):
            item = self._list.item(i)
            thumb = thumbnails.get(item.data(Qt.UserRole))
            if thumb is not None:
                item.setIcon(thumb_icon(thumb, LAYER_THUMB_SIZE))
        self._list.blockSignals(False)

    # ----------------------------------------------------------- state out

    def _on_selection_changed(self) -> None:
        items = self._list.selectedItems()
        if items:
            self.selected.emit(items[0].data(Qt.UserRole))

    def _on_item_check(self, item: QListWidgetItem) -> None:
        self.visibilityToggled.emit(item.data(Qt.UserRole), item.checkState() == Qt.Checked)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        layer_id = item.data(Qt.UserRole)
        layer = next((l for l in self._layers if l.id == layer_id), None)
        if layer is not None and layer.text_spec is not None:
            # A text-tool layer (Stage 4) re-opens the text dialog instead
            # of the plain rename prompt — its name is derived from the
            # text anyway.
            self.editTextRequested.emit(layer_id)
            return
        current = layer.name if layer is not None else ""
        name, ok = QInputDialog.getText(self, "Rename layer", "Name:", text=current)
        if ok and name.strip():
            self.renameRequested.emit(layer_id, name.strip())

    def _emit_move(self, delta: int) -> None:
        if self._selected_id is not None:
            self.moveRequested.emit(self._selected_id, delta)

    def _emit_remove(self) -> None:
        if self._selected_id is not None:
            self.removeRequested.emit(self._selected_id)

    def _emit_property_change(self, *_args) -> None:
        if self._updating or self._selected_id is None:
            return
        self.propertyChanged.emit(
            self._selected_id,
            {
                "opacity": self._opacity_slider.value() / 100.0,
                "blend_mode": self._blend_combo.currentText(),
                "scale": self._w_slider.value() / 100.0,
                "scale_y": self._scale_y_or_none(),
                "rotation": float(self._angle_slider.value()) % 360,
            },
        )

    def _scale_y_or_none(self) -> float | None:
        w, h = self._w_slider.value(), self._h_slider.value()
        return None if w == h else h / 100.0

    def _set_property_widgets_enabled(self, enabled: bool) -> None:
        for widget in self._property_widgets:
            widget.setEnabled(enabled)
