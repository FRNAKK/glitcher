"""Each effect: same shape/dtype out, source untouched."""

from __future__ import annotations

import numpy as np
import pytest

from glitcher import all_effects
from glitcher.base import EFFECT_CATEGORIES


@pytest.mark.parametrize("cls", all_effects(), ids=lambda c: c.name)
def test_effect_preserves_shape_and_dtype(cls, rgba_image):
    effect = cls()
    source_copy = rgba_image.copy()
    out = effect.apply(rgba_image, effect.default_values())
    assert out.shape == rgba_image.shape
    assert out.dtype == np.uint8
    assert np.array_equal(rgba_image, source_copy), f"{cls.name} mutated input"


@pytest.mark.parametrize("cls", all_effects(), ids=lambda c: c.name)
def test_effect_returns_new_array(cls, rgba_image):
    effect = cls()
    out = effect.apply(rgba_image, effect.default_values())
    assert out is not rgba_image


@pytest.mark.parametrize("cls", all_effects(), ids=lambda c: c.name)
def test_effect_and_params_are_documented(cls):
    effect = cls()
    assert effect.description, f"{cls.name} has no description"
    for p in effect.params:
        assert p.help, f"{cls.name}.{p.name} has no help text"


_MIN_DESCRIPTION_CHARS = 40
_MIN_HELP_CHARS = 20


@pytest.mark.parametrize("cls", all_effects(), ids=lambda c: c.name)
def test_effect_and_params_are_documented_with_enough_detail(cls):
    """Stage 6 of the pro-UI-tools plan ("hint everywhere"): the same idea as
    test_effect_and_params_are_documented above, which only checked
    non-empty — some early descriptions/help strings turned out to be
    technically present but too short to actually help an artist (e.g. a
    one-word description). A minimum length is a blunt proxy for "says
    something", but it's the same proxy that worked well for
    test_effect_and_params_are_documented, and it's mechanically checkable."""
    effect = cls()
    assert len(effect.description) >= _MIN_DESCRIPTION_CHARS, (
        f"{cls.name}.description is only {len(effect.description)} chars: {effect.description!r}"
    )
    for p in effect.params:
        assert len(p.help) >= _MIN_HELP_CHARS, (
            f"{cls.name}.{p.name}.help is only {len(p.help)} chars: {p.help!r}"
        )


@pytest.mark.parametrize("cls", all_effects(), ids=lambda c: c.name)
def test_effect_has_a_known_category(cls):
    effect = cls()
    assert effect.category in EFFECT_CATEGORIES, (
        f"{cls.name} has category {effect.category!r}, not one of {EFFECT_CATEGORIES}"
    )
    assert effect.category != "Custom", f"{cls.name} is a built-in effect but left on the default 'Custom' category"
