"""Qt GUI for image_glitcher."""

from __future__ import annotations

__all__ = ["run"]


def run() -> int:
    """Launch the GUI. Qt is imported lazily so non-GUI modules in this
    package (e.g. batch export, image IO) can be used without a display."""
    from ui.app import run as _run

    return _run()
