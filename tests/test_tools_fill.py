"""Fill tool (Stage 4): flood-fill and whole-layer fill, bounded to the
layer, committing only the changed bounding box.

No QApplication needed: FillTool.press() never constructs a QWidget (only
options_widget() would, and no test here calls it) — same "Qt imported but
never instantiated" pattern already used by other ui/ modules tested
without Qt (see ui/project_io.py's tests).
"""

from __future__ import annotations

import numpy as np
import pytest

from glitcher.canvas import Layer
from ui.tools.fill import FillTool


class _FakeContext:
    def __init__(self, layer: Layer, color=(255, 0, 0)) -> None:
        self.layer = layer
        self.color = color
        self.patches: list[tuple] = []

    def get_selected_layer(self):
        return self.layer

    def current_color(self):
        return self.color

    def set_current_color(self, color):
        self.color = color

    def commit_patch(self, layer_id, x, y, before, after):
        self.patches.append((layer_id, x, y, before, after))

    selection = None  # a layer-local mask, or None

    def selection_mask(self, layer, box=None):
        if self.selection is None:
            return None
        x0, y0, x1, y1 = box
        return self.selection[y0:y1, x0:x1]

    def run_heavy(self, compute, apply):
        # Synchronous stand-in for MainWindow's real (threaded) run_heavy —
        # same contract (compute() off-thread, apply(result) back on it),
        # just without an actual QThread for these Qt-free tests.
        apply(compute())


def _checkerboard(size=40, block=10):
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    arr[..., 3] = 255
    for y in range(0, size, block):
        for x in range(0, size, block):
            if ((x // block) + (y // block)) % 2 == 0:
                arr[y : y + block, x : x + block, :3] = 0
            else:
                arr[y : y + block, x : x + block, :3] = 255
    return arr


def test_flood_fill_stays_within_the_clicked_region():
    source = _checkerboard()
    layer = Layer(source=source)
    ctx = _FakeContext(layer)
    tool = FillTool()
    tool.tolerance = 0

    # Click inside the top-left (black) block — must not bleed into the
    # white block right next to it.
    tool.press(ctx, 2, 2)

    assert len(ctx.patches) == 1
    _, x, y, before, after = ctx.patches[0]
    # The touched region must be entirely inside the clicked 10x10 block —
    # never touching the neighboring white block.
    assert x + after.shape[1] <= 10
    assert y + after.shape[0] <= 10
    assert np.all(after[..., :3] == np.array([255, 0, 0]))  # the fake context's default red


def test_flood_fill_fills_with_the_current_color():
    source = _checkerboard()
    layer = Layer(source=source)
    ctx = _FakeContext(layer, color=(10, 20, 30))
    tool = FillTool()
    tool.tolerance = 0
    tool.press(ctx, 2, 2)
    _, x, y, before, after = ctx.patches[0]
    assert tuple(after[0, 0, :3]) == (10, 20, 30)
    assert np.array_equal(layer.source[y, x, :3], np.array([10, 20, 30], dtype=np.uint8))


def test_whole_layer_fill_touches_every_pixel():
    source = _checkerboard()
    layer = Layer(source=source)
    ctx = _FakeContext(layer, color=(1, 2, 3))
    tool = FillTool()
    tool.whole_layer = True
    tool.press(ctx, 0, 0)
    assert len(ctx.patches) == 1
    _, x, y, before, after = ctx.patches[0]
    assert (x, y) == (0, 0)
    assert after.shape[:2] == source.shape[:2]
    assert np.all(after[..., :3] == np.array([1, 2, 3]))


def test_fill_on_an_already_solid_region_commits_nothing():
    source = _checkerboard()
    layer = Layer(source=source)
    # Same color as the block already there (black, since default color arg is (255,0,0) — override to black).
    ctx = _FakeContext(layer, color=(0, 0, 0))
    tool = FillTool()
    tool.tolerance = 0
    tool.press(ctx, 2, 2)  # top-left block is already (0,0,0)
    assert ctx.patches == []


def test_fill_click_outside_the_layer_bounds_is_a_no_op():
    source = _checkerboard()
    layer = Layer(source=source)
    ctx = _FakeContext(layer)
    tool = FillTool()
    tool.press(ctx, -5, -5)
    assert ctx.patches == []


def test_fill_is_clipped_by_the_selection():
    layer = Layer(source=np.zeros((20, 20, 4), dtype=np.uint8))
    ctx = _FakeContext(layer)
    ctx.selection = np.zeros((20, 20), dtype=np.uint8)
    ctx.selection[:, :10] = 255
    tool = FillTool()
    tool.whole_layer = True
    tool.press(ctx, 5, 5)
    assert (layer.source[:, :10, 0] == 255).all()
    assert (layer.source[:, 10:] == 0).all()
