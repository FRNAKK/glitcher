"""Tests for glitcher/canvas.py — Layer/Document, blend modes, compositing."""

from __future__ import annotations

import dataclasses
import math
from dataclasses import replace

import numpy as np
import pytest

from glitcher.canvas import (
    BLEND_MODES,
    Document,
    Layer,
    _layer_placement,
    add_layer,
    document_bounds,
    document_to_layer_point,
    duplicate_layer,
    find_layer,
    flatten,
    flip_layer,
    merge_down,
    layer_at,
    move_layer,
    remove_layer,
    render_document,
    with_canvas_size,
    with_layer,
)
from glitcher.pipeline import Pipeline, PipelineStep
from glitcher.registry import get_effect
from glitcher.serialize import document_from_dict, document_to_dict


def _solid(h: int, w: int, rgba: tuple[int, int, int, int]) -> np.ndarray:
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., 0] = rgba[0]
    out[..., 1] = rgba[1]
    out[..., 2] = rgba[2]
    out[..., 3] = rgba[3]
    return out


def test_layer_rejects_non_rgba_source():
    with pytest.raises(ValueError):
        Layer(source=np.zeros((4, 4, 3), dtype=np.uint8))


def test_layer_rejects_unknown_blend_mode():
    with pytest.raises(ValueError):
        Layer(source=_solid(4, 4, (0, 0, 0, 255)), blend_mode="nonexistent")


def test_document_from_layer_matches_layer_size():
    layer = Layer(source=_solid(10, 20, (255, 0, 0, 255)))
    doc = Document.from_layer(layer)
    assert (doc.width, doc.height) == (20, 10)
    assert doc.layers == [layer]


def test_layer_and_document_are_frozen():
    layer = Layer(source=_solid(2, 2, (0, 0, 0, 255)))
    with pytest.raises(dataclasses.FrozenInstanceError):
        layer.x = 5
    doc = Document.from_layer(layer)
    with pytest.raises(dataclasses.FrozenInstanceError):
        doc.width = 99


def test_add_remove_move_find_layer_are_pure():
    base = Layer(source=_solid(4, 4, (0, 0, 0, 255)), name="base")
    doc = Document.from_layer(base)
    top = Layer(source=_solid(4, 4, (255, 255, 255, 255)), name="top")

    doc2 = add_layer(doc, top)
    assert doc.layers == [base]  # original untouched
    assert [l.name for l in doc2.layers] == ["base", "top"]

    assert find_layer(doc2, top.id) is top
    with pytest.raises(KeyError):
        find_layer(doc2, "missing")

    doc3 = move_layer(doc2, top.id, 0)
    assert [l.name for l in doc3.layers] == ["top", "base"]
    assert [l.name for l in doc2.layers] == ["base", "top"]  # doc2 untouched

    doc4 = remove_layer(doc2, base.id)
    assert [l.name for l in doc4.layers] == ["top"]
    with pytest.raises(KeyError):
        remove_layer(doc2, "missing")


def test_with_layer_replaces_only_the_target_layer():
    a = Layer(source=_solid(4, 4, (0, 0, 0, 255)), name="a", x=0)
    b = Layer(source=_solid(4, 4, (0, 0, 0, 255)), name="b", x=0)
    doc = add_layer(Document.from_layer(a), b)

    doc2 = with_layer(doc, b.id, x=50, opacity=0.5)
    moved = find_layer(doc2, b.id)
    assert (moved.x, moved.opacity) == (50, 0.5)
    assert find_layer(doc2, a.id).x == 0  # untouched

    with pytest.raises(KeyError):
        with_layer(doc, "missing", x=1)


def test_render_single_opaque_layer_matches_source():
    src = _solid(4, 4, (10, 20, 30, 255))
    doc = Document.from_layer(Layer(source=src))
    out = render_document(doc)
    assert out.shape == (4, 4, 4)
    assert np.array_equal(out, src)


