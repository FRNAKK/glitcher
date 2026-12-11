"""Blend modes against hand-computed W3C Compositing & Blending values."""

from __future__ import annotations

import hashlib

import numpy as np
import pytest

from glitcher.blend import BLEND_MODES
from glitcher.canvas import Document, Layer, render_document
from glitcher.mask import apply_mix, build_mask, default_mask, sanitize_mask
from glitcher.pipeline import Pipeline
from glitcher.serialize import document_from_dict, document_to_dict, step_from_dict


def _px(*c):
    return np.array([[c]], dtype=np.float32)


def _gray(v):
    return _px(v, v, v)


# (mode, backdrop cb, source cs, expected) for grey pixels
SEPARABLE = [
    ("normal", 0.25, 0.75, 0.75),
    ("multiply", 0.25, 0.75, 0.1875),
    ("screen", 0.25, 0.75, 0.8125),
    ("add", 0.5, 0.75, 1.0),
    ("subtract", 0.75, 0.25, 0.5),
    ("difference", 0.25, 0.75, 0.5),
    ("darken", 0.25, 0.75, 0.25),
    ("lighten", 0.25, 0.75, 0.75),
    ("overlay", 0.25, 0.75, 0.375),
    ("hard_light", 0.25, 0.75, 0.625),
    ("soft_light", 0.25, 0.75, 0.375),
    ("color_dodge", 0.25, 0.75, 1.0),
    ("color_dodge", 0.0, 1.0, 0.0),
    ("color_burn", 0.25, 0.75, 0.0),
    ("color_burn", 1.0, 0.0, 1.0),
    ("exclusion", 0.25, 0.75, 0.625),
]


@pytest.mark.parametrize("mode,cb,cs,expected", SEPARABLE)
def test_separable_modes(mode, cb, cs, expected):
    out = BLEND_MODES[mode](_gray(cb), _gray(cs))
    assert np.allclose(out, expected, atol=1e-5)


RED, BLUE = _px(1, 0, 0), _px(0, 0, 1)


def test_luminosity():
    assert np.allclose(BLEND_MODES["luminosity"](RED, BLUE), [[[0.36667, 0, 0]]], atol=1e-4)


def test_color_and_hue():
    expected = [[[0.21348, 0.21348, 1.0]]]
    assert np.allclose(BLEND_MODES["color"](RED, BLUE), expected, atol=1e-4)
    assert np.allclose(BLEND_MODES["hue"](RED, BLUE), expected, atol=1e-4)


def test_saturation():
    out = BLEND_MODES["saturation"](RED, _px(0.5, 0.4, 0.4))
    # sat 0.1 at red's luminosity 0.3
    assert np.allclose(out, [[[0.37, 0.27, 0.27]]], atol=1e-4)


def test_all_modes_stay_in_range_and_shape():
    rng = np.random.default_rng(0)
    a, b = rng.random((8, 8, 3), dtype=np.float32), rng.random((8, 8, 3), dtype=np.float32)
    for name, fn in BLEND_MODES.items():
        out = fn(a, b)
        assert out.shape == a.shape, name
        assert np.isfinite(out).all(), name
        assert out.min() >= -1e-5 and out.max() <= 1 + 1e-5, name


def test_eighteen_modes():
    assert len(BLEND_MODES) == 18


def _doc(mode):
    base = np.zeros((4, 4, 4), np.uint8)
    base[..., :3] = (200, 100, 50)
    base[..., 3] = 255
    top = np.zeros((4, 4, 4), np.uint8)
    top[..., :3] = (30, 160, 220)
    top[..., 3] = 255
    return Document(layers=[Layer(source=base), Layer(source=top, blend_mode=mode)], width=4, height=4)


def test_layer_multiply_and_roundtrip_every_mode():
    out = render_document(_doc("multiply"))
    assert tuple(out[0, 0, :3]) == (round(200 * 30 / 255), round(100 * 160 / 255), round(50 * 220 / 255))
    for mode in BLEND_MODES:
        doc = _doc(mode)
        back = document_from_dict(document_to_dict(doc), {layer.id: layer.source for layer in doc.layers})
        assert back.layers[1].blend_mode == mode
        assert np.array_equal(render_document(back), render_document(doc))


def _wb():
    o = np.full((6, 6, 4), 90, np.uint8)
    o[..., 3] = 255
    r = np.full((6, 6, 4), 200, np.uint8)
    return o, r


def test_step_blend_normal_is_identity():
    o, r = _wb()
    assert apply_mix(o, r, default_mask()) is r


