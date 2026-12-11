"""Toolbar/panel icons: Phosphor Icons (MIT, see ``ui/assets/icons/phosphor/LICENSE``).

Each internal icon name maps to a Phosphor SVG. ``regular`` is the normal
look; ``fill`` is used for the checked state of checkable actions/buttons
(so an active tool reads as solid in the accent color). The SVGs use
``fill="currentColor"``, which is replaced with the requested color so
icons recolor with the theme.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QPushButton, QWidget

from ui.theme_tokens import CONTROL_H, ICON_MD

ICONS_DIR = Path(__file__).parent / "assets" / "icons" / "phosphor"
PROJECT_ICONS_DIR = ICONS_DIR.parent / "project"

# internal name -> Phosphor file stem
ICON_FILES: dict[str, str] = {
    "open": "folder-open", "save": "export", "save_project": "floppy-disk",
    "undo": "arrow-u-up-left", "redo": "arrow-u-up-right", "batch": "stack",
    "reset": "arrow-counter-clockwise", "save_recipe": "bookmark-simple",
    "sun": "sun", "moon": "moon", "dice": "dice-five", "lock": "lock-simple",
    "move": "arrows-out-cardinal", "pan": "hand", "brush": "paint-brush",
    "eraser": "eraser", "fill": "paint-bucket", "picker": "eyedropper",
    "text": "text-t", "mask": "circle-half", "guides": "frame-corners",
    "animate": "film-strip", "layers": "stack-simple", "duplicate": "copy",
    "merge": "arrows-merge", "flatten": "stack-minus",
    "flip_h": "flip-horizontal", "flip_v": "flip-vertical",
    "proof": "magnifying-glass", "compare": "square-split-horizontal",
    "help": "question", "add": "plus", "surprise": "sparkle",
    "arrow_up": "caret-up", "arrow_down": "caret-down", "trash": "trash",
    "zoom": "magnifying-glass-plus", "marquee": "selection",
    "ellipse_marquee": "circle-dashed", "lasso": "lasso",
    "transform": "bounding-box", "history": "clock-counter-clockwise",
    "settings": "gear-six", "explore": "compass", "refresh": "arrows-clockwise",
    "download": "download-simple", "image": "image", "link": "link-simple",
    "info": "info", "search": "magnifying-glass", "check": "check", "close": "x",
    "warning": "warning", "key": "key", "globe": "globe-simple",
    "swap": "arrows-left-right",
    "float": "arrow-square-out", "dock": "arrow-square-in",
}

# Rendered once per device-pixel ratio so icons stay crisp on Retina/HiDPI
# screens — a single 1x pixmap gets upscaled (and blurred) by Qt at 2x.
_PIXEL_RATIOS = (1, 2, 3)


@lru_cache(maxsize=None)
def _svg_source(stem: str, weight: str) -> str:
    own = PROJECT_ICONS_DIR / f"{stem}.svg"  # project-original icons have no regular/fill pair
    if own.exists():
        return own.read_text(encoding="utf-8")
    return (ICONS_DIR / weight / f"{stem}.svg").read_text(encoding="utf-8")


@lru_cache(maxsize=1024)
def _render_icon(name: str, color: str, size: int, ratio: int, weight: str) -> QPixmap:
    svg = _svg_source(ICON_FILES[name], weight).replace("currentColor", color)
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pixmap


DISABLED_OPACITY = 0.35


def _faded(pixmap: QPixmap) -> QPixmap:
    out = QPixmap(pixmap.size())
    out.setDevicePixelRatio(pixmap.devicePixelRatio())
    out.fill(Qt.transparent)
    painter = QPainter(out)
    painter.setOpacity(DISABLED_OPACITY)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    return out


def make_icon(name: str, color: str, size: int = ICON_MD, active_color: str | None = None) -> QIcon:
    """Icon in ``color``; with ``active_color`` the checked (On) state uses the
    solid ``fill`` weight in that color. The Disabled mode is drawn here, faded:
    the style's generated one kept a light icon as bright as an enabled one, so a
    disabled toolbar (under the explorer) or button looked usable."""
    icon = QIcon()
    for ratio in _PIXEL_RATIOS:
        off = _render_icon(name, color, size, ratio, "regular")
        icon.addPixmap(off, QIcon.Normal, QIcon.Off)
        icon.addPixmap(_faded(off), QIcon.Disabled, QIcon.Off)
        if active_color is not None:
            on = _render_icon(name, active_color, size, ratio, "fill")
            icon.addPixmap(on, QIcon.Normal, QIcon.On)
            icon.addPixmap(on, QIcon.Active, QIcon.On)
            icon.addPixmap(_faded(on), QIcon.Disabled, QIcon.On)
    return icon


ICON_BUTTON_SIZE = CONTROL_H


class IconButton(QPushButton):
    """A square, icon-only button that redraws its icon on a theme switch.

    Subscribes with a bound method, so Qt drops the connection when the
    button is destroyed (a lambda would outlive it and crash on the next
    toggle)."""

    def __init__(self, icon_name: str, tooltip: str, parent: QWidget | None = None,
                 size: int = ICON_BUTTON_SIZE, icon_size: int = ICON_MD) -> None:
        super().__init__(parent)
        from ui.theme import get_theme_manager  # local: ui.theme must stay import-light

        self._icon_name = icon_name
        self.setProperty("class", "icon")
        self.setToolTip(tooltip)
        self.setCursor(Qt.PointingHandCursor)
        self._icon_size = icon_size
        self.setFixedSize(size, size)
        self._refresh_icon()
        get_theme_manager().changed.connect(self._refresh_icon)

    def setToolTip(self, tip: str) -> None:  # noqa: N802 (Qt override)
        super().setToolTip(tip)
        self.setAccessibleName(tip.split("\n")[0])  # an icon has no text: VoiceOver reads this

    def setCheckable(self, checkable: bool) -> None:  # noqa: N802 (Qt override)
        super().setCheckable(checkable)
        self._refresh_icon()  # checkable buttons get the filled "on" icon

    def _refresh_icon(self) -> None:
        from ui.theme import get_theme_manager

        palette = get_theme_manager().palette
        active = palette.accent if self.isCheckable() else None
        self.setIcon(make_icon(self._icon_name, palette.text, self._icon_size, active_color=active))
        self.setIconSize(QSize(self._icon_size, self._icon_size))
