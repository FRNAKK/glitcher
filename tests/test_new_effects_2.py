"""Targeted behavioral checks for the second batch of new effects (mosaic,
glow, kaleidoscope, dither) and the channel_swap/wave_distort enrichments —
see test_new_effects.py for the first batch.
"""

from __future__ import annotations

import numpy as np

from glitcher import get_effect


def test_mosaic_flattens_each_block_to_one_color():
    rng = np.random.default_rng(4)
    img = rng.integers(0, 256, size=(24, 24, 4), dtype=np.uint8)
    effect = get_effect("mosaic")()
    values = {**effect.default_values(), "block_size": 8}

    out = effect.apply(img, values)

    for y in range(0, 24, 8):
        for x in range(0, 24, 8):
            block = out[y : y + 8, x : x + 8, :3]
            assert np.all(block == block[0, 0]), "block is not a single flat color"


def test_mosaic_block_size_one_is_close_to_identity():
    rng = np.random.default_rng(5)
    img = rng.integers(0, 256, size=(10, 10, 4), dtype=np.uint8)
    effect = get_effect("mosaic")()
    values = {**effect.default_values(), "block_size": 1}
    out = effect.apply(img, values)
    assert np.array_equal(out[..., :3], img[..., :3])


def test_glow_zero_strength_is_identity(rgba_image):
    effect = get_effect("glow")()
    values = {**effect.default_values(), "strength": 0.0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out[..., :3], rgba_image[..., :3])


def test_glow_brightens_a_dark_neighbor_of_a_bright_spot():
    img = np.zeros((40, 40, 4), dtype=np.uint8)
    img[..., 3] = 255
    img[18:22, 18:22, :3] = 255  # a small bright square in the middle
    effect = get_effect("glow")()
    values = {**effect.default_values(), "threshold": 100, "blur_radius": 10, "strength": 1.5}

    out = effect.apply(img, values)

    # A neighboring pixel that started fully black should pick up some glow.
    assert int(out[18, 10, :3].sum()) > 0


def test_kaleidoscope_is_4fold_symmetric():
    rng = np.random.default_rng(6)
    img = rng.integers(0, 256, size=(20, 20, 4), dtype=np.uint8)
    effect = get_effect("kaleidoscope")()
    out = effect.apply(img, effect.default_values())

    h, w = out.shape[:2]
    cy, cx = h // 2, w // 2
    top_left = out[:cy, :cx]
    top_right = out[:cy, w - cx :]
    bottom_left = out[h - cy :, :cx]
    bottom_right = out[h - cy :, w - cx :]

    assert np.array_equal(top_right, top_left[:, ::-1])
    assert np.array_equal(bottom_left, top_left[::-1, :])
    assert np.array_equal(bottom_right, top_left[::-1, ::-1])


def test_dither_stays_within_declared_levels():
    rng = np.random.default_rng(7)
    img = rng.integers(0, 256, size=(16, 16, 4), dtype=np.uint8)
    effect = get_effect("dither")()
    levels = 4
    values = {**effect.default_values(), "levels": levels}

    out = effect.apply(img, values)

    step = 255.0 / (levels - 1)
    allowed = {round(i * step) for i in range(levels)}
    assert set(np.unique(out[..., :3])) <= allowed


def test_channel_swap_mix_zero_is_identity(rgba_image):
    effect = get_effect("channel_swap")()
    values = {**effect.default_values(), "order": "BGR", "mix": 0.0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out[..., :3], rgba_image[..., :3])


def test_channel_swap_mix_one_matches_full_swap(rgba_image):
    effect = get_effect("channel_swap")()
    full = effect.apply(rgba_image, {**effect.default_values(), "order": "BGR", "mix": 1.0})
    default_mix = effect.apply(rgba_image, {**effect.default_values(), "order": "BGR"})
    assert np.array_equal(full, default_mix)


def test_wave_distort_zero_jitter_is_deterministic_and_unaffected_by_seed():
    rng = np.random.default_rng(8)
    img = rng.integers(0, 256, size=(20, 20, 4), dtype=np.uint8)
    effect = get_effect("wave_distort")()
    base = {**effect.default_values(), "jitter": 0.0}
    a = effect.apply(img, {**base, "seed": 1})
    b = effect.apply(img, {**base, "seed": 2})
    assert np.array_equal(a, b)


def test_wave_distort_jitter_changes_the_result():
    rng = np.random.default_rng(9)
    img = rng.integers(0, 256, size=(20, 20, 4), dtype=np.uint8)
    effect = get_effect("wave_distort")()
    plain = effect.apply(img, {**effect.default_values(), "jitter": 0.0})
    jittered = effect.apply(img, {**effect.default_values(), "jitter": 0.8, "seed": 1})
    assert not np.array_equal(plain, jittered)