def test_render_top_opaque_layer_hides_bottom():
    bottom = Layer(source=_solid(4, 4, (0, 0, 0, 255)))
    doc = Document.from_layer(bottom)
    top = Layer(source=_solid(4, 4, (255, 255, 255, 255)))
    doc = add_layer(doc, top)
    out = render_document(doc)
    assert np.array_equal(out, _solid(4, 4, (255, 255, 255, 255)))


def test_render_half_opacity_blends_toward_bottom():
    bottom = Layer(source=_solid(4, 4, (0, 0, 0, 255)))
    doc = Document.from_layer(bottom)
    top = Layer(source=_solid(4, 4, (200, 200, 200, 255)), opacity=0.5)
    doc = add_layer(doc, top)
    out = render_document(doc)
    assert np.allclose(out[..., :3], 100, atol=1)
    assert np.all(out[..., 3] == 255)


@pytest.mark.parametrize(
    "mode, bottom, top, expected",
    [
        ("multiply", (200, 200, 200), (0, 0, 0), (0, 0, 0)),
        ("multiply", (200, 200, 200), (255, 255, 255), (200, 200, 200)),
        ("screen", (0, 0, 0), (0, 0, 0), (0, 0, 0)),
        ("screen", (0, 0, 0), (255, 255, 255), (255, 255, 255)),
        ("darken", (200, 50, 200), (50, 200, 50), (50, 50, 50)),
        ("lighten", (200, 50, 200), (50, 200, 50), (200, 200, 200)),
        ("difference", (200, 200, 200), (50, 50, 50), (150, 150, 150)),
    ],
)
def test_blend_modes_fully_opaque_layers(mode, bottom, top, expected):
    assert mode in BLEND_MODES
    doc = Document.from_layer(Layer(source=_solid(2, 2, (*bottom, 255))))
    doc = add_layer(doc, Layer(source=_solid(2, 2, (*top, 255)), blend_mode=mode))
    out = render_document(doc)
    assert np.allclose(out[..., :3], expected, atol=1)


def test_render_scale_resizes_canvas_and_layers():
    doc = Document.from_layer(Layer(source=_solid(10, 20, (1, 2, 3, 255))))
    out = render_document(doc, scale=0.5)
    assert out.shape[:2] == (5, 10)


def test_render_offset_layer_is_clipped_to_canvas():
    bottom = Layer(source=_solid(6, 6, (0, 0, 0, 255)))
    doc = Document.from_layer(bottom)
    # Positioned so only its bottom-right quadrant overlaps the canvas.
    top = Layer(source=_solid(6, 6, (255, 255, 255, 255)), x=3, y=3)
    doc = add_layer(doc, top)
    out = render_document(doc)
    assert np.array_equal(out[3:, 3:], _solid(3, 3, (255, 255, 255, 255)))
    assert np.array_equal(out[:3, :3], _solid(3, 3, (0, 0, 0, 255)))


def test_render_skips_invisible_layers():
    bottom = Layer(source=_solid(4, 4, (0, 0, 0, 255)))
    doc = Document.from_layer(bottom)
    top = Layer(source=_solid(4, 4, (255, 255, 255, 255)), visible=False)
    doc = add_layer(doc, top)
    out = render_document(doc)
    assert np.array_equal(out, _solid(4, 4, (0, 0, 0, 255)))


def test_render_applies_per_layer_pipeline():
    solarize = get_effect("solarize")()
    pipeline = Pipeline(steps=[PipelineStep.from_effect(solarize)])
    src = _solid(4, 4, (10, 20, 30, 255))
    doc = Document.from_layer(Layer(source=src, pipeline=pipeline))
    out = render_document(doc)
    expected = pipeline.apply(src)
    assert np.array_equal(out, expected)


def test_render_document_reports_per_layer_progress():
    doc = Document.from_layer(Layer(source=_solid(4, 4, (0, 0, 0, 255))))
    doc = add_layer(doc, Layer(source=_solid(4, 4, (255, 255, 255, 255)), visible=False))
    doc = add_layer(doc, Layer(source=_solid(4, 4, (10, 20, 30, 255))))

    calls = []
    render_document(doc, progress=lambda i, total: calls.append((i, total)))
    assert calls == [(1, 3), (2, 3), (3, 3)]


