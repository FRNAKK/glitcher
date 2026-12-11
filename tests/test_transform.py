"""Free Transform model (WP4, D62): non-uniform scale, serialization, the
two-level render cache."""

import math
from dataclasses import replace

import numpy as np
import pytest

import glitcher.canvas as canvas_mod
from glitcher import get_effect
from glitcher.canvas import (
    Document,
    Layer,
    _layer_placement,
    document_to_layer_point,
    layer_scales,
    render_document,
    with_layer,
)
from glitcher.pipeline import Pipeline, PipelineStep
from glitcher.serialize import layer_from_dict, layer_to_dict


def _forward(layer: Layer, lx: float, ly: float) -> tuple[float, float]:
    """Independent forward mapping (layer pixel -> document), mirroring the
    render geometry: scale (sx, sy), rotate by -angle about the centre."""
    ax, ay, aw, ah = _layer_placement(layer, 1.0)
    sx, sy = layer_scales(layer)
    h, w = layer.source.shape[:2]
    bw, bh = max(1, round(w * sx)), max(1, round(h * sy))
    vx, vy = lx * sx - bw / 2, ly * sy - bh / 2
    rad = math.radians(-layer.rotation)
    rx = vx * math.cos(rad) - vy * math.sin(rad)
    ry = vx * math.sin(rad) + vy * math.cos(rad)
    return rx + aw / 2 + ax, ry + ah / 2 + ay


@pytest.mark.parametrize(
    "sx,sy,rot,x,y",
    [(1.0, None, 0, 0, 0), (1.5, 0.6, 0, 10, -5), (0.7, 1.9, 30, 4, 4), (2.0, 0.5, 117, -20, 30), (1.0, 2.0, 90, 0, 0)],
)
def test_round_trip_with_non_uniform_scale_and_rotation(sx, sy, rot, x, y):
    rng = np.random.default_rng(1)
    layer = Layer(source=rng.integers(0, 255, (80, 50, 4), dtype=np.uint8), x=x, y=y, scale=sx, scale_y=sy, rotation=rot)
    for lx in range(0, 50, 7):
        for ly in range(0, 80, 9):
            dx, dy = _forward(layer, lx, ly)
            rx, ry = document_to_layer_point(layer, dx, dy)
            assert abs(rx - lx) < 1.5 and abs(ry - ly) < 1.5, (lx, ly, rx, ry)


def test_scale_y_none_is_uniform():
    layer = Layer(source=np.zeros((10, 20, 4), np.uint8), scale=1.5)
    assert layer_scales(layer) == (1.5, 1.5)
    assert _layer_placement(layer, 1.0)[2:] == (30, 15)


@pytest.mark.parametrize("rot", [0, 25, 90])
@pytest.mark.parametrize("doc_scale", [1.0, 0.5])
def test_placement_matches_rendered_size(rot, doc_scale):
    layer = Layer(source=np.full((40, 60, 4), 200, np.uint8), scale=1.3, scale_y=0.7, rotation=rot)
    rendered = canvas_mod._render_layer_pixels(layer, doc_scale)
    _, _, w, h = _layer_placement(layer, doc_scale)
    assert abs(rendered.shape[1] - w) <= 2 and abs(rendered.shape[0] - h) <= 2  # PIL expand rounds differently


def test_serialization_with_and_without_scale_y():
    src = np.zeros((4, 4, 4), np.uint8)
    layer = Layer(source=src, id="a", scale=1.2, scale_y=0.8)
    back = layer_from_dict(layer_to_dict(layer), {"a": src})
    assert (back.scale, back.scale_y) == (1.2, 0.8)
    old = layer_to_dict(layer)
    del old["scale_y"]  # a project saved before Free Transform
    assert layer_from_dict(old, {"a": src}).scale_y is None
    uniform = layer_from_dict(layer_to_dict(replace(layer, scale_y=None)), {"a": src})
    assert uniform.scale_y is None


def test_rotation_change_does_not_rerun_the_pipeline(monkeypatch):
    calls = []
    real = Pipeline.apply

    def counting(self, image):
        calls.append(1)
        return real(self, image)

    monkeypatch.setattr(Pipeline, "apply", counting)
    effect = get_effect("rgb_shift")()
    layer = Layer(source=np.full((30, 30, 4), 128, np.uint8), pipeline=Pipeline(steps=[PipelineStep.from_effect(effect)]))
    doc = Document.from_layer(layer)
    cache: dict = {}
    render_document(doc, layer_cache=cache)
    assert len(calls) == 1
    for angle in (10.0, 20.0, 30.0):
        render_document(with_layer(doc, layer.id, rotation=angle), layer_cache=cache)
    assert len(calls) == 1  # rotation only re-rotates
    render_document(with_layer(doc, layer.id, rotation=30.0, scale=1.4), layer_cache=cache)
    assert len(calls) == 2  # scale does change the pipeline input
    render_document(with_layer(doc, layer.id, scale_y=0.5), layer_cache=cache)
    assert len(calls) == 3


def test_two_level_cache_output_matches_uncached():
    effect = get_effect("rgb_shift")()
    rng = np.random.default_rng(3)
    layer = Layer(
        source=rng.integers(0, 255, (40, 50, 4), dtype=np.uint8),
        pipeline=Pipeline(steps=[PipelineStep.from_effect(effect)]),
        scale=1.2, scale_y=0.8, rotation=33.0, x=3, y=2,
    )
    doc = Document(layers=[layer], width=80, height=80)
    cache: dict = {}
    render_document(doc, layer_cache=cache)
    moved = with_layer(doc, layer.id, rotation=70.0)
    assert np.array_equal(render_document(moved, layer_cache=cache), render_document(moved))


@pytest.mark.parametrize("sx,sy,rot", [(1.0, 1.0, 0), (1.6, 0.7, 0), (1.3, 0.8, 35), (0.9, 1.7, 250)])
def test_free_transform_box_predicts_where_rendered_pixels_land(sx, sy, rot):
    """The Free Transform overlay (ui/tools/transform_math.Box) must sit exactly
    on the pixels render_document draws: mark a patch in the layer, render, and
    compare its centroid with the box's forward mapping."""
    from ui.tools.transform_math import box_from_layer

    src = np.zeros((90, 140, 4), np.uint8)
    src[60:70, 100:112] = (255, 0, 0, 255)  # marker at layer-local centre (105.5, 64.5)
    layer = Layer(source=src, x=120, y=80, scale=sx, scale_y=sy, rotation=rot)
    doc = Document(layers=[layer], width=600, height=500)
    out = render_document(doc)
    ys, xs = np.nonzero(out[..., 3] > 128)
    expected = box_from_layer(layer)
    ex, ey = expected.to_doc((105.5 - 70) * sx, (64.5 - 45) * sy)
    assert abs(xs.mean() + 0.5 - ex) < 2.0 and abs(ys.mean() + 0.5 - ey) < 2.0, (xs.mean(), ys.mean(), ex, ey)
