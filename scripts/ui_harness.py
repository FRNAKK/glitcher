"""Run UI scenarios against a real MainWindow, offscreen, with real assertions.

    .venv/bin/python scripts/ui_harness.py OUTDIR [scenario ...] [--scale 1.5] [--theme light]

Scenarios live in ``scripts/ui_scenarios/<name>.py`` (each defines ``run(h)``);
with none named, all of them run. Screenshots (``h.shot``) land in OUTDIR —
open them with the Read tool: looking at the UI is part of the work (Fatti
#18). Exit code is 0 only if every ``h.check`` passed, no scenario raised and
no uncaught exception/``critical`` dialog happened (a watchdog also kills a
hung run with a traceback).

Isolation: a throwaway QSettings store in this run's temp dir (never the real
one, never shared with a parallel run), the autosave file redirected to a temp
dir, message boxes answered automatically.
"""

from __future__ import annotations

import argparse
import faulthandler
import importlib
import os
import sys
import tempfile
import time
import traceback
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCENARIOS_DIR = Path(__file__).resolve().parent / "ui_scenarios"
SETTINGS_ORG = "image_glitcher_harness"  # never "image_glitcher": that is Paolo's real settings


def scenario_names() -> list[str]:
    return sorted(p.stem for p in SCENARIOS_DIR.glob("*.py") if not p.name.startswith("_"))


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("outdir", type=Path)
    parser.add_argument("scenarios", nargs="*", help=f"any of: {', '.join(scenario_names())} (default: all)")
    parser.add_argument("--scale", type=float, default=None, help="QT_SCALE_FACTOR, e.g. 1.5")
    parser.add_argument("--theme", choices=("dark", "light"), default="dark")
    parser.add_argument("--size", default="1600x1000", help="window size WxH (default 1600x1000)")
    parser.add_argument("--watchdog", type=int, default=600,
                        help="seconds before a hung run is killed (the whole suite takes ~2-3 min)")
    return parser.parse_args(argv)


class Harness:
    """What a scenario gets: the window ``w`` plus helpers."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.out: Path = args.outdir
        self.out.mkdir(parents=True, exist_ok=True)
        self.scenario = ""
        self.theme: str = args.theme
        self.size = tuple(int(v) for v in args.size.lower().split("x"))
        self.results: list[tuple[str, bool]] = []  # ("scenario: label", passed)
        self.errors: list[str] = []
        self.w = None  # the current MainWindow
        self.tmp = Path(tempfile.mkdtemp(prefix="glitcher_harness_"))

    # ------------------------------------------------------------ plumbing

    def pump(self, seconds: float = 0.8) -> None:
        from PySide6.QtCore import QCoreApplication

        end = time.time() + seconds
        while time.time() < end:
            QCoreApplication.processEvents()
            time.sleep(0.02)

    def new_window(self, size=None):
        from ui.main_window import MainWindow
        from ui.theme import get_theme_manager

        # A scenario that flipped the theme must not leak it into the next one.
        get_theme_manager().set_dark(self.theme == "dark")
        size = size or self.size

        self.w = MainWindow()
        self.w.resize(*size)
        self.w.show()
        self.w.activateWindow()
        self.pump()
        return self.w

    def close_window(self) -> None:
        if self.w is not None:
            self.w.close()
            self.w.deleteLater()
            self.pump(0.2)
            self.w = None

    def error(self, text: str) -> None:
        self.errors.append(f"[{self.scenario}] {text}")
        lines = text.strip().splitlines()
        print("ERROR", lines[-1] if lines else text)

    # ----------------------------------------------------------- assertions

    def check(self, label: str, cond) -> bool:
        ok = bool(cond)
        self.results.append((f"{self.scenario}: {label}", ok))
        print("ok  " if ok else "FAIL", label)
        return ok

    def step(self, label: str, fn, settle: float = 0.6) -> bool:
        """Run ``fn``; passes unless it raises."""
        try:
            fn()
            self.pump(settle)
        except Exception:
            self.error(f"{label}\n{traceback.format_exc()}")
            return self.check(label, False)
        return self.check(label, True)

    # -------------------------------------------------------------- helpers

    def shot(self, name: str, widget=None) -> Path:
        self.pump(0.3)
        path = self.out / f"{self.scenario}_{name}.png"
        (widget or self.w).grab().save(str(path))
        print("saved", path)
        return path

    def image(self, name: str) -> str:
        """Path of a test image: Paolo's ``img_test/<name>`` when found (here
        or in a parent checkout, it is untracked), else a synthetic stand-in."""
        override = os.environ.get("IMG_TEST")
        for base in ([Path(override)] if override else []) + [p / "img_test" for p in (ROOT, *ROOT.parents)]:
            if (base / name).is_file():
                return str(base / name)
        return str(self._synthetic(name))

    def _synthetic(self, name: str) -> Path:
        import numpy as np
        from PIL import Image

        path = self.tmp / name
        if not path.exists():
            rng = np.random.default_rng(zlib.crc32(name.encode()))
            y, x = np.mgrid[0:800, 0:1200]
            arr = np.stack([x / 1200 * 255, y / 800 * 255, (x + y) % 256], axis=-1)
            arr = (arr * 0.8 + rng.integers(0, 50, arr.shape)).clip(0, 255).astype(np.uint8)
            Image.fromarray(arr).save(path)
        return path

    def load(self, name: str = "people.png", settle: float = 1.5) -> None:
        self.w._load_path(name if os.path.isabs(name) else self.image(name))
        self.wait_open()
        self.pump(settle)

    def wait_open(self, timeout: float = 30.0) -> None:
        """Pump until the window's async open (worker + queue) has been adopted."""
        from PySide6.QtCore import QCoreApplication

        end = time.time() + timeout
        while (self.w._open_worker is not None or self.w._open_queue) and time.time() < end:
            QCoreApplication.processEvents()
            time.sleep(0.01)

    def add_steps(self, names=("pixel_sort", "rgb_shift", "scanlines")) -> None:
        from glitcher import get_effect

        for n in names:
            self.w._add_step(get_effect(n))
        self.pump(2.5)

    def key(self, widget, key, modifiers=None, settle: float = 0.4) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(widget, key, Qt.NoModifier if modifiers is None else modifiers)
        self.pump(settle)

    def mouse(self, widget, kind: str, pos, modifiers=None) -> None:
        """Send a real mouse event to ``widget`` (``QTest.mouseMove`` does not
        hold a button down, which a drag needs). ``kind``: press|move|release."""
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        event_type = {"press": QEvent.MouseButtonPress, "move": QEvent.MouseMove,
                      "release": QEvent.MouseButtonRelease}[kind]
        button = Qt.NoButton if kind == "move" else Qt.LeftButton
        held = Qt.NoButton if kind == "release" else Qt.LeftButton
        local = QPointF(pos)
        event = QMouseEvent(event_type, local, widget.mapToGlobal(local), button, held,
                            Qt.NoModifier if modifiers is None else modifiers)
        QApplication.sendEvent(widget, event)
        QApplication.processEvents()

    def click(self, widget, pos, modifiers=None) -> None:
        self.mouse(widget, "press", pos, modifiers)
        self.mouse(widget, "release", pos, modifiers)
        self.pump(0.3)

    def drag(self, widget, start, end, modifiers=None, steps: int = 6, release: bool = True) -> None:
        from PySide6.QtCore import QPointF

        a, b = QPointF(start), QPointF(end)
        self.mouse(widget, "press", a, modifiers)
        for i in range(1, steps + 1):
            self.mouse(widget, "move", a + (b - a) * (i / steps), modifiers)
        if release:
            self.mouse(widget, "release", b, modifiers)
        self.pump(0.3)


