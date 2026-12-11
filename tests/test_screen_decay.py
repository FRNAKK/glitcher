"""Behavioral checks for the Screen Decay effect (not yet wired into
glitcher/effects/__init__.py — import the module directly to register it for
this test run, per the coordinator's instructions).
"""

from __future__ import annotations

import numpy as np

import glitcher.effects.screen_decay  # noqa: F401 — registers "screen_decay"
from glitcher.registry import get_effect


def test_iterations_zero_is_identity(rgba_image):
    effect = get_effect("screen_decay")()
    values = {**effect.default_values(), "iterations": 0}
    out = effect.apply(rgba_image, values)
    assert np.array_equal(out, rgba_image)


def test_iterations_positive_changes_image_and_keeps_shape_dtype(rgba_image):
    effect = get_effect("screen_decay")()
    values = {**effect.default_values(), "iterations": 150, "seed": 3}
    out = effect.apply(rgba_image, values)
    assert out.shape == rgba_image.shape
    assert out.dtype == rgba_image.dtype
    assert not np.array_equal(out, rgba_image)


def test_does_not_mutate_input(rgba_image):
    before = rgba_image.copy()
    effect = get_effect("screen_decay")()
    effect.apply(rgba_image, {**effect.default_values(), "iterations": 50})
    assert np.array_equal(rgba_image, before)
