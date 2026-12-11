"""Startup glitch: the screen "breaks", Glitcher takes it over, then tears away.

No splash window: ``GlitchSplash`` covers the primary screen with a still
screenshot of it, glitches the desktop as if the PC were failing, blacks it out
like a lost signal and, out of the noise, assembles the app icon, the GLITCHER
wordmark (decoded from corrupted characters) and the credits typed like a
terminal line. When the main window is ready the whole screen tears apart in
horizontal strips and reveals it.

Drawn at runtime like the app icon (D4), from the dark theme tokens. The
single-file exe has no PyInstaller splash on purpose: nothing appears while it
unpacks, so the first thing seen is the desktop breaking.
"""

from __future__ import annotations

import random
import sys
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from ui.app_icon import render_app_icon
from ui.theme import DARK

CREDITS = "ideato ed elaborato da Gabriele Franchino e Paolo Cante"
WORDMARK = "GLITCHER"
_NOISE = "#%&@$!?/\\<>[]{}=+*01█▓▒░"
_INTRO_S, _OUTRO_S = 3.9, 0.55
DURATION_MS = round((_INTRO_S + _OUTRO_S) * 1000)  # whole animation


def _font(pixel_size: float, weight: QFont.Weight = QFont.Normal, mono: bool = False) -> QFont:
    font = QFont("Consolas") if mono else QFont()
    if mono:
        font.setStyleHint(QFont.Monospace)
    font.setPixelSize(max(1, round(pixel_size)))
    font.setWeight(weight)
    return font


def _wordmark_font(px: float) -> QFont:
    font = _font(px, QFont.Black)
    font.setLetterSpacing(QFont.AbsoluteSpacing, px * 0.28)
    return font


def _tinted(image: QImage, color: str) -> QImage:
    """``image`` multiplied by ``color``: one colour channel of the picture."""
    tinted = image.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    painter = QPainter(tinted)
    painter.setCompositionMode(QPainter.CompositionMode_Multiply)
    painter.fillRect(tinted.rect(), QColor(color))
    painter.end()
    return tinted


def _split_text(painter: QPainter, pos: QPointF, text: str, split: float, color: str) -> None:
    """Text with its magenta/cyan channels pulled ``split`` px apart."""
    if split > 0.3:
        for c, dx in ((DARK.accent_alt, -split), (DARK.accent, split)):
            col = QColor(c)
            col.setAlpha(210)
            painter.setPen(col)
            painter.drawText(pos + QPointF(dx, 0), text)
    painter.setPen(QColor(color))
    painter.drawText(pos, text)


def _scanlines(painter: QPainter, rect: QRectF, step: float, alpha: int) -> None:
    if alpha <= 0:
        return
    line = QColor(0, 0, 0, alpha)
    y = rect.top()
    while y < rect.bottom():
        painter.fillRect(QRectF(rect.left(), y, rect.width(), 1), line)
        y += step


