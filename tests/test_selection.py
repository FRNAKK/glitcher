import math
from dataclasses import replace

import numpy as np

from glitcher import selection as S
from glitcher.canvas import Layer, document_to_layer_point


def area(sel):
    return float(sel.astype(np.float64).sum() / 255.0)


def test_rect_area_and_antialias():
    assert area(S.rect(50, 50, 10, 10, 30, 20)) == 200
    half = S.rect(50, 50, 10.5, 10, 30, 20)
    assert abs(area(half) - 195) < 0.1
    assert abs(int(half[15, 10]) - 128) <= 1


def test_shapes_clip_and_empty():
    assert area(S.rect(20, 20, -10, -10, 5, 5)) == 25
    assert S.is_empty(S.rect(20, 20, 100, 100, 120, 120))
    assert S.is_empty(S.polygon(20, 20, [(1, 1), (5, 5)]))


def test_ellipse_area_close_to_pi_r2():
    a = area(S.ellipse(100, 100, 20, 20, 80, 80))
    assert abs(a - math.pi * 30 * 30) < 20


def test_polygon_triangle():
    a = area(S.polygon(50, 50, [(0, 0), (20, 0), (0, 20)]))
    assert abs(a - 200) < 3


def test_combine_modes():
    a, b = S.rect(20, 20, 0, 0, 10, 10), S.rect(20, 20, 5, 5, 15, 15)
    assert area(S.combine(a, b, "add")) == 175
    assert area(S.combine(a, b, "subtract")) == 75
    assert area(S.combine(a, b, "intersect")) == 25
    assert area(S.combine(a, b, "replace")) == 100
    assert area(S.combine(None, b, "add")) == 100
    assert S.is_empty(S.combine(None, b, "subtract"))


def test_invert_and_bounds():
    a = S.rect(20, 20, 2, 3, 8, 9)
    assert S.bounds(a) == (2, 3, 8, 9)
    assert S.bounds(S.empty(5, 5)) is None
    assert area(S.invert(a)) == 400 - 36


def test_feather_monotonic_and_preserves_mass():
    a = S.rect(60, 60, 20, 20, 40, 40)
    soft = S.feather(a, 4)
    row = soft[30, 10:30].astype(int)
    assert (np.diff(row) >= 0).all() and row[0] < 5 and row[-1] > 250
    assert abs(area(soft) - area(a)) < 5
    assert np.array_equal(S.feather(a, 0), a)


def _slow_reference(sel, layer):
    """Per-pixel pure-Python inverse of document_to_layer_point (2x2 algebra
    on three probes), independent of the vectorized implementation."""
    h, w = layer.source.shape[:2]
    o = document_to_layer_point(layer, 0, 0)
    a = document_to_layer_point(layer, 1, 0)
    b = document_to_layer_point(layer, 0, 1)
    m00, m10 = a[0] - o[0], a[1] - o[1]
    m01, m11 = b[0] - o[0], b[1] - o[1]
    det = m00 * m11 - m01 * m10
    out = np.zeros((h, w), np.uint8)
    for j in range(h):
        for i in range(w):
            px, py = i + 0.5 - o[0], j + 0.5 - o[1]
            x = (m11 * px - m01 * py) / det
            y = (-m10 * px + m00 * py) / det
            xi, yi = math.floor(x), math.floor(y)
            if 0 <= xi < sel.shape[1] and 0 <= yi < sel.shape[0]:
                out[j, i] = sel[yi, xi]
    return out


def test_to_layer_mask_matches_slow_reference():
    sel = S.ellipse(60, 80, 0, 0, 80, 60)
    base = Layer(source=np.zeros((12, 16, 4), np.uint8))
    for layer in (
        base,
        replace(base, x=7, y=-3),
        replace(base, x=5, y=5, scale=2.0),
        replace(base, x=20, y=10, scale=1.5, rotation=30.0),
    ):
        got = S.to_layer_mask(sel, layer)
        ref = _slow_reference(sel, layer)
        assert (got != ref).mean() < 0.01  # float-floor ties on pixel borders only
        assert got.any()


def test_to_layer_mask_translated_is_exact():
    sel = S.rect(40, 40, 10, 10, 20, 20)
    layer = Layer(source=np.zeros((30, 30, 4), np.uint8), x=5, y=5)
    m = S.to_layer_mask(sel, layer)
    assert S.bounds(m) == (5, 5, 15, 15)


def test_to_layer_mask_box_equals_crop():
    sel = S.rect(60, 80, 10, 5, 60, 50)
    layer = Layer(source=np.zeros((30, 40, 4), np.uint8), x=3, y=2, rotation=20.0)
    full = S.to_layer_mask(sel, layer)
    assert np.array_equal(S.to_layer_mask(sel, layer, (5, 7, 20, 25)), full[7:25, 5:20])


def test_apply_weight():
    before = np.zeros((1, 2, 4), np.uint8)
    after = np.full((1, 2, 4), 200, np.uint8)
    out = S.apply_weight(before, after, np.array([[0, 255]], np.uint8))
    assert out[0, 0, 0] == 0 and out[0, 1, 0] == 200


def test_ants_outline_traces_the_selection_boundary():
    from ui.selection_overlay import trace_outline

    path = trace_outline(S.rect(40, 60, 10, 5, 30, 25), 1.0)
    box = path.boundingRect()
    assert (box.left(), box.top(), box.right(), box.bottom()) == (10, 5, 30, 25)
    half = trace_outline(S.rect(40, 60, 10, 5, 30, 25), 0.5).boundingRect()
    assert (half.left(), half.top(), half.right(), half.bottom()) == (5, 2, 15, 13)  # whole preview pixels
    assert trace_outline(S.empty(10, 10), 1.0).isEmpty()
