"""Auto-generate Qt widgets from Param dataclasses."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from glitcher.base import BoolParam, EnumParam, FloatParam, IntParam, Param
from glitcher.mask import MASK_PARAMS, is_neutral
from ui.theme import get_theme_manager
from ui.value_slider import ValueSlider

SCRUB_HINT = "Drag to adjust (Shift = fine) · double-click to type · right-click to reset"


class ParamPanel(QWidget):
    """Build a form of widgets for a tuple of Param. Emits on_change(values_dict)."""

    def __init__(
        self,
        params: tuple[Param, ...],
        values: dict[str, Any],
        on_change: Callable[[dict[str, Any]], None],
        description: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._params = params
        self._values = dict(values)
        self._on_change = on_change
        layout = QFormLayout(self)
        # No outer margin here — this panel always lives inside
        # CollapsibleSection's content wrapper, which already pads it.
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setVerticalSpacing(10)
        layout.setHorizontalSpacing(10)
        if description:
            desc_label = QLabel(description)
            desc_label.setWordWrap(True)
            desc_label.setProperty("class", "muted-sm")
            layout.addRow(desc_label)
        for p in params:
            row = self._build_row(p)
            layout.addRow(p.label, row)

    def values(self) -> dict[str, Any]:
        return dict(self._values)

    def _emit(self, name: str, value: Any) -> None:
        self._values = {**self._values, name: value}
        self._on_change(self._values)

    def _build_row(self, p: Param) -> QWidget:
        if isinstance(p, IntParam):
            return self._int_row(p)
        if isinstance(p, FloatParam):
            return self._float_row(p)
        if isinstance(p, EnumParam):
            return self._enum_row(p)
        if isinstance(p, BoolParam):
            return self._bool_row(p)
        raise TypeError(f"unsupported param type: {type(p).__name__}")

    def _int_row(self, p: IntParam) -> QWidget:
        return self._numeric_row(p, integer=True)

    def _float_row(self, p: FloatParam) -> QWidget:
        return self._numeric_row(p, integer=False)

    def _numeric_row(self, p: IntParam | FloatParam, integer: bool) -> QWidget:
        cast = int if integer else float
        slider = ValueSlider(
            p.min,
            p.max,
            cast(self._values.get(p.name, p.default)),
            step=p.step,
            default=p.default,
            integer=integer,
            label=p.label,
            parent=self,
        )
        slider.valueChanged.connect(lambda v: self._emit(p.name, cast(v)))
        tip = f"{p.help}\n\n" if p.help else ""
        slider.setToolTip(f"{tip}{SCRUB_HINT}")
        return slider

    def _enum_row(self, p: EnumParam) -> QWidget:
        combo = QComboBox(self)
        combo.addItems(list(p.options))
        current = str(self._values.get(p.name, p.default))
        if current in p.options:
            combo.setCurrentIndex(p.options.index(current))
        combo.currentTextChanged.connect(lambda v: self._emit(p.name, v))
        if p.help:
            combo.setToolTip(p.help)
        return combo

    def _bool_row(self, p: BoolParam) -> QWidget:
        cb = QCheckBox(self)
        cb.setChecked(bool(self._values.get(p.name, p.default)))
        cb.toggled.connect(lambda v: self._emit(p.name, bool(v)))
        if p.help:
            cb.setToolTip(p.help)
        return cb


def build_step_panel(
    step: Any,
    on_values: Callable[[dict[str, Any]], None],
    on_mask: Callable[[dict[str, Any]], None],
    on_paint_mask: Callable[[bool], None] | None = None,
    parent: QWidget | None = None,
) -> QWidget:
    """The editor for one pipeline step: its effect's parameters, plus a
    collapsible "Mix & Mask" form (see ``glitcher/mask.py``).

    Shared by ``ui/main_window.py`` and ``ui/custom_effect_editor.py`` — both
    edit a step the same way, and keeping one builder avoids the split-brain
    that bit us when the same preview bug had to be fixed twice (D24).

    ``on_paint_mask`` (Stage 5) adds a checkable "Paint Mask" button below
    the mask params — left ``None`` (as ``ui/custom_effect_editor.py`` does:
    its tiny built-in preview has no canvas/brush to paint on) the button
    just doesn't exist, no disabled dead control. The container's
    ``paint_mask_button`` attribute (``None`` if not created) lets the
    caller sync/reset its checked state later, e.g. on Esc.
    """
    from ui.collapsible_section import CollapsibleSection  # local: avoids an import cycle

    container = QWidget(parent)
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    layout.addWidget(
        ParamPanel(
            params=step.effect.params,
            values=step.values,
            on_change=on_values,
            description=step.effect.description,
        )
    )
    mask_content = QWidget()
    mask_content_layout = QVBoxLayout(mask_content)
    mask_content_layout.setContentsMargins(0, 0, 0, 0)
    mask_content_layout.setSpacing(6)
    mask_content_layout.addWidget(ParamPanel(params=MASK_PARAMS, values=step.mask, on_change=on_mask))
    container.paint_mask_button = None
    if on_paint_mask is not None:
        paint_button = QPushButton("Paint Mask")
        paint_button.setCheckable(True)
        paint_button.setChecked(step.mask.get("shape") == "painted")
        paint_button.setToolTip("Paint this step's mask by hand with the brush (Esc to stop)")
        paint_button.setCursor(Qt.PointingHandCursor)
        paint_button.toggled.connect(on_paint_mask)
        mask_content_layout.addWidget(paint_button)
        container.paint_mask_button = paint_button
    mask_section = CollapsibleSection("Mix & Mask", mask_content)
    # Collapsed unless this step actually uses it — an unused section should
    # cost one header row, not half the Parameters panel.
    mask_section.set_expanded(not is_neutral(step.mask))
    layout.addWidget(mask_section)
    layout.addStretch(1)  # Mix & Mask sits right under the parameters, not at the dock's bottom
    return container


class NoStepText(str):
    """The "no step selected" message: EmptyPanel recognises this type (not the wording) and
    offers a clickable "+ Add effect" under it."""


NO_STEP_TEXT = NoStepText("No effect selected. Pick one in the Effects list to tune it, or add one.")


class EmptyPanel(QWidget):
    """A muted hint; for a :class:`NoStepText` also an "+ Add effect" that mirrors, live, the
    enabled state of its owner's own button (document present, not busy) and opens its menu."""

    def __init__(self, message: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)
        label = QLabel(message)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setProperty("class", "muted")
        layout.addWidget(label)
        self._add_button = None
        self._watched = None
        if isinstance(message, NoStepText):
            self._add_button = QPushButton("+ Add effect")
            self._add_button.setCursor(Qt.PointingHandCursor)
            self._add_button.setEnabled(False)
            self._add_button.clicked.connect(self._request_add)
            layout.addWidget(self._add_button, 0, Qt.AlignLeft)
        layout.addStretch(1)

    def _owner(self):
        """The nearest ancestor that can open the add-effect menu (a floating dock is its own window)."""
        w = self.parent()
        while w is not None and not hasattr(w, "_open_add_menu"):
            w = w.parent()
        return w

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        owner = self._owner()
        if self._add_button is None or owner is None or self._watched is owner._add_button:
            return
        # Whoever enables/disables the owner's button (document loaded, busy...) moves ours too.
        # The filter dies with this panel, so no explicit removal.
        self._watched = owner._add_button
        self._watched.installEventFilter(self)
        self._add_button.setEnabled(self._watched.isEnabled())

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt naming)
        if obj is self._watched and event.type() == QEvent.EnabledChange:
            self._add_button.setEnabled(obj.isEnabled())
        return False

    def _request_add(self) -> None:
        owner = self._owner()
        if owner is not None and self._add_button.isEnabled():
            owner._open_add_menu(self._add_button)  # the menu opens under the button that was clicked


class PlaceholderList(QListWidget):
    """A list that paints a muted hint while it has no rows (theme colour read at paint time)."""

    def __init__(self, placeholder: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._placeholder = placeholder
        model = self.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
            signal.connect(self.viewport().update)
        get_theme_manager().changed.connect(self.viewport().update)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        if self.count():
            return
        painter = QPainter(self.viewport())
        painter.setPen(QColor(get_theme_manager().palette.muted))
        painter.drawText(
            self.viewport().rect().adjusted(16, 16, -16, -16),
            Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
            self._placeholder,
        )
        painter.end()
