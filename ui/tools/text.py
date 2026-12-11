"""Text tool — click the canvas to open a dialog and create a new text
layer (plan 4.3: a new layer, not pixels painted onto the current one, so
the text stays movable with Move, glitchable with its own pipeline,
deletable, and re-editable — reusing layers instead of inventing a
text-object model).
"""

from __future__ import annotations

from PySide6.QtCore import Qt

from ui.tools.base import CanvasTool, ToolContext


class TextTool(CanvasTool):
    name = "text"
    label = "Text"
    icon = "text"
    shortcut = "T"
    cursor = Qt.IBeamCursor
    hint = "Text: click the canvas to add a text layer"

    def press(self, ctx: ToolContext, x: float, y: float) -> None:
        ctx.request_text_layer(x, y)
