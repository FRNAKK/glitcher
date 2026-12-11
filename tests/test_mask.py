"""Per-step mix/mask: blending an effect's output back over its input."""

from __future__ import annotations

import numpy as np
import pytest

from glitcher.mask import apply_mix, build_mask, default_mask, is_neutral, mask_overlay_geometry
from glitcher.pipeline import Pipeline, PipelineStep
from glitcher.registry import get_effect
from glitcher.serialize import pipeline_from_dict, pipeline_to_dict, step_from_dict


def _black_white(h=16, w=24):
    original = np.zeros((h, w, 4), dtype=np.uint8)
    original[..., 3] = 255
    result = np.full((h, w, 4), 255, dtype=np.uint8)
    return original, result


def test_neutral_mix_returns_the_effect_output_untouched():
    original, result = _black_white()
    assert is_neutral(default_mask())
    assert apply_mix(original, result, default_mask()) is result


def test_amount_zero_returns_the_original():
    original, result = _black_white()
    mixed = apply_mix(original, result, {**default_mask(), "amount": 0.0})
    assert np.array_equal(mixed, original)


def test_amount_half_blends_halfway():
    original, result = _black_white()
    mixed = apply_mix(original, result, {**default_mask(), "amount": 0.5})
    assert mixed[..., :3].min() == mixed[..., :3].max() == 128


@pytest.mark.parametrize("shape", ["rect", "radial", "linear"])
def test_mask_shapes_are_in_range_and_not_constant(shape):
    mask = build_mask({**default_mask(), "shape": shape}, 40, 60)
    assert mask.shape == (40, 60, 1)
    assert mask.min() >= 0.0 and mask.max() <= 1.0
    assert mask.max() - mask.min() > 0.5  # actually masks something


def test_radial_mask_affects_the_center_not_the_corner():
    original, result = _black_white(64, 64)
    values = {**default_mask(), "shape": "radial", "size": 0.2, "feather": 0.05}
    mixed = apply_mix(original, result, values)
    assert mixed[32, 32, 0] == 255  # center: full effect
    assert mixed[0, 0, 0] == 0  # corner: original


def test_invert_swaps_masked_and_unmasked():
    original, result = _black_white(64, 64)
    values = {**default_mask(), "shape": "radial", "size": 0.2, "feather": 0.05, "invert": True}
    mixed = apply_mix(original, result, values)
    assert mixed[32, 32, 0] == 0
    assert mixed[0, 0, 0] == 255


def test_shape_change_skips_mixing_instead_of_crashing():
    original, _ = _black_white(8, 8)
    bigger = np.full((10, 10, 4), 255, dtype=np.uint8)
    assert apply_mix(original, bigger, {**default_mask(), "amount": 0.5}) is bigger


def test_pipeline_applies_the_step_mix():
    effect = get_effect("solarize")()
    step = PipelineStep(effect=effect, values=effect.default_values(), mask={**default_mask(), "amount": 0.0})
    img = np.random.default_rng(0).integers(0, 256, (12, 12, 4), dtype=np.uint8)
    assert np.array_equal(Pipeline(steps=[step]).apply(img), img)


def test_mask_survives_a_preset_round_trip():
    effect = get_effect("solarize")()
    mask = {**default_mask(), "amount": 0.4, "shape": "linear", "angle": 45}
    pipeline = Pipeline(steps=[PipelineStep(effect=effect, values=effect.default_values(), mask=mask)])
    restored = pipeline_from_dict(pipeline_to_dict(pipeline))
    assert restored.steps[0].mask == mask


def test_a_preset_written_before_masks_existed_still_loads():
    step = step_from_dict({"effect": "solarize", "values": {}, "enabled": True})
    assert step.mask == default_mask()


# --------------------------------------------------------- overlay geometry
# Stage 1 of execution/2026-09-13-pro-ui-tools-plan.md draws a mask's shape
# on the canvas from `mask_overlay_geometry` — these tests sample points on
# the drawn "solid" contour and check `build_mask` really is ≈0.5 there, not
# just that the numbers look plausible (the plan calls this out explicitly:
# an aspect-ratio mistake, e.g. `*width` instead of `*height` for a radius,
# passes a casual look but lies on any non-square image).

import math


