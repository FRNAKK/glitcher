"""Behavioral check for Image Lens — imports its module directly so it
registers for this test run without touching glitcher/effects/__init__.py.
"""

from __future__ import annotations

import numpy as np

import glitcher.effects.image_lens  # noqa: F401 — registers the effect
from glitcher import get_effect


def test_zero_strength_is_identity(rgba_image):
    effect = get_effect("image_lens")()
    values = {**effect.default_values(), "strength": 0.0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out, rgba_image)


def test_positive_strength_changes_shape_and_dtype(rgba_image):
    effect = get_effect("image_lens")()
    values = {**effect.default_values(), "strength": 25.0, "curve": "power"}
    out = effect.apply(rgba_image, values)
    assert out.shape == rgba_image.shape
    assert out.dtype == rgba_image.dtype
    assert not np.array_equal(out, rgba_image)
