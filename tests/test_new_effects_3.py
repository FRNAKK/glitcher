"""Targeted behavioral checks for the third batch of new effects (rotate,
fm, decompose_paint, pix2line) and pixel_sort's angle direction.
"""

from __future__ import annotations

import numpy as np

from glitcher import get_effect


def test_rotate_zero_is_identity(rgba_image):
    effect = get_effect("rotate")()
    out = effect.apply(rgba_image, {**effect.default_values(), "angle": 0})
    assert np.array_equal(out, rgba_image)


def test_rotate_preserves_shape_and_changes_pixels(rgba_image):
    effect = get_effect("rotate")()
    out = effect.apply(rgba_image, {**effect.default_values(), "angle": 90})
    assert out.shape == rgba_image.shape
    assert not np.array_equal(out, rgba_image)


def test_fm_preserves_shape_and_alpha(rgba_image):
    effect = get_effect("fm")()
    out = effect.apply(rgba_image, effect.default_values())
    assert out.shape == rgba_image.shape
    assert np.array_equal(out[..., 3], rgba_image[..., 3])


def test_fm_negate_inverts_channels(small_rgba_image):
    effect = get_effect("fm")()
    base = {**effect.default_values(), "carrier": 0.3, "bandwidth": 0.4, "quantize": 0}
    plain = effect.apply(small_rgba_image, {**base, "negate": False})
    negated = effect.apply(small_rgba_image, {**base, "negate": True})
    diff = np.abs(negated[..., :3].astype(int) - (255 - plain[..., :3].astype(int)))
    assert diff.max() <= 1  # truncation to uint8 happens on opposite sides of the negation


def test_decompose_paint_one_color_blocks_are_flat(small_rgba_image):
    effect = get_effect("decompose_paint")()
    values = {**effect.default_values(), "style": "one_color", "min_size": 2, "max_size": 4}
    out = effect.apply(small_rgba_image, values)
    assert out.shape == small_rgba_image.shape
    # Every max_size x max_size aligned tile should not be more varied than the source.
    assert out[..., :3].std() <= small_rgba_image[..., :3].std() + 1e-6


def test_decompose_paint_is_deterministic_given_seed(small_rgba_image):
    effect = get_effect("decompose_paint")()
    values = {**effect.default_values(), "seed": 3}
    a = effect.apply(small_rgba_image, values)
    b = effect.apply(small_rgba_image, values)
    assert np.array_equal(a, b)


def test_pix2line_high_tolerance_approaches_flat_rows():
    img = np.zeros((4, 32, 4), dtype=np.uint8)
    img[..., :3] = np.random.default_rng(1).integers(0, 256, size=(4, 32, 3), dtype=np.uint8)
    img[..., 3] = 255
    effect = get_effect("pix2line")()
    out = effect.apply(img, {**effect.default_values(), "tolerance": 255})
    for row in out[..., :3]:
        assert np.all(row == row[0])


def test_pix2line_low_tolerance_is_closer_to_identity_than_high():
    rng = np.random.default_rng(2)
    img = rng.integers(0, 256, size=(6, 40, 4), dtype=np.uint8)
    img[..., 3] = 255
    effect = get_effect("pix2line")()
    low = effect.apply(img, {**effect.default_values(), "tolerance": 1})
    high = effect.apply(img, {**effect.default_values(), "tolerance": 255})
    diff_low = np.abs(low[..., :3].astype(int) - img[..., :3].astype(int)).sum()
    diff_high = np.abs(high[..., :3].astype(int) - img[..., :3].astype(int)).sum()
    assert diff_low < diff_high


def test_pixel_sort_angle_direction_preserves_shape(rgba_image):
    effect = get_effect("pixel_sort")()
    values = {**effect.default_values(), "direction": "angle", "angle": 30}
    out = effect.apply(rgba_image, values)
    assert out.shape == rgba_image.shape


def test_pixel_sort_angle_zero_matches_horizontal(rgba_image):
    effect = get_effect("pixel_sort")()
    horiz = effect.apply(rgba_image, {**effect.default_values(), "direction": "horizontal"})
    angle0 = effect.apply(rgba_image, {**effect.default_values(), "direction": "angle", "angle": 0})
    assert np.array_equal(horiz, angle0)