def _sample_mask(mask, x, y):
    """Bilinear-sample ``mask`` (H, W, 1) at continuous coordinate (x, y),
    honoring ``build_mask``'s pixel-center convention (pixel i sits at
    continuous position i + 0.5) — plain nearest-pixel rounding is too
    coarse near a mask edge (the 0..1 transition can be only a handful of
    pixels wide) to meaningfully check geometry against build_mask."""
    height, width = mask.shape[:2]
    fx, fy = x - 0.5, y - 0.5
    x0, y0 = math.floor(fx), math.floor(fy)
    tx, ty = fx - x0, fy - y0

    def get(xx, yy):
        xx = min(max(xx, 0), width - 1)
        yy = min(max(yy, 0), height - 1)
        return float(mask[yy, xx, 0])

    top = get(x0, y0) * (1 - tx) + get(x0 + 1, y0) * tx
    bottom = get(x0, y0 + 1) * (1 - tx) + get(x0 + 1, y0 + 1) * tx
    return top * (1 - ty) + bottom * ty


def _sample_points_on_solid_contour(geometry, width, height):
    shape = geometry["shape"]
    if shape == "rect":
        # Side midpoints only — a corner is where both axes' thresholds tie
        # at once, a kink in build_mask's `max(...)` that's ill-conditioned
        # to sample from a discrete grid even bilinearly. The midpoints
        # alone already exercise both the width and the height axis.
        cx, cy = geometry["cx"], geometry["cy"]
        hw, hh = geometry["half_w_mid"], geometry["half_h_mid"]
        return [(cx, cy - hh), (cx, cy + hh), (cx - hw, cy), (cx + hw, cy)]
    if shape == "radial":
        cx, cy, r = geometry["cx"], geometry["cy"], geometry["r_mid"]
        return [(cx + r * math.cos(t), cy + r * math.sin(t)) for t in (i * math.pi / 5 for i in range(10))]
    # linear — the solid contour *is* the center line itself.
    cx, cy, nx, ny = geometry["cx"], geometry["cy"], geometry["nx"], geometry["ny"]
    tx, ty = -ny, nx
    return [(cx + tx * t, cy + ty * t) for t in range(-20, 21, 4)]


def test_overlay_geometry_matches_build_mask_at_the_solid_contour():
    width, height = 96, 48  # non-square: catches an aspect-ratio bug the square case can't
    cases = [
        {**default_mask(), "shape": "rect", "x": 0.5, "y": 0.4, "size": 0.3, "feather": 0.1},
        {**default_mask(), "shape": "radial", "x": 0.6, "y": 0.5, "size": 0.25, "feather": 0.08},
        {**default_mask(), "shape": "linear", "x": 0.5, "y": 0.5, "angle": 30, "feather": 0.12},
    ]
    for values in cases:
        geometry = mask_overlay_geometry(values, width, height)
        mask = build_mask(values, height, width)
        for x, y in _sample_points_on_solid_contour(geometry, width, height):
            got = _sample_mask(mask, x, y)
            assert abs(got - 0.5) <= 0.08, (values["shape"], x, y, got)


def test_overlay_geometry_is_none_for_shape_none():
    assert mask_overlay_geometry(default_mask(), 64, 64) is None


def test_overlay_geometry_position_is_unaffected_by_invert():
    plain = {**default_mask(), "shape": "radial", "size": 0.3}
    inverted = {**plain, "invert": True}
    a = mask_overlay_geometry(plain, 64, 64)
    b = mask_overlay_geometry(inverted, 64, 64)
    assert a["r_mid"] == b["r_mid"] and a["cx"] == b["cx"] and a["cy"] == b["cy"]
    assert a["invert"] is False and b["invert"] is True


# ------------------------------------------------------------- painted mask
# Stage 5 of the pro-UI-tools plan: a hand-painted grayscale raster used as
# a mask instead of a geometric shape.

from glitcher.mask import forget_painted_mask, get_painted_mask, register_painted_mask


def test_build_mask_painted_uses_the_explicit_raster_override():
    raster = np.zeros((4, 4), dtype=np.uint8)
    raster[:, 2:] = 255  # right half fully "on"
    values = {**default_mask(), "shape": "painted", "mask_id": "unused-since-explicit"}
    mask = build_mask(values, height=4, width=4, raster=raster)
    assert mask is not None
    assert mask[0, 0, 0] < 0.1
    assert mask[0, 3, 0] > 0.9


def test_build_mask_painted_resizes_the_raster_to_the_requested_resolution():
    raster = np.zeros((2, 2), dtype=np.uint8)
    raster[:, 1] = 255  # right column "on", at the raster's own low resolution
    values = {**default_mask(), "shape": "painted"}
    mask = build_mask(values, height=40, width=40, raster=raster)
    assert mask.shape == (40, 40, 1)
    assert mask[20, 0, 0] < 0.1
    assert mask[20, 39, 0] > 0.9