def test_step_blend_difference_and_amount():
    o, r = _wb()
    out = apply_mix(o, r, {**default_mask(), "blend": "difference"})
    assert out[0, 0, 0] == 110 and out[0, 0, 3] == 200
    half = apply_mix(o, r, {**default_mask(), "blend": "difference", "amount": 0.5})
    assert abs(int(half[0, 0, 0]) - 100) <= 1


def test_step_blend_serializes_and_old_presets_default_to_normal():
    step = step_from_dict({"effect": "rgb_shift", "mask": {"blend": "overlay"}})
    assert step.mask["blend"] == "overlay"
    legacy = step_from_dict({"effect": "rgb_shift", "mask": {"amount": 0.5}})
    assert legacy.mask["blend"] == "normal"


# --- byte-identity against the pre-A2 implementation (hashes taken from main) ---

_LAYER_HASHES = {
    "normal": "5f50927cb46d3ae2",
    "multiply": "1eacbc89ca4f15a5",
    "screen": "d0b0f5e19ba9124b",
    "add": "6a248554841d6c44",
    "subtract": "da819898161032e9",
    "difference": "4b2962f301db310a",
    "darken": "51f1936e2d46fa4d",
    "lighten": "db7de72e3a27adfd",
}
_MASK_HASHES = {"rect": "de4333f11b9ab5a9", "radial": "5c017ca9e1ea2299", "linear": "cbd000acb3f121e8"}


def _rand_inputs():
    rng = np.random.default_rng(7)
    base = rng.integers(0, 256, (16, 20, 4), dtype=np.uint8)
    base[..., 3] = 255
    top = rng.integers(0, 256, (16, 20, 4), dtype=np.uint8)
    res = rng.integers(0, 256, (16, 20, 4), dtype=np.uint8)
    return base, top, res


def _h(a):
    return hashlib.sha256(a.tobytes()).hexdigest()[:16]


@pytest.mark.parametrize("mode", list(_LAYER_HASHES))
def test_original_layer_modes_are_byte_identical(mode):
    base, top, _ = _rand_inputs()
    doc = Document(layers=[Layer(source=base), Layer(source=top, blend_mode=mode)], width=20, height=16)
    assert _h(render_document(doc)) == _LAYER_HASHES[mode]


@pytest.mark.parametrize("shape", list(_MASK_HASHES))
def test_original_mask_shapes_are_byte_identical(shape):
    base, _, res = _rand_inputs()
    m = {**default_mask(), "shape": shape, "amount": 0.8, "angle": 30, "feather": 0.2}
    assert _h(apply_mix(base, res, m)) == _MASK_HASHES[shape]


def test_step_blend_respects_original_alpha():
    orig = np.array([[[10, 20, 30, 0]]], np.uint8)
    res = np.array([[[200, 100, 50, 255]]], np.uint8)
    out = apply_mix(orig, res, {**default_mask(), "blend": "multiply"})
    # transparent backdrop: the effect shows through unblended
    assert tuple(out[0, 0]) == (200, 100, 50, 255)


def test_sanitize_mask_replaces_bad_values():
    bad = {"amount": None, "shape": "nope", "blend": 3, "luma_low": float("nan"), "luma_high": "x", "invert": 1, "angle": 9999}
    m = sanitize_mask(bad)
    d = default_mask()
    assert all(m[k] == d[k] for k in ("amount", "shape", "blend", "luma_low", "luma_high", "invert"))
    assert m["angle"] == 359
    swapped = sanitize_mask({"luma_low": 0.8, "luma_high": 0.2})
    assert (swapped["luma_low"], swapped["luma_high"]) == (0.2, 0.8)
    assert sanitize_mask({"blend": "hue", "amount": 0.5})["blend"] == "hue"


def test_preset_with_null_mask_values_loads_and_renders():
    step = step_from_dict({"effect": "rgb_shift", "mask": {"amount": None, "blend": "bogus", "luma_low": "a"}})
    assert step.mask == default_mask()
    Pipeline(steps=[step]).apply(np.zeros((8, 8, 4), np.uint8))


def test_luma_low_above_high_is_swapped_in_mask():
    img = np.zeros((1, 3, 4), np.uint8)
    img[..., 3] = 255
    img[0, 1, :3] = 128
    img[0, 2, :3] = 255
    vals = {**default_mask(), "shape": "luma", "feather": 0.0, "luma_low": 0.8, "luma_high": 0.2}
    assert build_mask(vals, 1, 3, image=img).sum() > 0
