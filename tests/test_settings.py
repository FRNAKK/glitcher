"""The settings registry: well-formed, and ``coerce`` never lets garbage through."""

import pytest

from ui.settings import (
    BY_KEY,
    KINDS,
    SCALE_CHOICES,
    SECTIONS,
    SETTINGS,
    Setting,
    coerce,
    scale_environment,
)

GARBAGE = [None, "", "banana", [], {}, float("nan"), float("inf"), -10**9, 10**9, object()]
VALUE_SETTINGS = [s for s in SETTINGS if s.kind != "action"]


def test_keys_are_unique():
    assert len({s.key for s in SETTINGS}) == len(SETTINGS)


def test_kinds_and_sections_are_known():
    assert all(s.kind in KINDS for s in SETTINGS)
    assert all(s.section in SECTIONS for s in SETTINGS)


@pytest.mark.parametrize("setting", VALUE_SETTINGS, ids=lambda s: s.key)
def test_default_is_valid(setting):
    assert coerce(setting, setting.default) == setting.default
    if setting.kind == "choice":
        assert setting.default in [value for value, _ in setting.choices]
    if setting.kind in ("int", "float"):
        assert setting.minimum <= setting.default <= setting.maximum


@pytest.mark.parametrize("setting", VALUE_SETTINGS, ids=lambda s: s.key)
@pytest.mark.parametrize("raw", GARBAGE, ids=repr)
def test_garbage_falls_back_to_default(setting, raw):
    if setting.kind in ("str", "secret", "path") and isinstance(raw, str):
        pytest.skip("any string is a valid string")
    result = coerce(setting, raw)
    assert result == setting.default or result in [v for v, _ in setting.choices]


def test_choice_accepts_text_from_qsettings():
    assert coerce(BY_KEY["ui/scale"], "150") == 150
    assert coerce(BY_KEY["ui/scale"], "133") == 100  # not a choice -> default


def test_bool_accepts_text_from_qsettings():
    dark = BY_KEY["ui/dark_theme"]
    assert coerce(dark, "false") is False
    assert coerce(dark, "true") is True


def test_numbers_out_of_range_use_the_default():
    history = BY_KEY["editing/history_limit"]
    assert coerce(history, 100) == 100
    assert coerce(history, 5) == history.default
    assert coerce(history, "501") == history.default
    assert coerce(history, 100.5) == history.default  # int setting, not integral


def test_scale_choices_cover_80_to_200():
    assert SCALE_CHOICES[0] == 80 and SCALE_CHOICES[-1] == 200
    assert [v for v, _ in BY_KEY["ui/scale"].choices] == list(SCALE_CHOICES)


def test_scale_environment_respects_the_users_own_variable():
    assert scale_environment(150, {}) == {"QT_SCALE_FACTOR": "1.5"}
    assert scale_environment(80, {}) == {"QT_SCALE_FACTOR": "0.8"}
    assert scale_environment(100, {}) == {}
    assert scale_environment(150, {"QT_SCALE_FACTOR": "2"}) == {}


def test_existing_keys_are_kept_so_nothing_is_lost_on_upgrade():
    assert BY_KEY["ui/dark_theme"].kind == "bool"
    assert BY_KEY["ui/keymap"].default == "photoshop"
    assert BY_KEY["window/show_guides"].kind == "bool"


def test_setting_is_immutable():
    with pytest.raises(Exception):
        Setting("a", 1, "int", "A", "General").key = "b"