def test_layer_at_hit_tests_topmost_layer():
    bottom = Layer(source=_solid(10, 10, (0, 0, 0, 255)), x=0, y=0)
    doc = Document.from_layer(bottom)
    top = Layer(source=_solid(4, 4, (255, 255, 255, 255)), x=6, y=6)
    doc = add_layer(doc, top)

    assert layer_at(doc, 7, 7) is top  # inside the small top layer
    assert layer_at(doc, 1, 1) is bottom  # only the bottom layer there
    assert layer_at(doc, 100, 100) is None  # off both layers


def test_layer_at_accounts_for_rotation_bounding_box():
    # A 10x10 layer rotated 45deg has a bounding box of ~14x14 (10*sqrt(2)),
    # so a corner point just outside the un-rotated box should still hit.
    layer = Layer(source=_solid(10, 10, (0, 0, 0, 255)), x=0, y=0, rotation=45.0)
    doc = Document.from_layer(layer)
    assert layer_at(doc, 11, 11) is layer
    assert layer_at(doc, 100, 100) is None


def test_layer_at_ignores_invisible_layers():
    layer = Layer(source=_solid(10, 10, (0, 0, 0, 255)), visible=False)
    doc = Document.from_layer(layer)
    assert layer_at(doc, 5, 5) is None


def test_document_round_trips_through_dict(rgba_image):
    solarize = get_effect("solarize")()
    pipeline = Pipeline(steps=[PipelineStep.from_effect(solarize)])
    layer = Layer(
        source=rgba_image,
        name="glitched",
        pipeline=pipeline,
        x=5,
        y=-3,
        scale=0.75,
        rotation=45.0,
        opacity=0.8,
        blend_mode="screen",
        visible=False,
    )
    doc = Document.from_layer(layer)

    data = document_to_dict(doc)
    rebuilt = document_from_dict(data, sources={layer.id: rgba_image})

    got = rebuilt.layers[0]
    assert (got.id, got.name) == (layer.id, layer.name)
    assert (got.x, got.y, got.scale, got.rotation) == (5, -3, 0.75, 45.0)
    assert (got.opacity, got.blend_mode, got.visible) == (0.8, "screen", False)
    assert [s.effect.name for s in got.pipeline.steps] == ["solarize"]
    assert (rebuilt.width, rebuilt.height) == (doc.width, doc.height)


def test_text_spec_round_trips_through_dict(rgba_image):
    # Stage 4 (D47/D48): a text-tool layer's spec must survive undo/redo
    # (document_to_dict/from_dict) and Save Project (which reuses the same
    # dict, see ui/project_io.py) without extra plumbing.
    spec = {"text": "hello", "font": "Arial", "size": 24, "color": "#ff0000", "align": "left"}
    layer = Layer(source=rgba_image, text_spec=spec)
    doc = Document.from_layer(layer)

    data = document_to_dict(doc)
    rebuilt = document_from_dict(data, sources={layer.id: rgba_image})
    assert rebuilt.layers[0].text_spec == spec


def test_text_spec_defaults_to_none(rgba_image):
    layer = Layer(source=rgba_image)
    data = document_to_dict(Document.from_layer(layer))
    rebuilt = document_from_dict(data, sources={layer.id: rgba_image})
    assert rebuilt.layers[0].text_spec is None


def test_document_to_dict_contains_no_pixel_arrays():
    layer = Layer(source=_solid(4, 4, (1, 2, 3, 255)))
    data = document_to_dict(Document.from_layer(layer))
    assert isinstance(data["layers"][0]["id"], str)
    assert "source" not in data["layers"][0]
    # Fully JSON-serializable, i.e. no numpy arrays hiding in there.
    import json

    json.dumps(data)


def test_document_from_dict_missing_source_is_an_error():
    layer = Layer(source=_solid(4, 4, (1, 2, 3, 255)))
    data = document_to_dict(Document.from_layer(layer))
    with pytest.raises(ValueError):
        document_from_dict(data, sources={})