class _Layer:
    """A picture plus its cyan and magenta channels, ready to be glitched."""

    def __init__(self, image: QImage) -> None:
        self.base = QPixmap.fromImage(image)
        self.cyan = QPixmap.fromImage(_tinted(image, DARK.accent))
        self.magenta = QPixmap.fromImage(_tinted(image, DARK.accent_alt))

    def draw(self, painter: QPainter, target: QRectF, k: float, rng: random.Random, unit: float) -> None:
        """Draw into ``target`` (logical px) glitched by ``k`` in 0-1; ``unit`` sizes
        the displacements (bigger for the whole screen than for the icon)."""
        sx = self.base.width() / target.width()
        sy = self.base.height() / target.height()
        full = QRectF(0, 0, self.base.width(), self.base.height())
        painter.drawPixmap(target, self.base, full)
        if k <= 0.01:
            return
        split = 9 * unit * k * rng.uniform(0.4, 1.0)
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode_Plus)
        painter.setOpacity(painter.opacity() * min(1.0, 0.9 * k))
        painter.drawPixmap(target.translated(-split, 0), self.magenta, full)
        painter.drawPixmap(target.translated(split, 0), self.cyan, full)
        painter.restore()
        for _ in range(int(2 + 14 * k)):
            y = rng.uniform(0, target.height())
            h = rng.choice((1, 2, 3, 5, 8, 14, 24, 40)) * (0.5 + k) * unit
            dx = rng.uniform(-60, 60) * k * unit
            pix = rng.choice((self.base, self.base, self.cyan, self.magenta))
            painter.drawPixmap(
                QRectF(target.left() + dx, target.top() + y, target.width(), h),
                pix,
                QRectF(0, y * sy, full.width(), h * sy),
            )
        # Inverted bands: what makes a light desktop look broken too (the channel
        # split above barely shows on white).
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode_Difference)
        for _ in range(int(3 * k + rng.random() * k)):
            h = rng.choice((2, 4, 10, 24, 60)) * unit * k
            painter.fillRect(
                QRectF(target.left(), target.top() + rng.uniform(0, target.height()), target.width(), h),
                QColor(rng.choice(("#ffffff", DARK.accent, DARK.accent_alt))),
            )
        painter.restore()
        # Blocks of corrupted data: a stretched sliver of the picture, or a flat colour.
        for _ in range(int(6 * k)):
            w, h = rng.uniform(8, 90) * k * unit, rng.uniform(1, 6) * unit
            x, y = rng.uniform(0, target.width() - 1), rng.uniform(0, target.height() - 1)
            if rng.random() < 0.5:
                painter.drawPixmap(
                    QRectF(target.left() + x, target.top() + y, w * 2, h),
                    self.base,
                    QRectF(x * sx, y * sy, max(1.0, w * sx * 0.2), h * sy),
                )
            else:
                c = QColor(rng.choice((DARK.accent, DARK.accent_alt, DARK.text)))
                c.setAlpha(rng.randint(60, 200))
                painter.fillRect(QRectF(target.left() + x, target.top() + y, w, h), c)


def _may_capture_screen() -> bool:
    """True when the desktop can be grabbed: always off macOS. On macOS only once
    Screen Recording is granted; when it is not, ask for it. macOS shows its own
    dialog the first time only; a grant takes effect at the next launch, and
    macOS itself offers "Quit & Reopen", which restarts Glitcher with the full
    splash. This launch starts from a dark screen."""
    if sys.platform != "darwin":
        return True
    try:
        import ctypes
        import ctypes.util

        path = ctypes.util.find_library("CoreGraphics") or (
            "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
        )
        cg = ctypes.cdll.LoadLibrary(path)
        cg.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
        if cg.CGPreflightScreenCaptureAccess():
            return True
        cg.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
        return bool(cg.CGRequestScreenCaptureAccess())
    except (OSError, AttributeError):
        return False


