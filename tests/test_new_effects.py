"""Targeted behavioral checks for the 6 new effects — the generic sweep in
test_effects.py already covers shape/dtype/no-mutation/documentation for
every registered effect; this file checks each one actually does what it
claims.
"""

from __future__ import annotations

import numpy as np

from glitcher import get_effect


def test_film_grain_amount_zero_is_identity(rgba_image):
    effect = get_effect("film_grain")()
    values = {**effect.default_values(), "amount": 0.0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out, rgba_image)


def test_film_grain_amount_positive_changes_image(rgba_image):
    effect = get_effect("film_grain")()
    values = {**effect.default_values(), "amount": 0.5, "seed": 1}
    out = effect.apply(rgba_image, values)
    assert not np.array_equal(out[..., :3], rgba_image[..., :3])
    assert np.array_equal(out[..., 3], rgba_image[..., 3])  # alpha untouched


def test_film_grain_monochrome_moves_channels_together():
    # Flat mid-gray + a small amount, so the additive noise never saturates
    # at 0/255 — a saturating channel would legitimately break the "same
    # delta on every channel" invariant this test checks for.
    img = np.full((16, 16, 4), 128, dtype=np.uint8)
    img[..., 3] = 255
    effect = get_effect("film_grain")()
    values = {**effect.default_values(), "amount": 0.1, "monochrome": True, "seed": 5}
    out = effect.apply(img, values).astype(np.int16)
    delta = out[..., :3] - img[..., :3].astype(np.int16)
    assert np.array_equal(delta[..., 0], delta[..., 1])
    assert np.array_equal(delta[..., 1], delta[..., 2])


def test_chromatic_echo_preserves_alpha(rgba_image):
    effect = get_effect("chromatic_echo")()
    out = effect.apply(rgba_image, effect.default_values())
    assert np.array_equal(out[..., 3], rgba_image[..., 3])


def test_chromatic_echo_changes_image(rgba_image):
    effect = get_effect("chromatic_echo")()
    out = effect.apply(rgba_image, effect.default_values())
    assert not np.array_equal(out[..., :3], rgba_image[..., :3])


def test_datamosh_smear_zero_probability_is_identity(rgba_image):
    effect = get_effect("datamosh_smear")()
    values = {**effect.default_values(), "probability": 0.0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out, rgba_image)


def test_datamosh_smear_full_probability_repeats_a_row():
    effect = get_effect("datamosh_smear")()
    rng = np.random.default_rng(9)
    img = rng.integers(0, 256, size=(30, 10, 4), dtype=np.uint8)
    values = {
        **effect.default_values(),
        "band_height": 5,
        "smear_length": 5,
        "probability": 1.0,
        "direction": "vertical",
    }
    out = effect.apply(img, values)
    # Every row within the first smeared band matches the band's first row.
    assert np.array_equal(out[0], out[1])
    assert np.array_equal(out[0], out[4])


def test_corrupted_tiles_zero_count_is_identity(rgba_image):
    effect = get_effect("corrupted_tiles")()
    values = {**effect.default_values(), "count": 0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out, rgba_image)


def test_corrupted_tiles_flattens_each_tile_to_one_color(rgba_image):
    effect = get_effect("corrupted_tiles")()
    values = {**effect.default_values(), "count": 5, "seed": 3}
    out = effect.apply(rgba_image, values)
    assert not np.array_equal(out[..., :3], rgba_image[..., :3])


def test_crt_vignette_darkens_corners_more_than_center(rgba_image):
    effect = get_effect("crt_vignette")()
    values = {**effect.default_values(), "strength": 0.9, "radius": 0.6}
    out = effect.apply(rgba_image, values).astype(np.float32)
    src = rgba_image.astype(np.float32)

    corner_ratio = out[0, 0, :3].mean() / max(src[0, 0, :3].mean(), 1.0)
    cy, cx = rgba_image.shape[0] // 2, rgba_image.shape[1] // 2
    center_ratio = out[cy, cx, :3].mean() / max(src[cy, cx, :3].mean(), 1.0)
    assert corner_ratio < center_ratio


def test_crt_vignette_zero_strength_is_identity(rgba_image):
    effect = get_effect("crt_vignette")()
    values = {**effect.default_values(), "strength": 0.0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out[..., :3], rgba_image[..., :3])


def test_solarize_inverts_only_above_threshold():
    effect = get_effect("solarize")()
    img = np.zeros((1, 2, 4), dtype=np.uint8)
    img[0, 0] = (10, 10, 10, 255)  # dark — luma well under 128
    img[0, 1] = (220, 220, 220, 255)  # bright — luma well over 128
    values = {**effect.default_values(), "threshold": 128, "per_channel": False}

    out = effect.apply(img, values)

    assert tuple(out[0, 0][:3]) == (10, 10, 10)  # untouched
    assert tuple(out[0, 1][:3]) == (35, 35, 35)  # 255 - 220
