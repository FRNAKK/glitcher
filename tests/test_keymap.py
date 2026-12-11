"""Shortcut schemes: no key bound twice, every scheme covers the same actions."""

import pytest

from ui.keymap import COMMON, DEFAULT_SCHEME, HOLD_CLEAN_KEYS, SCHEMES, conflicts, keymap

# Bound outside the keymap as plain QShortcuts (main_window.py / ui/window/shortcuts.py).
FIXED_KEYS = {"ctrl+k", "ctrl+=", "ctrl++", "ctrl+-", "ctrl+0", "ctrl+1", "esc", "x", "[", "]",
              "shift+[", "shift+]", "{", "}", "shift+{", "shift+}"} | {str(d) for d in range(10)}


@pytest.mark.parametrize("scheme", sorted(SCHEMES))
def test_no_key_is_bound_twice(scheme):
    mapping = keymap(scheme)
    assert conflicts(mapping) == {}
    bound = {key.lower() for keys in mapping.values() for key in keys}
    assert bound.isdisjoint(FIXED_KEYS)


def test_every_scheme_overrides_the_same_actions():
    override_sets = {frozenset(overrides) for overrides in SCHEMES.values()}
    assert len(override_sets) == 1
    assert next(iter(override_sets)).isdisjoint(COMMON)


def test_photoshop_save_means_save_the_project():
    assert keymap("photoshop")["save_project_action"] == ["Ctrl+S"]
    assert keymap("glitcher")["save_action"] == ["Ctrl+S"]
    assert keymap("no-such-scheme") == keymap(DEFAULT_SCHEME)


@pytest.mark.parametrize("scheme", sorted(SCHEMES))
def test_hold_clean_keys_collide_with_no_shortcut(scheme):
    bound = {key.lower() for keys in keymap(scheme).values() for key in keys} | FIXED_KEYS
    assert bound.isdisjoint(k.lower() for k in HOLD_CLEAN_KEYS)
    assert "\\" in HOLD_CLEAN_KEYS and len(HOLD_CLEAN_KEYS) >= 2  # an alternative to backslash exists


def test_compare_and_proof_have_shortcuts():
    assert keymap("photoshop")["compare_action"] and keymap("photoshop")["proof_action"]


def test_preview_uses_hold_clean_keys():
    from PySide6.QtCore import Qt

    from ui.preview_overlays import PreviewOverlaysMixin

    codes = PreviewOverlaysMixin._hold_key_codes()
    assert codes == {int(Qt.Key_Backslash): False, int(Qt.Key_C): True}
