"""Behavioral checks for the Seam Slice effect."""

from __future__ import annotations

import numpy as np

from glitcher.registry import get_effect


def test_max_shift_zero_is_identity(rgba_image):
    effect = get_effect("seam_slice")()
    values = {**effect.default_values(), "max_shift": 0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out, rgba_image)


def test_bands_one_is_identity(rgba_image):
    effect = get_effect("seam_slice")()
    values = {**effect.default_values(), "bands": 1}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out, rgba_image)


def test_defaults_change_image_and_preserve_shape_dtype(rgba_image):
    effect = get_effect("seam_slice")()
    out = effect.apply(rgba_image, effect.default_values())
    assert out.shape == rgba_image.shape
    assert out.dtype == rgba_image.dtype
    assert not np.array_equal(out, rgba_image)


def test_does_not_mutate_input(rgba_image):
    before = rgba_image.copy()
    effect = get_effect("seam_slice")()
    effect.apply(rgba_image, effect.default_values())
    assert np.array_equal(rgba_image, before)
