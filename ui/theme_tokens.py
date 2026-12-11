"""Design tokens: palettes, type scale, spacing and the contrast math (Qt-free).

``ui/theme.py`` turns these into the app stylesheet; ``tests/test_theme_tokens.py``
checks the contrast of every pair that carries text or a field border.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    bg: str
    surface: str
    surface_alt: str
    border: str
    border_strong: str  # field outlines: >= 3:1 on bg and surface (WCAG 1.4.11)
    text: str
    muted: str
    accent: str
    focus: str  # keyboard focus ring (same hue as accent)
    selection_tint: str  # fill of a checked tool / selected row
    accent_alt: str
    warn: str
    danger: str


DARK = Palette(
    bg="#111317",
    surface="#171a1f",
    surface_alt="#1f232a",
    border="#272b33",
    border_strong="#6b7584",
    text="#e8eaed",
    muted="#8b93a1",
    accent="#3ee6e4",
    focus="#3ee6e4",
    selection_tint="#173a3e",
    accent_alt="#ff3ea5",
    warn="#ffb648",
    danger="#ff5468",
)

LIGHT = Palette(
    bg="#f5f6f8",
    surface="#ffffff",
    surface_alt="#eceef2",
    border="#d7dbe2",
    border_strong="#808794",
    text="#1a1d22",
    muted="#666c79",  # #6b7280 was 4.16:1 on surface_alt
    accent="#0f766e",
    focus="#0f766e",
    selection_tint="#dcefec",
    accent_alt="#be185d",
    warn="#b45309",
    danger="#ba1a1a",
)


# One scale for the whole UI (px). Spacing steps, control heights, icon sizes and a
# three-level type scale; QSS and custom widgets read these, never a bare number.
SPACE_XS, SPACE_SM, SPACE_MD, SPACE_LG = 4, 8, 12, 16
# Rounded since the 2026-12 "friendlier UI" pass (replaces D13's square corners): one place
# to change it. RADIUS_SM is for small marks (checkboxes, scroll handles, list rows).
RADIUS = 6
RADIUS_SM = 4
CONTROL_H = 30  # fields, tabs, toolbar buttons, icon buttons
CONTROL_H_LG = 34  # push buttons
ICON_SM, ICON_MD = 16, 20  # title-bar buttons / toolbar and panel buttons
HIT_MIN = 24  # smallest clickable target (title-bar buttons)
FONT_CAPTION, FONT_BODY, FONT_HEADING = 12, 13, 15  # hierarchy: caption < body < heading


@dataclass(frozen=True)
class Metrics:
    """Type scale and paddings the QSS reads (px)."""

    space_xs: int = SPACE_XS
    space_sm: int = SPACE_SM
    space_md: int = SPACE_MD
    space_lg: int = SPACE_LG
    radius: int = RADIUS
    radius_sm: int = RADIUS_SM
    control_h: int = CONTROL_H
    control_h_lg: int = CONTROL_H_LG
    hit_min: int = HIT_MIN
    font_sm: int = FONT_CAPTION
    font_base: int = FONT_BODY
    font_lg: int = FONT_HEADING
    font_title: int = 24  # welcome screen only
    pad_tight: str = "1px 0"
    pad_tab: str = f"0 {SPACE_MD}px"  # height comes from control_h
    pad_field: str = f"{SPACE_XS}px {SPACE_SM}px"
    pad_tool: str = f"{SPACE_XS}px"  # + the 1px (transparent) border
    pad_button: str = f"{SPACE_XS}px {SPACE_LG}px"  # 32px high with the min-height in the QSS
    pad_item: str = f"{SPACE_SM}px {SPACE_MD}px"
    pad_menu: str = f"{SPACE_SM}px {SPACE_LG}px"
    pad_header: str = f"{SPACE_SM}px {SPACE_MD}px"
    pad_note: str = "0 0 0 22px"


METRICS = Metrics()


def _linear(channel: int) -> float:
    c = channel / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(color: str) -> float:
    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def contrast(a: str, b: str) -> float:
    """WCAG 2 contrast ratio between two ``#rrggbb`` colors."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)
