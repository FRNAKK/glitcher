"""Recently opened/saved images and projects — File ▸ Open Recent and the
welcome screen. Same ``QSettings`` mechanism as ``ui/recent_effects.py``.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings

from ui import settings

_SETTINGS_KEY = "files/recent"


def _stored() -> list[str]:
    value = QSettings().value(_SETTINGS_KEY, [])
    if isinstance(value, str):  # QSettings collapses a 1-item list to a bare string
        return [value] if value else []
    return [str(v) for v in value or []]


def get_recent_files() -> list[Path]:
    """Most recent first; files deleted or moved since are left out."""
    return [Path(p) for p in _stored() if Path(p).is_file()]


def record_recent_file(path: str | Path) -> None:
    resolved = str(Path(path).resolve())
    recent = [resolved] + [p for p in _stored() if p != resolved]
    QSettings().setValue(_SETTINGS_KEY, recent[: settings.get("files/recent_max")])


def clear_recent_files() -> None:
    QSettings().remove(_SETTINGS_KEY)