def install_isolation(h: Harness, args: argparse.Namespace):
    """Everything that must be set up before the first MainWindow."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

    app = QApplication(sys.argv[:1])
    app.setOrganizationName(SETTINGS_ORG)
    app.setApplicationName("harness")
    # One store per process (Fatti #39): the native macOS store is shared by every harness run
    # on the machine, so a parallel run's clear() / saved window state landed in this one's
    # restore ("saved Layers height survives a restart" flake, 103 -> 115).
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(h.tmp / "settings"))
    QSettings().clear()
    from ui import settings as ui_settings

    ui_settings.manager().set("explorer/fetch_on_start", False)  # no network from a harness run

    import glitcher.effects  # noqa: F401  (registers the effects)
    from glitcher.custom_effects import register_all_custom_effects

    register_all_custom_effects()
    from ui.theme import apply_theme, get_theme_manager

    apply_theme(app)
    get_theme_manager().set_dark(args.theme == "dark")

    import ui.window.file_io as file_io

    file_io.AUTOSAVE_PATH = h.tmp / "autosave.glitchproj"

    # No modal dialog may block a headless run.
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.critical = staticmethod(lambda *a, **k: h.error(f"critical dialog: {a[1:3]}") or QMessageBox.Ok)
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(h.tmp / "harness.glitchproj"), ""))

    def hook(exc_type, exc, tb):
        h.error("".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = hook
    return app


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    faulthandler.dump_traceback_later(args.watchdog, exit=True)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "win32":  # offscreen on Windows finds no font at all without this: every glyph a box
        os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    if args.scale:
        os.environ["QT_SCALE_FACTOR"] = str(args.scale)
    sys.path.insert(0, str(SCENARIOS_DIR.parent))
    sys.path.insert(0, str(ROOT))  # the checkout this script lives in, not an installed copy

    names = args.scenarios or scenario_names()
    unknown = [n for n in names if n not in scenario_names()]
    if unknown:
        print(f"unknown scenario(s): {unknown}; available: {scenario_names()}")
        return 2

    h = Harness(args)
    app = install_isolation(h, args)
    for name in names:
        h.scenario = name
        print(f"=== {name}")
        module = importlib.import_module(f"ui_scenarios.{name}")
        try:
            h.new_window()
            module.run(h)
        except Exception:
            h.error(f"scenario raised\n{traceback.format_exc()}")
            h.check("scenario completed", False)
        finally:
            try:
                h.close_window()
            except Exception:
                h.error(f"closing the window\n{traceback.format_exc()}")

    failed = [label for label, ok in h.results if not ok]
    print(f"\n{len(h.results) - len(failed)}/{len(h.results)} checks passed, {len(h.errors)} error(s)")
    for label in failed:
        print("  FAILED:", label)
    for text in h.errors:
        print("  ERROR:", text[-1500:])
    faulthandler.cancel_dump_traceback_later()
    app.quit()
    return 1 if failed or h.errors else 0


if __name__ == "__main__":
    sys.exit(main())