def test_single_layer_render_matches_bare_pipeline_apply(rgba_image):
    """The main_window Phase 2 refactor routes preview/save through
    render_document() for a single-layer document instead of calling
    Pipeline.apply() directly — must be visually identical wherever the
    layer isn't fully transparent (see HANDOFF.md Phase 2 notes)."""
    rgb_shift = get_effect("rgb_shift")()
    solarize = get_effect("solarize")()
    pipeline = Pipeline(steps=[PipelineStep.from_effect(rgb_shift), PipelineStep.from_effect(solarize)])

    direct = pipeline.apply(rgba_image)
    via_document = render_document(Document.from_layer(Layer(source=rgba_image, pipeline=pipeline)))

    visible = direct[..., 3] > 0
    assert np.array_equal(direct[visible], via_document[visible])
    assert np.array_equal(direct[..., 3], via_document[..., 3])


def test_document_from_dict_rejects_unknown_blend_mode():
    layer = Layer(source=_solid(4, 4, (1, 2, 3, 255)))
    data = document_to_dict(Document.from_layer(layer))
    data["layers"][0]["blend_mode"] = "nonexistent"
    with pytest.raises(ValueError):
        document_from_dict(data, sources={layer.id: layer.source})


def test_with_canvas_size_resizes_and_clamps_to_at_least_one():
    doc = Document.from_layer(Layer(source=_solid(4, 4, (1, 2, 3, 255))))
    resized = with_canvas_size(doc, 800, 600)
    assert (resized.width, resized.height) == (800, 600)
    assert (doc.width, doc.height) == (4, 4)  # original untouched
    assert with_canvas_size(doc, 0, -5).width == 1
    assert with_canvas_size(doc, 0, -5).height == 1


def test_document_bounds_empty_document_falls_back_to_canvas_size():
    assert document_bounds(Document(width=100, height=50)) == (0, 0, 100, 50)


def test_document_bounds_unions_layer_placements_including_hidden():
    base = Layer(source=_solid(10, 10, (1, 2, 3, 255)), x=0, y=0)
    offset = Layer(source=_solid(10, 10, (4, 5, 6, 255)), x=20, y=-5, visible=False)
    doc = add_layer(Document.from_layer(base), offset)
    assert document_bounds(doc) == (0, -5, 30, 10)


def test_layer_cache_output_matches_uncached(rgba_image):
    rgb_shift = get_effect("rgb_shift")()
    pipeline = Pipeline(steps=[PipelineStep.from_effect(rgb_shift)])
    doc = add_layer(
        Document.from_layer(Layer(source=rgba_image, pipeline=pipeline, x=3, y=-2)),
        Layer(source=rgba_image, x=10, y=10, opacity=0.6, blend_mode="screen"),
    )
    uncached = render_document(doc)
    cached_first = render_document(doc, layer_cache={})
    assert np.array_equal(uncached, cached_first)


def test_layer_cache_skips_recompute_when_only_position_changes(monkeypatch, rgba_image):
    import glitcher.canvas as canvas_mod

    calls = []
    original = canvas_mod._render_pipeline_pixels

    def counting(layer, doc_scale):
        calls.append(layer.id)
        return original(layer, doc_scale)

    monkeypatch.setattr(canvas_mod, "_render_pipeline_pixels", counting)

    layer = Layer(source=rgba_image, x=0, y=0)
    doc = Document.from_layer(layer)
    cache: dict = {}
    render_document(doc, layer_cache=cache)
    assert len(calls) == 1

    moved = with_layer(doc, layer.id, x=15, y=7)
    render_document(moved, layer_cache=cache)
    assert len(calls) == 1  # position-only change — no re-transform


