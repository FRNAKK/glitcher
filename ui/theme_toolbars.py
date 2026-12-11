"""QSS for the toolbars, their buttons (tool / toggle / keyboard focus) and the color swatch.

Split out of ``ui/theme.py:build_stylesheet`` to keep that file small; the text lands at the
same place in the global stylesheet, so cascade order is unchanged."""

from __future__ import annotations

from ui.theme_tokens import Metrics, Palette


def toolbar_rules(p: Palette, m: Metrics) -> str:
    return f"""QToolBar {{
    background: {p.bg};
    border: none;
    spacing: {m.space_xs}px;
    padding: {m.space_xs}px;
}}
QToolBar#toolsToolbar {{
    spacing: 0;
    padding: {m.space_xs}px;
}}
QToolBar#toolsToolbar::separator {{
    height: 1px;
    margin: {m.space_xs}px {m.space_sm}px;
    background: {p.border};
}}
QPushButton[class="swatch"] {{
    border: 1px solid {p.border_strong};
    border-radius: {m.radius_sm}px;
    padding: 0;
}}
QPushButton[class="swatch"]:focus {{
    border: 2px solid {p.focus};
}}
QToolButton[class="swatch-mini"] {{
    padding: 0;
}}
QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {m.radius}px;
    padding: {m.pad_tool};
}}
QToolButton:hover {{
    background: {p.surface_alt};
}}
/* a command with its name beside the icon: a soft pill, so the main actions read first */
QToolButton[class="labeled"] {{
    padding: {m.space_xs}px {m.space_sm}px;
}}
QToolButton:pressed {{
    background: {p.surface_alt};
}}
QToolButton:disabled {{
    color: {p.muted};
}}
QToolButton:checked {{
    background: {p.selection_tint};
    border: 1px solid {p.accent};
    color: {p.accent};
    font-weight: 600;
}}
/* keyboard focus (declared after :checked so it wins): a ring on a plain tool, and a
   text-colored ring on a selected one, so neither looks like "selected" or "selected, unfocused" */
QToolButton:focus {{
    background: {p.surface_alt};
    border: 1px solid {p.focus};
}}
QToolButton:checked:focus {{
    background: {p.selection_tint};
    border: 1px solid {p.text};
}}
/* a mode switch, not a tool: underline only, no fill */
QToolButton[class="toggle"] {{
    border-bottom: 2px solid transparent;
}}
QToolButton[class="toggle"]:checked {{
    background: transparent;
    border: 1px solid transparent;
    border-bottom: 2px solid {p.accent};
}}
QToolButton[class="toggle"]:focus {{
    background: transparent;
    border: 1px solid {p.focus};
    border-bottom: 2px solid {p.focus};
}}
QToolButton[class="toggle"]:checked:focus {{
    background: transparent;
    border: 1px solid {p.focus};
    border-bottom: 2px solid {p.accent};
}}
"""
