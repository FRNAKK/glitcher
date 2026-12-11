"""Phosphor icon assets and loader."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PySide6.QtCore import QByteArray
from PySide6.QtSvg import QSvgRenderer

from ui.icons import ICON_FILES, ICONS_DIR, PROJECT_ICONS_DIR, make_icon

ROOT = Path(__file__).resolve().parent.parent
STEMS = sorted(set(ICON_FILES.values()))


@pytest.mark.parametrize("weight", ["regular", "fill"])
@pytest.mark.parametrize("stem", STEMS)
def test_svg_exists_and_is_valid(qapp, stem, weight):
    own = PROJECT_ICONS_DIR / f"{stem}.svg"
    path = own if own.exists() else ICONS_DIR / weight / f"{stem}.svg"
    assert path.is_file()
    assert QSvgRenderer(QByteArray(path.read_bytes())).isValid()


def test_license_shipped():
    assert (ICONS_DIR / "LICENSE").is_file()


def test_make_icon_not_null(qapp):
    for name in ICON_FILES:
        assert not make_icon(name, "#ffffff").isNull()
        assert not make_icon(name, "#ffffff", active_color="#ff0000").isNull()


def test_active_color_adds_on_state(qapp):
    from PySide6.QtGui import QIcon

    plain = make_icon("brush", "#ffffff")
    active = make_icon("brush", "#ffffff", active_color="#ff0000")
    off = active.pixmap(20, 20, QIcon.Normal, QIcon.Off).toImage()
    on = active.pixmap(20, 20, QIcon.Normal, QIcon.On).toImage()
    assert off != on  # fill weight in accent color differs from regular
    assert plain.pixmap(20, 20, QIcon.Normal, QIcon.On).toImage() == plain.pixmap(20, 20).toImage()


def test_disabled_mode_is_faded(qapp):
    """A disabled toolbar under the explorer looked enabled: the style's generated
    Disabled pixmap of a white icon stayed white."""
    from PySide6.QtGui import QIcon

    icon = make_icon("brush", "#ffffff", active_color="#ff0000")
    for state in (QIcon.Off, QIcon.On):
        normal = icon.pixmap(20, 20, QIcon.Normal, state).toImage()
        disabled = icon.pixmap(20, 20, QIcon.Disabled, state).toImage()
        alpha = lambda img: max(img.pixelColor(x, y).alpha() for x in range(20) for y in range(20))  # noqa: E731
        assert alpha(disabled) < alpha(normal) * 0.5


def test_every_literal_icon_name_is_mapped():
    used = set()
    for path in (ROOT / "ui").rglob("*.py"):
        used |= set(re.findall(r'(?:make_icon|IconButton)\(\s*"([a-z_]+)"', path.read_text()))
    assert used, "scan found no icon names"
    assert used <= set(ICON_FILES), used - set(ICON_FILES)
