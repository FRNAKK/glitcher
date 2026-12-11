"""Behavioral checks for the Fractalize effect (not yet wired into
glitcher/effects/__init__.py — import the module directly to register it for
this test run, per the coordinator's instructions).
"""

from __future__ import annotations

import numpy as np

import glitcher.effects.fractalize  # noqa: F401 — registers "fractalize"
from glitcher.registry import get_effect


def test_mix_zero_is_identity(rgba_image):
    effect = get_effect("fractalize")()
    values = {**effect.default_values(), "mix": 0.0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out, rgba_image)


def test_mix_positive_changes_image_and_keeps_shape_dtype(rgba_image):
    effect = get_effect("fractalize")()
    values = {**effect.default_values(), "mix": 0.8}
    out = effect.apply(rgba_image, values)
    assert out.shape == rgba_image.shape
    assert out.dtype == rgba_image.dtype
    assert not np.array_equal(out, rgba_image)


def test_does_not_mutate_input(rgba_image):
    before = rgba_image.copy()
    effect = get_effect("fractalize")()
    effect.apply(rgba_image, effect.default_values())
    assert np.array_equal(rgba_image, before)
