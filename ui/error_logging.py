"""Persistent error logging + a global handler for exceptions Qt would
otherwise swallow silently (raised inside a slot/callback, not inside a
worker thread's own try/except).
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

LOG_DIR: Path = Path.home() / ".image_glitcher" / "logs"
LOG_FILE: Path = LOG_DIR / "glitcher.log"

logger = logging.getLogger("glitcher")


def setup_logging() -> None:
    """Configure the app-wide logger to write to LOG_FILE. Call once at startup."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def install_excepthook() -> None:
    """Route uncaught exceptions to the log instead of vanishing into Qt.

    Still calls the original hook too, so a terminal session keeps seeing
    the traceback as before — this only adds a persistent record.
    """
    original_hook = sys.excepthook

    def _hook(
        exc_type: type[BaseException], exc_value: BaseException, exc_tb: TracebackType | None
    ) -> None:
        logger.critical("Unhandled exception", exc_info=(exc_type, exc_value, exc_tb))
        original_hook(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook
