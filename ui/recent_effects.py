"""Tracks recently-used effect names for the "+ Add effect" menu's Recent
section — shared by ``main_window.py`` and ``custom_effect_editor.py`` (same
anti-duplication reasoning as ``ui/effects_menu.py``, CLAUDE.md D24).

Persisted via ``QSettings`` (same mechanism as window geometry/theme) so the
list survives restarts — it's about *habits*, which don't reset per session.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings

MAX_RECENT = 6
_SETTINGS_KEY = "effects/recent"


def get_recent_effects() -> list[str]:
    value = QSettings().value(_SETTINGS_KEY, [])
    if isinstance(value, str):  # QSettings collapses a 1-item list to a bare string
        return [value] if value else []
    return list(value)


def record_recent_effect(name: str) -> None:
    recent = [name] + [n for n in get_recent_effects() if n != name]
    QSettings().setValue(_SETTINGS_KEY, recent[:MAX_RECENT])
