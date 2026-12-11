"""Base for the canvas tools (Stage 4 of the pro-UI-tools plan, extended by
the plan-v2 WP3 for Zoom / Free Transform / Marquee / Lasso).

A tool never touches ``MainWindow`` directly — it gets a :class:`ToolContext`
with just the callables it needs, so a tool stays testable without a live
``MainWindow``/``QApplication`` wired to a real document.

HOW TO ADD A TOOL (read this, not the rest of the codebase)
===========================================================
1. Subclass :class:`CanvasTool` in ``ui/tools/<name>.py`` and override only the
   hooks you need (below).  Coordinates handed to a tool are **document
   pixels** (floats), never scene or screen coordinates.
2. Register it in ``ui/tools/__init__.py:TOOL_SPECS`` — one ``ToolSpec`` line.
   That is the *only* registration: the action ``<name>_tool_action`` (in the
   exclusive ``tool_action_group``, with the icon in ``_icon_actions``), the
   toolbar button (in ``TOOL_SPECS`` order), ``MainWindow._tools[name]`` and
   the dispatch are all generated from it.  Add the shortcut to
   ``ui/keymap.py:COMMON`` as ``"<name>_tool_action": ["X"]``.  A tool without
   a toolbar button (Free Transform) uses ``ToolSpec(..., toolbar=False)``;
   it is then activated programmatically (``action.trigger()``).
3. The tool instance lives as long as the window: keep per-tool settings on
   ``self`` (they survive switching away and back), per-gesture state in
   fields you reset in ``release``/``deactivate``.

Hooks (all optional, all no-ops by default)
-------------------------------------------
``press/move/release(ctx, x, y)``
    Left-button gesture.  ``ctx.modifiers()`` is the keyboard state *of the
    event being handled* (``Qt.KeyboardModifier`` flags) — use it, not
    ``QApplication.keyboardModifiers()``, which is the keyboard's state now.
``hover(ctx, x, y) -> Qt.CursorShape | QCursor | None``
    Mouse moved with no button held.  Return the cursor to show there (handle
    cursors) or ``None`` for the tool's default ``cursor``.
``paint_overlay(painter, view)``
    Draw a tool UI (rubber band, handles) over the canvas.  The painter is in
    **scene coordinates**; ``view`` is an :class:`OverlayView`:
    ``view.doc_to_scene(x, y) -> QPointF``, ``view.scene_scale`` (scene units
    per document pixel), ``view.screen_px(n)`` (n *screen* pixels expressed in
    scene units — use it for handle sizes and pen widths so they don't grow
    with the zoom; or make pens ``setCosmetic(True)``), ``view.palette`` (the
    theme palette: read colors here, at paint time, so a theme switch just
    works).  Painter state is saved/restored for you.  Call
    ``ctx.request_overlay_update()`` whenever what you draw changes.
``double_click(ctx, x, y) -> bool``
    Double-click (never delivered as a second ``press``); ``True`` = used, else
    the view does its default "fit".
``key_press(ctx, key, modifiers) -> bool``
    A key was pressed while this tool is active (Enter/Esc/arrows, even while
    a gesture is in progress).  Return ``True`` if you used it — then nothing
    else (not even the global Esc shortcut) sees it.  ``key`` is a
    ``Qt.Key``.
``activate(ctx)`` / ``deactivate(ctx)``
    The tool became / stopped being the active one.  ``deactivate`` is where a
    tool with a pending edit (Free Transform) commits it.
``options_widget()``
    The Tool Options panel content (or ``None``).
``preview_image()``
    A wet-stroke QImage in the selected layer's pixel space (Brush); see
    ``ui/window/tools.py:_on_tool_request_render``.

Rules that apply to every tool: never render a pipeline on the GUI thread
(use ``ctx.run_heavy``), never mutate a ``Layer``/``Document`` in place
(painted pixels excepted — commit through ``ctx.commit_patch``), and draw with
theme colors only through ``view.palette``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QWidget

from glitcher.canvas import Layer


@dataclass
class ToolContext:
    get_selected_layer: Callable[[], "Layer | None"]
    current_color: Callable[[], tuple[int, int, int]]
    set_current_color: Callable[[tuple[int, int, int]], None]
    # layer_id, x, y (top-left of the touched box, layer-local), before, after
    commit_patch: Callable[[str, int, int, np.ndarray, np.ndarray], None]
    request_render: Callable[[], None]
    # Sample the *composited* preview (effects included) at a document point.
    composited_pixel: Callable[[float, float], "tuple[int, int, int] | None"]
    request_text_layer: Callable[[float, float], None]
    status_message: Callable[[str], None]
    # Run `compute()` (a zero-arg callable touching only numpy/PIL, never a
    # live layer array or any Qt widget) off the GUI thread if it might be
    # slow, then call `apply(result)` back on the GUI thread — see Fill
    # (plan 4.5) for the only tool that currently needs this.
    run_heavy: Callable[[Callable[[], object], Callable[[object], None]], None]
    # --- plan v2 / WP3 additions (defaulted so a test can build a context
    # with just the fields it exercises) ---
    # Keyboard modifiers of the mouse/key event being handled.
    modifiers: Callable[[], Qt.KeyboardModifier] = lambda: Qt.NoModifier
    # Redraw the tool overlay (after the tool's own state changed).
    request_overlay_update: Callable[[], None] = lambda: None
    # Document pixels -> screen pixels (preview scale x view zoom): lets a
    # tool express a threshold in screen pixels (e.g. "dragged > 4 px").
    screen_scale: Callable[[], float] = lambda: 1.0
    # View control, in document coordinates.
    zoom_at: Callable[[float, float, float], None] = lambda x, y, factor: None
    zoom_to_rect: Callable[[float, float, float, float], None] = lambda x0, y0, x1, y1: None
    # --- plan v2 / WP4 (Free Transform) ---
    # Change a layer's x/y/scale/scale_y/rotation live: no history entry, the
    # preview re-renders (debounced), the Layers panel follows.
    set_layer_props: Callable[[str, dict], None] = lambda layer_id, changes: None
    # True while a tool holds an uncommitted edit: history pushes are held back.
    # False closes it: ONE history step for everything done since True.
    transform_session: Callable[[bool], None] = lambda active: None
    # Switch back to the tool that was active before this one (Photoshop: Enter
    # on a transform returns to the previous tool).
    leave_tool: Callable[[], None] = lambda: None
    # --- WP5 (selections) ---
    # (width, height) of the document, in document pixels; None if no document.
    document_size: Callable[[], "tuple[int, int] | None"] = lambda: None
    # Merge a new selection raster into the current one (mode: replace | add |
    # subtract | intersect, see glitcher.selection.combine).
    apply_selection: Callable[[np.ndarray, str], None] = lambda raster, mode: None
    # The selection resampled onto ``layer``'s own pixels (optionally only the
    # layer-local box x0,y0,x1,y1); None when nothing is selected.
    selection_mask: Callable[..., "np.ndarray | None"] = lambda layer, box=None: None


@dataclass(frozen=True)
class OverlayView:
    """What ``CanvasTool.paint_overlay`` may know about the view."""

    scene_scale: float  # scene units per document pixel (the preview render scale)
    zoom: float  # screen pixels per scene unit (the view's zoom)
    palette: object  # ui.theme.Palette

    def doc_to_scene(self, x: float, y: float) -> QPointF:
        return QPointF(x * self.scene_scale, y * self.scene_scale)

    def screen_px(self, n: float) -> float:
        """``n`` screen pixels, in scene units."""
        return n / max(self.zoom, 1e-9)


class CanvasTool:
    """Default no-op implementation — a concrete tool overrides only what it
    needs (Picker/Text don't drag; Pan/Move aren't CanvasTools at all, they
    predate this package: their ``ToolSpec`` has ``cls=None``)."""

    name = ""
    label = ""
    icon = ""
    shortcut: str | None = None
    cursor: "Qt.CursorShape | QCursor" = Qt.ArrowCursor
    hint = ""

    def options_widget(self) -> QWidget | None:
        return None

    def preview_image(self):
        """An in-progress visual (e.g. Brush's wet stroke, a QImage in the
        selected layer's native pixel space) to draw over the canvas via
        PreviewLabel's overlay system before press/move/release have
        committed anything to the layer. None if there's nothing to show."""
        return None

    def press(self, ctx: ToolContext, x: float, y: float) -> None:
        pass

    def move(self, ctx: ToolContext, x: float, y: float) -> None:
        pass

    def release(self, ctx: ToolContext, x: float, y: float) -> None:
        pass

    def hover(self, ctx: ToolContext, x: float, y: float) -> "Qt.CursorShape | QCursor | None":
        return None

    def paint_overlay(self, painter, view: OverlayView) -> None:
        pass

    def double_click(self, ctx: ToolContext, x: float, y: float) -> bool:
        """Double-click on the canvas (a double-click never arrives as a second
        ``press``).  Return ``True`` if used — otherwise the view fits itself."""
        return False

    def key_press(self, ctx: ToolContext, key: int, modifiers: Qt.KeyboardModifier) -> bool:
        return False

    def activate(self, ctx: ToolContext) -> None:
        pass

    def deactivate(self, ctx: ToolContext) -> None:
        pass
