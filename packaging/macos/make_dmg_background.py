"""Draw the background of the Glitcher .dmg window: drag to Applications, then
the two first-launch steps. Sized for create-dmg --window-size 660 500, icons at
(165, 150) and (495, 150).

Usage: python packaging/macos/make_dmg_background.py OUT.png   (from the repo root)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QPolygonF  # noqa: E402

W, H = 660, 500
BG, PANEL, TEXT, MUTED, ACCENT, PINK = "#f5f6f8", "#ffffff", "#1a1d22", "#666c79", "#0f766e", "#be185d"

STEPS = [
    ("1", "Drag Glitcher onto the Applications folder, then open it from there."),
    ("2", "If macOS blocks it: System Settings › Privacy & Security ›\n"
          "at the bottom, “Open Anyway”. Only needed the first time."),
    ("3", "If it asks to record the screen (for the startup animation):\n"
          "enable Glitcher and choose “Quit & Reopen”. You can also decline."),
]


def font(px: int, bold: bool = False) -> QFont:
    f = QFont("Helvetica Neue")
    f.setPixelSize(px)
    f.setBold(bold)
    return f


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "build/dmg_background.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    img = QImage(W, H, QImage.Format_ARGB32)
    img.fill(QColor(BG))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)

    # Arrow from the app to Applications.
    pen = QPen(QColor(ACCENT), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    y = 140
    p.drawLine(QPointF(250, y), QPointF(400, y))
    p.setBrush(QColor(ACCENT))
    p.drawPolygon(QPolygonF([QPointF(412, y), QPointF(394, y - 12), QPointF(394, y + 12)]))
    p.setPen(QColor(ACCENT))
    p.setFont(font(13, bold=True))
    p.drawText(QRectF(230, y - 40, 190, 24), Qt.AlignCenter, "drag")

    # Steps panel.
    panel = QRectF(24, 240, W - 48, H - 260)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(PANEL))
    p.drawRect(panel)
    p.setPen(QColor(TEXT))
    p.setFont(font(15, bold=True))
    p.drawText(QRectF(panel.left() + 18, panel.top() + 12, panel.width() - 36, 22), Qt.AlignLeft, "First launch")
    top = panel.top() + 44
    for num, text in STEPS:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(PINK if num != "1" else ACCENT))
        p.drawEllipse(QRectF(panel.left() + 18, top, 22, 22))
        p.setPen(QColor("#ffffff"))
        p.setFont(font(13, bold=True))
        p.drawText(QRectF(panel.left() + 18, top, 22, 22), Qt.AlignCenter, num)
        p.setPen(QColor(TEXT))
        p.setFont(font(13))
        rect = QRectF(panel.left() + 52, top + 2, panel.width() - 66, 54)
        p.drawText(rect, Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, text)
        top += 60
    p.end()
    img.save(str(out), "PNG")
    print(f"background written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
