"""Render the runtime-drawn app icon (ui/app_icon.py) into a multi-size .ico.

Usage: python packaging/windows/make_icon.py OUT.ico   (from the repo root)
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from ui.app_icon import render_app_icon  # noqa: E402

SIZES = [16, 24, 32, 48, 64, 128, 256]


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "build/glitcher.ico")
    out.parent.mkdir(parents=True, exist_ok=True)
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    render_app_icon(256).save(buffer, "PNG")
    image = Image.open(io.BytesIO(bytes(buffer.data()))).convert("RGBA")
    image.save(out, format="ICO", sizes=[(s, s) for s in SIZES])
    print(f"icon written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
