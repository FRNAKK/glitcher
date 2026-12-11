"""Shared bits of the selection tools (Marquee, Ellipse Marquee, Lasso)."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPen

from ui.tools.base import ToolContext

DRAG_THRESHOLD_PX = 4.0  # screen pixels: a shorter press-release is a click


def mode_from_modifiers(modifiers) -> str:
    """Photoshop: Shift adds, Alt subtracts, Shift+Alt intersects."""
    shift, alt = bool(modifiers & Qt.ShiftModifier), bool(modifiers & Qt.AltModifier)
    if shift and alt:
        return "intersect"
    return "add" if shift else "subtract" if alt else "replace"


def rubber_pen(view) -> QPen:
    pen = QPen(QColor(view.palette.accent), 1.0, Qt.DashLine)
    pen.setCosmetic(True)
    return pen


class ModifierTracker:
    """Which of Shift/Alt keep their *drag* meaning (constrain / from centre).

    A modifier held at press only picks the combine mode; it starts to also
    constrain once it has been released and pressed again, as in Photoshop."""

    def __init__(self) -> None:
        self.start = Qt.NoModifier
        self._released: set[str] = set()

    def reset(self, modifiers) -> None:
        self.start = modifiers
        self._released = set()

    def update(self, modifiers) -> tuple[bool, bool]:
        """``(shift_active, alt_active)`` for the current event."""
        out = []
        for name, flag in (("shift", Qt.ShiftModifier), ("alt", Qt.AltModifier)):
            held = bool(modifiers & flag)
            if not held:
                self._released.add(name)
            out.append(held and (not (self.start & flag) or name in self._released))
        return out[0], out[1]


def commit(ctx: ToolContext, raster, mode: str, is_click: bool) -> None:
    """Apply a finished gesture. A bare click with the replace mode deselects."""
    if not is_click:
        ctx.apply_selection(raster, mode)
        return
    size = ctx.document_size()
    if mode == "replace" and size is not None:
        ctx.apply_selection(np.zeros((size[1], size[0]), dtype=np.uint8), "replace")
