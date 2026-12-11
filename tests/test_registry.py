"""Registry sanity checks."""

from __future__ import annotations

import pytest

from glitcher import all_effects, get_effect


def test_all_effects_unique_and_nonempty():
    effects = all_effects()
    names = [c.name for c in effects]
    labels = [c.label for c in effects]
    assert len(effects) >= 11
    assert len(set(names)) == len(names)
    assert len(set(labels)) == len(labels)


def test_get_effect_round_trip():
    for cls in all_effects():
        assert get_effect(cls.name) is cls


def test_get_effect_unknown_raises():
    with pytest.raises(KeyError):
        get_effect("does_not_exist")
