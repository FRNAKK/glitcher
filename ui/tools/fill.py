"""Fill tool — flood-fill from a point, or fill the whole layer, with the
current color. Uses ``PIL.ImageDraw.floodfill`` (already a dependency) —
not a hand-rolled flood fill.

The actual computation runs off the GUI thread via ``ctx.run_heavy`` (plan
4.5): profiled on ``img_test/panorama.png`` (18MP), a whole-layer fill costs
~150-190ms and a flood-fill anywhere from ~90ms to ~1.8s depending on the
tolerance and how much of the image the fill reaches — PIL's floodfill is a
non-vectorized seed fill (its own docs call it experimental), so its cost is
inherently unbounded, not something wrapping it in numpy fixes. Both
measurements are well past the point vincolo 6 requires a worker thread.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFormLayout, QWidget

from glitcher.canvas import document_to_layer_point
from glitcher.selection import apply_weight
from ui.tools.base import CanvasTool, ToolContext
from ui.value_slider import ValueSlider

# A computed patch: (x0, y0, before, after) — same shape as commit_patch's
# tail, or None if nothing changed.
_Patch = "tuple[int, int, np.ndarray, np.ndarray] | None"


def _compute_whole_layer_fill(source: np.ndarray, color: tuple[int, int, int]) -> _Patch:
    rgb = source[..., :3]
    if np.array_equal(rgb, np.broadcast_to(np.array(color, dtype=np.uint8), rgb.shape)):
        return None  # already this color everywhere
    before = np.array(source)
    after = np.array(before)
    after[..., 0], after[..., 1], after[..., 2] = color
    after[..., 3] = 255
    return 0, 0, before, after


def _compute_flood_fill(source: np.ndarray, xi: int, yi: int, color: tuple[int, int, int], tolerance: int) -> _Patch:
    h, w = source.shape[:2]
    if not (0 <= xi < w and 0 <= yi < h):
        return None

    rgb_before = source[..., :3]
    # PIL's ImageDraw.floodfill silently no-ops on an RGBA image with this
    # Pillow version (verified while writing this) — flood-fill on an RGB
    # view instead and re-attach alpha ourselves below.
    img = Image.fromarray(np.ascontiguousarray(rgb_before), mode="RGB")
    ImageDraw.floodfill(img, (xi, yi), color, thresh=tolerance)
    rgb_after = np.array(img)

    changed = np.any(rgb_after != rgb_before, axis=2)
    if not changed.any():
        return None
    ys, xs = np.nonzero(changed)
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1

    before = np.array(source[y0:y1, x0:x1])
    after = np.array(before)
    after[..., :3] = rgb_after[y0:y1, x0:x1]
    after[changed[y0:y1, x0:x1], 3] = 255  # newly-painted pixels become opaque
    return x0, y0, before, after


class FillTool(CanvasTool):
    name = "fill"
    label = "Fill"
    icon = "fill"
    shortcut = "G"
    cursor = Qt.CrossCursor
    hint = 'Fill: click to flood-fill from that point · "Whole layer" fills everything'

    def __init__(self) -> None:
        self.tolerance = 32  # 0-255
        self.whole_layer = False

    def options_widget(self) -> QWidget:
        panel = QWidget()
        layout = QFormLayout(panel)
        tolerance_slider = ValueSlider(0, 255, self.tolerance, default=32, integer=True, label="Fill tolerance")
        tolerance_slider.setToolTip("How different a neighboring color may be and still get filled")
        tolerance_slider.valueChanged.connect(lambda v: setattr(self, "tolerance", v))
        layout.addRow("Tolerance", tolerance_slider)
        whole_check = QCheckBox("Whole layer")
        whole_check.setChecked(self.whole_layer)
        whole_check.toggled.connect(lambda v: setattr(self, "whole_layer", v))
        layout.addRow(whole_check)
        return panel

    def press(self, ctx: ToolContext, x: float, y: float) -> None:
        layer = ctx.get_selected_layer()
        if layer is None:
            return
        layer_id = layer.id
        color = ctx.current_color()
        # A private snapshot — `_compute_*` runs off the GUI thread and must
        # never touch the live, mutable `layer.source` array.
        source = np.array(layer.source)

        if self.whole_layer:
            compute = lambda: _compute_whole_layer_fill(source, color)  # noqa: E731
        else:
            lx, ly = document_to_layer_point(layer, x, y)
            xi, yi = round(lx), round(ly)
            tolerance = self.tolerance
            compute = lambda: _compute_flood_fill(source, xi, yi, color, tolerance)  # noqa: E731

        def apply(result) -> None:
            if result is None:
                return
            x0, y0, before, after = result
            current = ctx.get_selected_layer()
            # The selection may have changed while this was computing —
            # never write a stale result into whatever layer is selected now.
            if current is None or current.id != layer_id:
                return
            h, w = after.shape[:2]
            allowed = ctx.selection_mask(current, (x0, y0, x0 + w, y0 + h))  # WP5
            if allowed is not None:
                after = apply_weight(before, after, allowed)
                if np.array_equal(before, after):
                    return
            current.source[y0 : y0 + h, x0 : x0 + w] = after
            ctx.commit_patch(layer_id, x0, y0, before, after)

        ctx.run_heavy(compute, apply)