class GlitchSplash(QWidget):
    """Full-screen startup glitch (see the module docstring).

    Startup is single-threaded (building ``MainWindow`` blocks the event loop), so
    the animation runs in two bursts that pump events themselves: ``intro()`` and
    ``outro()``. In between the last intro frame stays still. ``run()`` in
    ``ui/app.py`` closes it in a ``finally``, so a failure can never leave the
    screen covered."""

    def __init__(self, app: QApplication) -> None:
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self._app = app
        self._rng = random.Random()
        screen = app.primaryScreen()
        ratio = screen.devicePixelRatio() if screen else 1.0
        self._desktop: _Layer | None = None
        if screen is not None:
            # macOS: a screenshot needs the Screen Recording permission, asked for
            # by _may_capture_screen; without it the splash starts from a dark
            # screen instead of the broken desktop.
            if _may_capture_screen():
                shot = screen.grabWindow(0)
                if not shot.isNull():
                    self._desktop = _Layer(shot.toImage())
            self.setGeometry(screen.geometry())
        else:
            self.resize(1280, 720)
        self._icon = _Layer(render_app_icon(round(150 * ratio)))
        # Animation state, all 0-1 except the counts.
        self._desk_k = 0.0  # glitch of the desktop
        self._black = 0.0  # how far the desktop is blacked out
        self._icon_k, self._icon_alpha = 1.0, 0.0
        self._word_k, self._word_resolved = 1.0, -1.0  # chars decoded; <0: not shown
        self._typed = -1  # credit chars typed; <0: not shown
        self._cursor = True
        self._tear: tuple[QPixmap, float] | None = None  # outro: snapshot, progress
        self._strips: list[tuple[float, float, float]] = []
        self._snap: QPixmap | None = None  # the still frame the outro tears up

    # -- painting --------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802 — Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        if self._tear is not None:
            self._paint_tear(painter, *self._tear)
            return
        rng = self._rng
        whole = QRectF(self.rect())
        if self._desktop is not None:
            self._desktop.draw(painter, whole, self._desk_k, rng, unit=2.5)
        else:
            painter.fillRect(whole, QColor(DARK.bg))
        if self._black > 0:
            shade = QColor(DARK.bg)
            shade.setAlphaF(min(1.0, self._black))
            painter.fillRect(whole, shade)
        cx, cy = whole.center().x(), whole.center().y()
        if self._icon_alpha > 0:
            painter.save()
            painter.setOpacity(self._icon_alpha)
            self._icon.draw(painter, QRectF(cx - 75, cy - 190, 150, 150), self._icon_k, rng, unit=1.0)
            painter.restore()
        if self._word_resolved >= 0:
            self._paint_wordmark(painter, cx, cy + 40, rng)
        if self._typed >= 0:
            self._paint_credits(painter, cx, cy + 92)
        _scanlines(painter, whole, 3, round(60 * self._black))

    def _paint_wordmark(self, painter: QPainter, cx: float, baseline: float, rng: random.Random) -> None:
        font = _wordmark_font(64)
        painter.setFont(font)
        n = int(self._word_resolved)
        text = "".join(c if i < n else rng.choice(_NOISE) for i, c in enumerate(WORDMARK))
        width = QFontMetricsF(font).horizontalAdvance(WORDMARK)
        jitter = rng.uniform(-6, 6) * self._word_k
        split = 2.5 + 10 * self._word_k * rng.uniform(0.3, 1.0)
        _split_text(painter, QPointF(cx - width / 2 + jitter, baseline), text, split, DARK.text)

    def _paint_credits(self, painter: QPainter, cx: float, baseline: float) -> None:
        font = _font(15, mono=True)
        painter.setFont(font)
        metrics = QFontMetricsF(font)
        x = cx - metrics.horizontalAdvance(CREDITS) / 2
        shown = CREDITS[: self._typed]
        painter.setPen(QColor(DARK.muted))
        painter.drawText(QPointF(x, baseline), shown)
        if self._cursor:
            painter.fillRect(
                QRectF(
                    x + metrics.horizontalAdvance(shown) + 2,
                    baseline - metrics.ascent() + 2,
                    metrics.horizontalAdvance("M"),
                    metrics.ascent(),
                ),
                QColor(DARK.accent),
            )

    def _paint_tear(self, painter: QPainter, snap: QPixmap, t: float) -> None:
        """Outro: the last frame cut into strips that slide apart, channels split."""
        w = self.width()
        sy = snap.height() / max(1, self.height())
        push = t * t * w * 1.3
        for top, height, direction in self._strips:
            dx = direction * push
            if t > 0.05:
                painter.save()
                painter.setCompositionMode(QPainter.CompositionMode_Plus)
                painter.setOpacity(0.5)
                painter.fillRect(QRectF(dx - 14 * t * direction, top, w, height), QColor(DARK.accent_alt))
                painter.restore()
            painter.drawPixmap(QRectF(dx, top, w, height), snap, QRectF(0, top * sy, snap.width(), height * sy))

    # -- animation -------------------------------------------------------
    def _play(self, seconds: float, step) -> None:
        """Run ``step`` at a steady 60 fps for ``seconds`` (sleeping only what is
        left of each frame, so slow frames are not made slower)."""
        frame = 1 / 60
        start = time.perf_counter()
        deadline = start
        while (t := (time.perf_counter() - start) / seconds) < 1.0:
            step(t, self._rng)
            self.repaint()
            self._app.processEvents()
            deadline += frame
            wait = deadline - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
            else:
                deadline = time.perf_counter()

    def show_still(self) -> None:
        """Cover the screen with the untouched screenshot (looks like the desktop)
        and warm up the glitch drawing, so the first animated frames do not hitch."""
        self.show()
        self.raise_()
        self._app.processEvents()
        self._desk_k, self._icon_alpha, self._word_resolved, self._typed = 1.0, 1.0, 1, 1
        self.grab()  # paints every layer once, off screen
        # Glyph caches: every noise character (some come from a fallback font,
        # slow the first time) and the credits.
        scratch = QImage(64, 64, QImage.Format_ARGB32_Premultiplied)
        painter = QPainter(scratch)
        for font, text in ((_wordmark_font(64), _NOISE + WORDMARK), (_font(15, mono=True), CREDITS)):
            painter.setFont(font)
            painter.drawText(QPointF(0, 50), text)
        painter.end()
        self._desk_k, self._icon_alpha, self._word_resolved, self._typed = 0.0, 0.0, -1.0, -1
        self._app.processEvents()

    def intro(self) -> None:
        """The screen breaks up and goes dark; Glitcher assembles in the middle."""
        if not self.isVisible():
            self.show()
        self.raise_()
        self._app.processEvents()

        def step(t: float, rng: random.Random) -> None:
            spike = 0.45 if rng.random() < 0.12 else 0.0
            sec = t * _INTRO_S
            # 0-0.75 s: the desktop goes wrong, harder and harder, and blacks out.
            u = min(1.0, sec / 0.5)
            self._desk_k = min(1.0, u**1.3 + spike * u) if sec < 0.75 else max(0.0, 1 - (sec - 0.75) * 3)
            self._black = min(0.985, 0.985 * max(0.0, (sec - 0.15) / 0.55))
            # 0.45-1.0 s: the icon comes out of the noise.
            if sec > 0.45:
                v = min(1.0, (sec - 0.45) / 0.55)
                self._icon_alpha = min(1.0, v * 3)
                self._icon_k = min(1.0, (1 - v) ** 1.5 + (spike if v < 0.85 else 0.0))
            # 0.6-1.15 s: the wordmark decodes letter by letter.
            if sec > 0.6:
                v = min(1.0, (sec - 0.6) / 0.55)
                self._word_resolved = v * len(WORDMARK)
                self._word_k = (1 - v) + (spike * 0.6 if v < 1 else 0.0)
            # 1.0-2.0 s: the credits are typed, then they stay up to the end.
            if sec > 1.0:
                v = min(1.0, (sec - 1.0) / 1.0)
                self._typed = int(v * len(CREDITS))
                self._cursor = v < 1 or int(sec * 8) % 2 == 0
            # Once the picture is still, take the outro's snapshot now: grabbing
            # the whole screen costs a few frames, invisible here, a hitch later.
            if sec > 2.4 and self._snap is None:
                self._cursor = True
                self._snap = self.grab()

        self._play(_INTRO_S, step)
        self._desk_k, self._black, self._icon_k, self._icon_alpha = 0.0, 0.985, 0.0, 1.0
        self._word_k, self._word_resolved, self._typed, self._cursor = 0.0, len(WORDMARK), len(CREDITS), True
        self.repaint()
        self._app.processEvents()

    def outro(self) -> None:
        """The whole screen tears into strips that slide away, revealing the app."""
        self.raise_()
        snap = self._snap if self._snap is not None else self.grab()
        rng = self._rng
        self._strips, y = [], 0.0
        while y < self.height():
            h = rng.choice((6, 10, 18, 30, 48, 80))
            self._strips.append((y, h, rng.choice((-1.0, 1.0)) * rng.uniform(0.4, 1.4)))
            y += h

        def step(t: float, _rng: random.Random) -> None:
            self._tear = (snap, t)
            self.setWindowOpacity(1.0 - t**2)

        self._play(_OUTRO_S, step)
        self.close()
