"""Entry point of the Windows Glitcher.exe (PyInstaller, windowed: no console).

A windowed exe has no console, so sys.stdout/sys.stderr are None: anything
that prints (argparse, the original excepthook) would crash. Point them at
devnull; errors still reach ~/.image_glitcher/logs/glitcher.log.
"""

from __future__ import annotations

import os
import sys

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from glitcher.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
