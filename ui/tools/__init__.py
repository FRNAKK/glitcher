"""Canvas tools: Brush, Eraser, Fill, Picker, Text, Zoom.

``TOOL_SPECS`` is the single place a tool is registered (D61): the toolbar
action, the exclusive action group, ``MainWindow._tools`` and the dispatch are
generated from it. How to write a tool: see ``ui/tools/base.py``.
"""

from __future__ import annotations

from dataclasses import dataclass

from ui.tools.base import CanvasTool, OverlayView, ToolContext
from ui.tools.brush import BrushTool
from ui.tools.eraser import EraserTool
from ui.tools.fill import FillTool
from ui.tools.lasso import LassoTool
from ui.tools.marquee import EllipseMarqueeTool, MarqueeTool
from ui.tools.picker import PickerTool
from ui.tools.text import TextTool
from ui.tools.transform import TransformTool
from ui.tools.zoom import ZoomTool


@dataclass(frozen=True)
class ToolSpec:
    name: str  # action attribute is ``<name>_tool_action`` (ui/keymap.py refers to it)
    label: str
    icon: str  # ui/icons.py name; also the key in MainWindow._icon_actions
    cls: "type[CanvasTool] | None"  # None = a view mode handled by PreviewLabel (Pan, Move)
    tip: str  # one-sentence description: action statusTip and the tooltip's base
    hint: str = ""  # status-bar hint; only for cls=None (a CanvasTool carries its own)
    toolbar: bool = True  # False: no toolbar button (activated programmatically)
    group: str = "paint"  # vertical toolbar section, one of GROUP_ORDER


GROUP_ORDER = ("navigate", "select", "paint")


# Toolbar order (within a group). The first entry is the tool checked at startup.
TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec("pan", "Pan", "pan", None, "Pan the canvas",
             hint="Pan: drag to look around · scroll to zoom · double-click to fit", group="navigate"),
    ToolSpec("move", "Move", "move", None, "Drag a layer around the canvas",
             hint="Move: drag a layer to reposition it · hold Space to pan · click Pan to exit", group="navigate"),
    ToolSpec("brush", "Brush", "brush", BrushTool, "Paint on the selected layer"),
    ToolSpec("eraser", "Eraser", "eraser", EraserTool, "Erase the selected layer's pixels to transparency"),
    ToolSpec("fill", "Fill", "fill", FillTool, "Flood-fill an area of the selected layer"),
    ToolSpec("picker", "Picker", "picker", PickerTool, "Pick a color from the composited preview"),
    ToolSpec("text", "Text", "text", TextTool, "Add a text layer"),
    ToolSpec("zoom", "Zoom", "zoom", ZoomTool,
             "Zoom the canvas: click to zoom in, Alt+click to zoom out, drag to zoom to a rectangle", group="navigate"),
    ToolSpec("marquee", "Marquee", "marquee", MarqueeTool, "Select a rectangle (Shift adds, Alt subtracts)", group="select"),
    ToolSpec("ellipse_marquee", "Ellipse Marquee", "ellipse_marquee", EllipseMarqueeTool,
             "Select an ellipse (Shift adds, Alt subtracts)", group="select"),
    ToolSpec("lasso", "Lasso", "lasso", LassoTool, "Select a freehand area (Shift adds, Alt subtracts)", group="select"),
    # No toolbar button: entered with Edit > Free Transform (Ctrl+T).
    ToolSpec("transform", "Free Transform", "transform", TransformTool,
             "Move, scale and rotate the selected layer with a box", toolbar=False),
)


def build_tools() -> dict[str, CanvasTool]:
    """One instance per CanvasTool spec, keyed by name — each keeps its own
    settings (brush size, fill tolerance, ...) across activations."""
    return {spec.name: spec.cls() for spec in TOOL_SPECS if spec.cls is not None}


__all__ = [
    "CanvasTool", "OverlayView", "ToolContext", "ToolSpec", "TOOL_SPECS", "GROUP_ORDER", "build_tools",
    "BrushTool", "EraserTool", "FillTool", "PickerTool", "TextTool", "ZoomTool",
    "MarqueeTool", "EllipseMarqueeTool", "LassoTool", "TransformTool",
]