def test_build_mask_painted_degrades_to_no_mask_without_a_registered_raster():
    values = {**default_mask(), "shape": "painted", "mask_id": "never-registered"}
    assert build_mask(values, height=8, width=8) is None


def test_build_mask_painted_looks_up_the_registry_by_mask_id():
    raster = np.full((4, 4), 255, dtype=np.uint8)
    register_painted_mask("test-mask-1", raster)
    try:
        values = {**default_mask(), "shape": "painted", "mask_id": "test-mask-1"}
        mask = build_mask(values, height=4, width=4)
        assert mask is not None
        assert np.all(mask > 0.9)
    finally:
        forget_painted_mask("test-mask-1")
    assert get_painted_mask("test-mask-1") is None


def test_build_mask_painted_respects_invert():
    raster = np.zeros((4, 4), dtype=np.uint8)
    raster[:, 2:] = 255
    values = {**default_mask(), "shape": "painted", "invert": True}
    mask = build_mask(values, height=4, width=4, raster=raster)
    assert mask[0, 0, 0] > 0.9
    assert mask[0, 3, 0] < 0.1


def test_mask_overlay_geometry_is_none_for_painted_shape():
    values = {**default_mask(), "shape": "painted"}
    assert mask_overlay_geometry(values, 64, 64) is None


def test_apply_mix_uses_a_registered_painted_mask():
    original = np.zeros((4, 4, 4), dtype=np.uint8)
    result = np.full((4, 4, 4), 255, dtype=np.uint8)
    raster = np.zeros((4, 4), dtype=np.uint8)
    raster[:, 2:] = 255
    register_painted_mask("test-mask-2", raster)
    try:
        values = {**default_mask(), "shape": "painted", "mask_id": "test-mask-2"}
        mixed = apply_mix(original, result, values)
        assert mixed[0, 0, 0] == 0  # left half: mask off, original shows through
        assert mixed[0, 3, 0] == 255  # right half: mask on, result shows through
    finally:
        forget_painted_mask("test-mask-2")


def test_painted_mask_id_and_rev_survive_a_preset_round_trip():
    effect = get_effect("solarize")()
    mask = {**default_mask(), "shape": "painted", "mask_id": "abc-123", "rev": 7}
    pipeline = Pipeline(steps=[PipelineStep(effect=effect, values=effect.default_values(), mask=mask)])
    restored = pipeline_from_dict(pipeline_to_dict(pipeline))
    assert restored.steps[0].mask["mask_id"] == "abc-123"
    assert restored.steps[0].mask["rev"] == 7


def test_luma_mask_selects_bright_pixels_and_is_monotonic():
    img = np.zeros((8, 16, 4), np.uint8)
    img[..., 3] = 255
    img[:, 8:, :3] = 255  # right half white
    vals = {**default_mask(), "shape": "luma", "feather": 0.0, "luma_low": 0.5}
    m = build_mask(vals, 8, 16, image=img)
    assert m[0, 0, 0] == 0 and m[0, 15, 0] == 1
    ramp = np.zeros((1, 64, 4), np.uint8)
    ramp[..., 3] = 255
    ramp[0, :, :3] = np.linspace(0, 255, 64).astype(np.uint8)[:, None]
    areas = [
        build_mask({**vals, "luma_low": lo, "feather": 0.1}, 1, 64, image=ramp).sum()
        for lo in (0.1, 0.3, 0.5, 0.7, 0.9)
    ]
    assert all(a >= b for a, b in zip(areas, areas[1:])) and areas[0] > areas[-1]


def test_luma_mask_invert_and_missing_image():
    img = np.zeros((4, 4, 4), np.uint8)
    img[..., 3] = 255
    vals = {**default_mask(), "shape": "luma", "feather": 0.0}
    assert build_mask(vals, 4, 4, image=img).sum() == 0
    assert build_mask({**vals, "invert": True}, 4, 4, image=img).sum() == 16
    assert build_mask(vals, 4, 4) is None
    assert mask_overlay_geometry(vals, 4, 4) is None


def test_apply_mix_luma_uses_the_original():
    original = np.zeros((4, 8, 4), np.uint8)
    original[..., 3] = 255
    original[:, 4:, :3] = 255
    result = np.full_like(original, 128)
    out = apply_mix(original, result, {**default_mask(), "shape": "luma", "feather": 0.0})
    assert out[0, 0, 0] == 0 and out[0, 7, 0] == 128
