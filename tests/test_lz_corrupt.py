"""Behavioral checks for the LZ Corrupt effect."""

from __future__ import annotations

import numpy as np

from glitcher.registry import get_effect


def test_events_zero_is_identity(rgba_image):
    effect = get_effect("lz_corrupt")()
    values = {**effect.default_values(), "events": 0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out, rgba_image)


def test_events_positive_changes_image_and_preserves_shape_dtype(rgba_image):
    effect = get_effect("lz_corrupt")()
    values = {**effect.default_values(), "events": 40}
    out = effect.apply(rgba_image, values)
    assert out.shape == rgba_image.shape
    assert out.dtype == rgba_image.dtype
    assert not np.array_equal(out, rgba_image)
    # Alpha untouched — only RGB bytes are corrupted.
    assert np.array_equal(out[..., 3], rgba_image[..., 3])


def test_does_not_mutate_input(rgba_image):
    before = rgba_image.copy()
    effect = get_effect("lz_corrupt")()
    effect.apply(rgba_image, {**effect.default_values(), "events": 40})
    assert np.array_equal(rgba_image, before)