def test_layer_cache_recomputes_when_pipeline_changes(monkeypatch, rgba_image):
    import glitcher.canvas as canvas_mod

    calls = []
    original = canvas_mod._render_pipeline_pixels

    def counting(layer, doc_scale):
        calls.append(layer.id)
        return original(layer, doc_scale)

    monkeypatch.setattr(canvas_mod, "_render_pipeline_pixels", counting)

    rgb_shift = get_effect("rgb_shift")()
    step = PipelineStep.from_effect(rgb_shift)
    layer = Layer(source=rgba_image, pipeline=Pipeline(steps=[step]))
    doc = Document.from_layer(layer)
    cache: dict = {}
    render_document(doc, layer_cache=cache)
    assert len(calls) == 1

    step.values["r_dx"] = step.values["r_dx"] + 5
    render_document(doc, layer_cache=cache)
    assert len(calls) == 2  # pipeline content changed — must recompute


# --------------------------------------------------------- layer commands


def _two_layer_doc():
    red = np.zeros((10, 20, 4), dtype=np.uint8)
    red[..., 0], red[..., 3] = 255, 255
    blue = np.zeros((10, 20, 4), dtype=np.uint8)
    blue[..., 2], blue[..., 3] = 255, 255
    return Document(
        layers=[Layer(source=red, name="Bottom"), Layer(source=blue, name="Top")],
        width=20,
        height=10,
    )


def test_duplicate_layer_inserts_a_copy_above_with_a_new_id():
    doc = _two_layer_doc()
    original = doc.layers[0]
    new_doc, copy = duplicate_layer(doc, original.id)
    assert [l.name for l in new_doc.layers] == ["Bottom", "Bottom copy", "Top"]
    assert copy.id != original.id
    # Stage 4 (D47): the copy owns its pixels — a paint tool mutates
    # layer.source in place, so sharing the array would paint both layers.
    assert copy.source is not original.source
    assert np.array_equal(copy.source, original.source)
    assert (copy.x, copy.y) != (original.x, original.y)
    assert len(doc.layers) == 2  # input untouched


def test_duplicated_pipeline_is_independent_of_the_original():
    doc = _two_layer_doc()
    new_doc, copy = duplicate_layer(doc, doc.layers[0].id)
    copy.pipeline.steps.append(PipelineStep.from_effect(get_effect("solarize")()))
    assert new_doc.layers[0].pipeline.steps == []


@pytest.mark.parametrize("horizontal", [True, False])
def test_flip_layer_mirrors_pixels_under_a_new_id(horizontal):
    doc = _two_layer_doc()
    marked = doc.layers[0].source.copy()
    marked[0, 0] = (7, 7, 7, 255)
    doc = replace(doc, layers=[replace(doc.layers[0], source=marked), doc.layers[1]])
    new_doc, flipped = flip_layer(doc, doc.layers[0].id, horizontal)
    corner = (0, -1) if horizontal else (-1, 0)
    assert tuple(flipped.source[corner]) == (7, 7, 7, 255)
    assert flipped.id != doc.layers[0].id  # so undo can still find the original pixels
    assert new_doc.layers[0].id == flipped.id and len(new_doc.layers) == 2


def test_merge_down_bakes_the_upper_layer_into_the_lower_one():
    doc = _two_layer_doc()
    new_doc, merged = merge_down(doc, doc.layers[1].id)
    assert len(new_doc.layers) == 1
    assert merged.name == "Bottom"  # keeps the lower layer's identity
    assert tuple(merged.source[0, 0]) == (0, 0, 255, 255)  # top layer won
    assert merged.pipeline.steps == [] and (merged.x, merged.y) == (0, 0)


def test_merge_down_refuses_on_the_bottom_layer():
    doc = _two_layer_doc()
    with pytest.raises(ValueError, match="bottom layer"):
        merge_down(doc, doc.layers[0].id)


def test_flatten_collapses_everything_into_one_layer():
    doc = _two_layer_doc()
    new_doc, merged = flatten(doc)
    assert len(new_doc.layers) == 1
    assert merged.source.shape == (10, 20, 4)
    assert new_doc.width == 20 and new_doc.height == 10


