"""Behavioral checks for the VHS Tape effect."""

from __future__ import annotations

import numpy as np

from glitcher.registry import get_effect


def test_no_blur_no_jitter_no_noise_is_near_noop(rgba_image):
    effect = get_effect("vhs_tape")()
    values = {**effect.default_values(), "chroma_blur": 1, "jitter": 0, "chroma_noise": 0.0}
    out = effect.apply(rgba_image, values)
    diff = np.abs(out[..., :3].astype(int) - rgba_image[..., :3].astype(int))
    assert diff.max() <= 1  # luma+chroma split/recombine float round-trip


def test_defaults_change_image_and_keep_shape_dtype(rgba_image):
    effect = get_effect("vhs_tape")()
    out = effect.apply(rgba_image, effect.default_values())
    assert out.shape == rgba_image.shape
    assert out.dtype == rgba_image.dtype
    assert not np.array_equal(out, rgba_image)


def test_does_not_mutate_input(rgba_image):
    before = rgba_image.copy()
    effect = get_effect("vhs_tape")()
    effect.apply(rgba_image, effect.default_values())
    assert np.array_equal(rgba_image, before)
