"""Behavioral checks for the Grain Resynth effect."""

from __future__ import annotations

import numpy as np

from glitcher.registry import get_effect


def test_amount_zero_is_identity(rgba_image):
    effect = get_effect("grain_resynth")()
    values = {**effect.default_values(), "amount": 0.0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out, rgba_image)


def test_amount_positive_changes_image_and_preserves_shape_dtype(rgba_image):
    effect = get_effect("grain_resynth")()
    values = {**effect.default_values(), "amount": 0.8, "grain_size": 8}
    out = effect.apply(rgba_image, values)
    assert out.shape == rgba_image.shape
    assert out.dtype == rgba_image.dtype
    assert not np.array_equal(out, rgba_image)


def test_too_small_for_grid_is_identity():
    effect = get_effect("grain_resynth")()
    tiny = np.zeros((4, 4, 4), dtype=np.uint8)
    tiny[..., 3] = 255
    out = effect.apply(tiny, {**effect.default_values(), "grain_size": 16})
    assert np.array_equal(out, tiny)


def test_does_not_mutate_input(rgba_image):
    before = rgba_image.copy()
    effect = get_effect("grain_resynth")()
    effect.apply(rgba_image, {**effect.default_values(), "amount": 0.8})
    assert np.array_equal(rgba_image, before)