def test_flatten_applies_each_layer_pipeline_before_baking():
    doc = _two_layer_doc()
    effect = get_effect("solarize")()
    step = PipelineStep(effect=effect, values={**effect.default_values(), "per_channel": True})
    doc = replace(doc, layers=[doc.layers[0], replace(doc.layers[1], pipeline=Pipeline(steps=[step]))])
    plain, _ = flatten(_two_layer_doc())
    with_effect, _ = flatten(doc)
    assert not np.array_equal(plain.layers[0].source, with_effect.layers[0].source)


# --------------------------------------------- document_to_layer_point (4.1.5)
# A wrong sign/convention here shows up as "the brush paints in the wrong
# place" — frustrating to diagnose from the UI, per the plan — so it's
# tested directly against the forward placement math, for plain, scaled, and
# rotated+scaled layers, not just eyeballed.


def _forward_layer_to_document(layer: Layer, lx: float, ly: float) -> tuple[float, float]:
    """Mirrors `_transform_layer`'s placement math, forward: a layer-local
    (native-resolution) point to document space. Independent implementation
    from `document_to_layer_point` on purpose — this test must not just
    check the function is self-consistent, it must match the actual
    rendering geometry."""
    after_x, after_y, after_w, after_h = _layer_placement(layer, 1.0)
    src_h, src_w = layer.source.shape[:2]
    before_w = max(1, round(src_w * layer.scale))
    before_h = max(1, round(src_h * layer.scale))
    sx, sy = lx * layer.scale, ly * layer.scale
    vx, vy = sx - before_w / 2, sy - before_h / 2
    if layer.rotation % 360 != 0:
        rad = math.radians(layer.rotation)
        # Empirically confirmed convention (see glitcher/canvas.py docstring
        # on document_to_layer_point): PIL's rotate(angle, expand=True) is
        # equivalent to applying R(-angle) here.
        ax = vx * math.cos(-rad) - vy * math.sin(-rad)
        ay = vx * math.sin(-rad) + vy * math.cos(-rad)
    else:
        ax, ay = vx, vy
    return ax + after_w / 2 + after_x, ay + after_h / 2 + after_y


@pytest.mark.parametrize(
    "scale,rotation,x,y",
    [
        (1.0, 0, 0, 0),
        (1.0, 0, 50, -20),
        (1.4, 0, 50, -20),
        (0.6, 90, 10, 5),
        (1.4, 37, 50, -20),
        (2.2, 200, -15, 30),
    ],
)
def test_document_to_layer_point_round_trips_the_forward_placement(scale, rotation, x, y):
    rng = np.random.default_rng(0)
    source = rng.integers(0, 255, (80, 50, 4), dtype=np.uint8)
    layer = Layer(source=source, x=x, y=y, scale=scale, rotation=rotation)

    for lx, ly in [(0, 0), (49, 0), (0, 79), (49, 79), (25, 40), (10, 60)]:
        dx, dy = _forward_layer_to_document(layer, lx, ly)
        rlx, rly = document_to_layer_point(layer, dx, dy)
        assert abs(rlx - lx) < 1.0, (scale, rotation, lx, ly, rlx, rly)
        assert abs(rly - ly) < 1.0, (scale, rotation, lx, ly, rlx, rly)


# --------------------------------------------- painted-mask cache invalidation
# Stage 5 of the pro-UI-tools plan: a painted mask's pixels live in
# glitcher.mask's registry, keyed by mask_id — the per-layer render cache
# (D36, _layer_cache_key) only sees the step's `mask` dict, so a stroke that
# changes the registry's pixels *must* also bump `rev` in that dict, or the
# cache would serve a stale render forever (the plan calls this out as a bug
# that "passa i test e si vede solo a mano" unless checked directly).

from glitcher.canvas import _layer_cache_key
from glitcher.mask import build_mask


