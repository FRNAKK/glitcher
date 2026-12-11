"""A compact "scrub" field for one numeric value — the Blender/Affinity idiom.

One widget instead of slider + spinbox: a filled bar shows where the value
sits in its range, the number is printed on it. Drag horizontally to scrub
(hold Shift for 10x finer), click to jump, double-click to type an exact
value, right-click to reset to the default. Arrow keys nudge by one step.

Colors are read from the theme at paint time and the widget repaints on a
theme switch (constraint 7 in CLAUDE.md: hand-painted colors must subscribe).
"""

from __future__ import annotations


from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLineEdit, QSizePolicy, QWidget

from ui.theme import get_theme_manager
from ui.theme_tokens import RADIUS

FINE_FACTOR = 0.1  # Shift-drag precision
DRAG_THRESHOLD_PX = 3  # below this, a press+release is a click, not a scrub
HEIGHT = 26
MAX_DECIMALS = 3


def decimals_for(*numbers: float) -> int:
    """Decimals needed to show every one of ``numbers`` exactly (capped):
    (1, 10) → 0, (0.05, 0.5) → 2. Fed the step, min and default, so the
    default a user sees is never rounded away."""
    needed = 0
    for number in numbers:
        fraction = f"{abs(number):.{MAX_DECIMALS}f}".split(".")[1].rstrip("0")
        needed = max(needed, len(fraction))
    return needed


def clamp_round(value: float, minimum: float, maximum: float, decimals: int) -> float:
    """Clamp to the range and round to the displayed precision — no snapping
    to a step grid, which could silently move an off-grid default."""
    return round(min(max(value, minimum), maximum), decimals)


def fill_span(value: float, minimum: float, maximum: float) -> tuple[float, float]:
    """The (start, end) fractions of the bar to fill for ``value``."""
    span = maximum - minimum
    if span <= 0:
        return 0.0, 0.0
    at = (value - minimum) / span
    origin = (0 - minimum) / span if minimum < 0 < maximum else 0.0
    return min(origin, at), max(origin, at)


def scrub(start: float, dx: float, width: float, minimum: float, maximum: float, fine: bool) -> float:
    """Value after dragging ``dx`` pixels from ``start``: the full widget width
    spans the full range (10x less with ``fine``)."""
    if width <= 0:
        return start
    delta = (dx / width) * (maximum - minimum)
    return start + delta * (FINE_FACTOR if fine else 1.0)


class ValueSlider(QWidget):
    valueChanged = Signal(float)

    def __init__(
        self,
        minimum: float,
        maximum: float,
        value: float,
        *,
        step: float = 1,
        default: float | None = None,
        integer: bool = False,
        suffix: str = "",
        label: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._min = minimum
        self._max = maximum
        self._step = step
        self._integer = integer
        self._default = value if default is None else default
        self._decimals = 0 if integer else decimals_for(step, minimum, self._default)
        self._suffix = suffix
        self._value = clamp_round(value, minimum, maximum, self._decimals)
        self._press_x: float | None = None
        self._press_value = self._value
        self._scrubbing = False

        self.setFixedHeight(HEIGHT)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.SizeHorCursor)
        if label:
            self.setAccessibleName(label)
        self._sync_accessible()
        self._editor = QLineEdit(self)
        self._editor.hide()
        self._editor.setAccessibleName(f"{label} value" if label else "Value")
        self._editor.setAlignment(Qt.AlignCenter)
        self._editor.editingFinished.connect(self._commit_editor)
        get_theme_manager().changed.connect(self.update)

    # ------------------------------------------------------------ value API

    def value(self) -> float:
        return int(self._value) if self._integer else self._value

    def setValue(self, value: float) -> None:  # noqa: N802 (Qt naming)
        self._set(value, emit=False)

    def _set(self, value: float, emit: bool = True) -> None:
        new = clamp_round(value, self._min, self._max, self._decimals)
        if new == self._value:
            return
        self._value = new
        self._sync_accessible()
        self.update()
        if emit:
            self.valueChanged.emit(self.value())

    def _sync_accessible(self) -> None:
        """A screen reader reads the painted number from here, not from the pixels."""
        self.setAccessibleDescription(f"{self.text()}, range {self._min:g} to {self._max:g}")

    def text(self) -> str:
        if self._integer:
            return f"{int(self._value)}{self._suffix}"
        return f"{self._value:.{self._decimals}f}{self._suffix}"

    # ------------------------------------------------------------- painting

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        palette = get_theme_manager().palette
        painter = QPainter(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        enabled = self.isEnabled()
        focused = self.hasFocus()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(QPen(QColor(palette.focus if focused else palette.border_strong), 2 if focused else 1))
        painter.setBrush(QColor(palette.bg))
        painter.drawRoundedRect(rect, RADIUS, RADIUS)

        # Fill from zero when the range straddles it (a signed offset reads
        # left/right of center), from the minimum otherwise. Clipped to the rounded field.
        start, end = fill_span(self._value, self._min, self._max)
        fill = QColor(palette.accent if enabled else palette.muted)
        fill.setAlphaF(0.22)
        inner = rect.adjusted(1, 1, -1, -1)
        clip = QPainterPath()
        clip.addRoundedRect(inner, RADIUS - 1, RADIUS - 1)
        painter.save()
        painter.setClipPath(clip)
        painter.setPen(Qt.NoPen)
        painter.setBrush(fill)
        painter.drawRect(QRectF(inner.left() + inner.width() * start, inner.top(), inner.width() * (end - start), inner.height()))
        painter.restore()

        painter.setPen(QColor(palette.text if enabled else palette.muted))
        painter.drawText(rect, Qt.AlignCenter, self.text())
        painter.end()

    # ---------------------------------------------------------------- mouse

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.button() == Qt.RightButton:
            self._set(self._default)
            return
        if event.button() == Qt.LeftButton:
            self._press_x = event.position().x()
            self._press_value = self._value
            self._scrubbing = False

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._press_x is None:
            return
        dx = event.position().x() - self._press_x
        if not self._scrubbing and abs(dx) < DRAG_THRESHOLD_PX:
            return
        self._scrubbing = True
        fine = bool(event.modifiers() & Qt.ShiftModifier)
        self._set(scrub(self._press_value, dx, self.width(), self._min, self._max, fine))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._press_x is not None and not self._scrubbing and event.button() == Qt.LeftButton:
            fraction = event.position().x() / max(1, self.width())
            self._set(self._min + fraction * (self._max - self._min))
        self._press_x = None
        self._scrubbing = False

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._editor.setText(self.text().removesuffix(self._suffix))
        self._editor.setGeometry(self.rect())
        self._editor.show()
        self._editor.setFocus()
        self._editor.selectAll()

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        event.ignore()  # let the panel's scroll area scroll; no accidental edits

    # ------------------------------------------------------------- keyboard

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        nudges = {Qt.Key_Left: -1, Qt.Key_Down: -1, Qt.Key_Right: 1, Qt.Key_Up: 1}
        if event.key() in nudges:
            factor = FINE_FACTOR if event.modifiers() & Qt.ShiftModifier and not self._integer else 1
            self._set(self._value + nudges[event.key()] * self._step * factor)
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.mouseDoubleClickEvent(event)
            return
        super().keyPressEvent(event)

    def _commit_editor(self) -> None:
        if not self._editor.isVisible():
            return
        text = self._editor.text().strip().replace(",", ".")
        self._editor.hide()
        try:
            self._set(float(text))
        except ValueError:
            pass  # not a number: keep the current value, like any spinbox would
        self.setFocus()
