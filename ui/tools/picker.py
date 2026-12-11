"""Color picker (contagocce) — samples from the *composited* preview
(effects included, what the artist actually sees), not a layer's own source
pixels, per plan 4.3.
"""

from __future__ import annotations

from PySide6.QtCore import Qt

from ui.tools.base import CanvasTool, ToolContext


class PickerTool(CanvasTool):
    name = "picker"
    label = "Picker"
    icon = "picker"
    shortcut = "I"
    cursor = Qt.CrossCursor
    hint = "Picker: click (or drag) to sample a color from the composited preview"

    def press(self, ctx: ToolContext, x: float, y: float) -> None:
        self._sample(ctx, x, y)

    def move(self, ctx: ToolContext, x: float, y: float) -> None:
        self._sample(ctx, x, y)

    def _sample(self, ctx: ToolContext, x: float, y: float) -> None:
        color = ctx.composited_pixel(x, y)
        if color is None:
            return
        ctx.set_current_color(color)
        r, g, b = color
        ctx.status_message(f"Picked #{r:02X}{g:02X}{b:02X} ({r}, {g}, {b})")
