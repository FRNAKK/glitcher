"""Render the runtime-drawn app icon (ui/app_icon.py) into a macOS .iconset folder.

Usage: python packaging/macos/make_iconset.py build/glitcher.iconset   (from the repo root)
then:  iconutil -c icns build/glitcher.iconset -o build/glitcher.icns   (macOS only)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication  # noqa: E402

from ui.app_icon import render_app_icon  # noqa: E402

# iconutil wants exactly these names: icon_<size>x<size>[@2x].png
SIZES = [16, 32, 128, 256, 512]


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "build/glitcher.iconset")
    out.mkdir(parents=True, exist_ok=True)
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    for size in SIZES:
        render_app_icon(size).save(str(out / f"icon_{size}x{size}.png"), "PNG")
        render_app_icon(size * 2).save(str(out / f"icon_{size}x{size}@2x.png"), "PNG")
    print(f"iconset written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