def test_layer_cache_key_changes_when_painted_mask_rev_changes():
    effect = get_effect("solarize")()
    step_a = PipelineStep(
        effect=effect,
        values=effect.default_values(),
        mask={"amount": 1.0, "shape": "painted", "mask_id": "m1", "rev": 0, "invert": False},
    )
    step_b = PipelineStep(
        effect=effect,
        values=effect.default_values(),
        mask={"amount": 1.0, "shape": "painted", "mask_id": "m1", "rev": 1, "invert": False},
    )
    layer_a = Layer(source=_solid(4, 4, (1, 2, 3, 255)), pipeline=Pipeline(steps=[step_a]))
    layer_b = replace(layer_a, pipeline=Pipeline(steps=[step_b]))
    assert _layer_cache_key(layer_a, 1.0) != _layer_cache_key(layer_b, 1.0)


def test_render_document_cache_is_invalidated_by_a_painted_mask_rev_bump():
    from glitcher.mask import forget_painted_mask, register_painted_mask

    effect = get_effect("solarize")()
    mask = {"amount": 1.0, "shape": "painted", "mask_id": "cache-test", "rev": 0, "invert": False}
    step = PipelineStep(effect=effect, values=effect.default_values(), mask=mask)
    src = _solid(8, 8, (220, 220, 220, 255))
    layer = Layer(source=src, pipeline=Pipeline(steps=[step]))
    doc = Document.from_layer(layer)

    register_painted_mask("cache-test", np.zeros((8, 8), dtype=np.uint8))
    cache: dict = {}
    out1 = render_document(doc, scale=1.0, layer_cache=cache)

    # Same Document/Layer object identity — only the registry raster and
    # the step's rev change, exactly what a brush stroke on the mask does.
    register_painted_mask("cache-test", np.full((8, 8), 255, dtype=np.uint8))
    step.mask = {**mask, "rev": 1}
    out2 = render_document(doc, scale=1.0, layer_cache=cache)
    forget_painted_mask("cache-test")

    assert not np.array_equal(out1, out2)  # must not have served a stale cached render


def test_painted_mask_covers_the_same_fraction_at_a_different_render_scale():
    from glitcher.mask import forget_painted_mask, register_painted_mask

    raster = np.zeros((20, 20), dtype=np.uint8)
    raster[:, 10:] = 255  # right half "on"
    register_painted_mask("scale-test", raster)
    try:
        mask = {"amount": 1.0, "shape": "painted", "mask_id": "scale-test", "invert": False}
        full = build_mask(mask, height=20, width=20)
        quarter = build_mask(mask, height=5, width=5)
        # Same fraction covered regardless of the resolution build_mask was
        # asked for — a mask painted at preview scale must mean the same
        # thing at full resolution.
        assert abs(full.mean() - quarter.mean()) < 0.05
    finally:
        forget_painted_mask("scale-test")


def test_in_place_paint_invalidates_the_layer_render_cache():
    """A paint stroke writes into layer.source in place (D47); the per-layer
    render cache used to keep serving the pre-stroke render whenever the
    layer had any pipeline step, so the stroke vanished on mouse release."""
    from glitcher.canvas import mark_pixels_changed, render_document

    effect = get_effect("hue_saturation")()
    layer = Layer(
        source=np.zeros((8, 8, 4), dtype=np.uint8),
        pipeline=Pipeline(steps=[PipelineStep.from_effect(effect)]),
    )
    doc = Document.from_layer(layer)
    cache: dict = {}
    assert render_document(doc, layer_cache=cache)[2, 2, 3] == 0

    layer.source[2, 2] = (255, 0, 0, 255)
    mark_pixels_changed(layer.source)

    assert tuple(render_document(doc, layer_cache=cache)[2, 2]) == (255, 0, 0, 255)


def test_merge_down_and_flatten_keep_distinct_credits_once():
    doc = _two_layer_doc()
    a, b = doc.layers
    doc = replace(doc, layers=[replace(a, credit="Photo by A"), replace(b, credit="Photo by B")])
    assert merge_down(doc, doc.layers[1].id)[1].credit == "Photo by A\nPhoto by B"
    same = replace(doc, layers=[replace(l, credit="Photo by A") for l in doc.layers])
    assert flatten(same)[1].credit == "Photo by A"
    assert flatten(_two_layer_doc())[1].credit is None
