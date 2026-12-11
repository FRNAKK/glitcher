"""Free Transform geometry (ui/tools/transform_math.py — pure, no Qt)."""

import math

import numpy as np
import pytest

from glitcher.canvas import Layer
from ui.tools.transform_math import (
    CORNERS, Box, box_from_layer, hit_handle, layer_changes, near_corner, resize, rotate,
)

BOX = Box(200.0, 150.0, 1.0, 1.0, 0.0, 100, 60)


def approx(a, b, tol=1e-6):
    return all(abs(x - y) < tol for x, y in zip(a, b))


@pytest.mark.parametrize("rot", [0, 33, 90, 200])
def test_local_doc_round_trip(rot):
    box = Box(10.0, 20.0, 1.5, 0.5, rot, 100, 60)
    for p in [(0, 0), (30, -12), (-50, 77)]:
        assert approx(box.to_doc(*box.to_local(*p)), p)


def test_rotation_is_counter_clockwise_on_screen():
    box = Box(0.0, 0.0, 1.0, 1.0, 90.0, 100, 60)
    # the right-hand edge midpoint turns to the top (y-down: negative y)
    assert approx(box.handle_doc((1, 0)), (0, -50))


def test_dragging_a_handle_onto_itself_changes_nothing():
    box = Box(50.0, 40.0, 1.3, 0.8, 27.0, 100, 60)
    for handle in [*CORNERS, (0, -1), (1, 0)]:
        out = resize(box, handle, box.handle_doc(handle), proportional=False, from_center=False)
        assert approx((out.cx, out.cy, out.sx, out.sy), (box.cx, box.cy, box.sx, box.sy))


def test_corner_drag_keeps_the_opposite_corner_fixed():
    box = Box(200.0, 150.0, 1.0, 1.0, 40.0, 100, 60)
    fixed = box.handle_doc((-1, -1))
    target = box.handle_doc((1, 1))
    out = resize(box, (1, 1), (target[0] + 30, target[1] + 10), proportional=False, from_center=False)
    assert approx(out.handle_doc((-1, -1)), fixed, 1e-6)


def test_proportional_keeps_aspect_free_does_not():
    x, y = BOX.handle_doc((1, 1))
    prop = resize(BOX, (1, 1), (x + 50, y + 5), proportional=True, from_center=False)
    free = resize(BOX, (1, 1), (x + 50, y + 5), proportional=False, from_center=False)
    assert prop.sx == pytest.approx(prop.sy)
    assert free.sx != pytest.approx(free.sy)


def test_side_handle_scales_one_axis_and_alt_keeps_the_center():
    x, y = BOX.handle_doc((1, 0))
    side = resize(BOX, (1, 0), (x + 40, y), proportional=True, from_center=False)
    assert side.sy == BOX.sy and side.sx == pytest.approx(1.4)
    both = resize(BOX, (1, 0), (x + 40, y), proportional=True, from_center=True)
    assert (both.cx, both.cy) == (BOX.cx, BOX.cy) and both.sx == pytest.approx(1.8)


def test_scale_is_clamped():
    out = resize(BOX, (1, 1), (BOX.cx - 500, BOX.cy - 500), proportional=False, from_center=False)
    assert out.sx >= 0.05 and out.sy >= 0.05


def test_rotate_follows_the_pointer_and_snaps():
    press = (BOX.cx + 100, BOX.cy)
    quarter = (BOX.cx, BOX.cy - 100)  # up = counter-clockwise on screen
    assert rotate(BOX, press, quarter, snap=False).rot == pytest.approx(90.0)
    p = (BOX.cx + 100 * math.cos(math.radians(-22)), BOX.cy - 100 * math.sin(math.radians(-22)))
    assert rotate(BOX, press, p, snap=False).rot == pytest.approx(338.0)
    assert rotate(BOX, press, p, snap=True).rot == pytest.approx(345.0)


def test_hit_testing_uses_screen_pixels():
    corner = BOX.handle_doc((1, 1))
    assert hit_handle(BOX, corner[0] + 3, corner[1], 1.0, 9) == (1, 1)
    assert hit_handle(BOX, corner[0] + 3, corner[1], 4.0, 9) is None  # zoomed in: 12 screen px away
    assert near_corner(BOX, corner[0] + 15, corner[1] + 5, 1.0, 24)
    assert not near_corner(BOX, corner[0] + 60, corner[1], 1.0, 24)


def test_layer_round_trip():
    layer = Layer(source=np.zeros((60, 100, 4), np.uint8), x=12, y=-7, scale=1.5, scale_y=0.5, rotation=30)
    changes = layer_changes(box_from_layer(layer))
    assert (changes["x"], changes["y"], changes["scale"], changes["scale_y"]) == (12, -7, 1.5, 0.5)
    assert changes["rotation"] == pytest.approx(30)
    uniform = Layer(source=np.zeros((60, 100, 4), np.uint8), scale=2.0)
    assert layer_changes(box_from_layer(uniform))["scale_y"] is None
