"""Contrast of every text/background and field-border pair, in both themes, and
the QSS rule that sizes come from the tokens (no Qt app needed)."""

import re

import pytest

from ui.theme import build_stylesheet
from ui.theme_tokens import DARK, LIGHT, METRICS, contrast

THEMES = [("dark", DARK), ("light", LIGHT)]
BACKGROUNDS = ("bg", "surface", "surface_alt")


@pytest.mark.parametrize("name,p", THEMES)
@pytest.mark.parametrize("fg", ("text", "muted", "accent"))
@pytest.mark.parametrize("bg", BACKGROUNDS)
def test_text_contrast(name, p, fg, bg):
    assert contrast(getattr(p, fg), getattr(p, bg)) >= 4.5, (name, fg, bg)


@pytest.mark.parametrize("name,p", THEMES)
@pytest.mark.parametrize("bg", BACKGROUNDS)
def test_border_strong_contrast(name, p, bg):
    assert contrast(p.border_strong, getattr(p, bg)) >= 3.0, (name, bg)


@pytest.mark.parametrize("name,p", THEMES)
def test_accent_readable_on_selection_tint(name, p):
    assert contrast(p.accent, p.selection_tint) >= 4.5
    assert contrast(p.text, p.selection_tint) >= 4.5


@pytest.mark.parametrize("name,p", THEMES)
def test_focus_is_accent_and_visible(name, p):
    assert p.focus == p.accent
    assert contrast(p.focus, p.surface) >= 3.0


def test_no_literal_font_size_in_qss():
    """Sizes come from METRICS: the stylesheet template must not hard-code them."""
    import inspect

    import ui.theme as theme

    assert not re.search(r"font-size:\s*\d", inspect.getsource(theme.build_stylesheet))
    allowed = {f"{v}px" for k, v in vars(METRICS).items() if k.startswith("font_")}
    for p in (DARK, LIGHT):
        assert set(re.findall(r"font-size:\s*(\d+px)", build_stylesheet(p))) <= allowed
