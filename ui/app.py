"""Application entry point — creates QApplication and shows main window."""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication

import glitcher.effects  # noqa: F401  — registers all effects on import
from glitcher.custom_effects import register_all_custom_effects
from ui.app_icon import make_app_icon
from ui.error_logging import install_excepthook, setup_logging
from ui import settings
from ui.main_window import MainWindow
from ui.splash import DURATION_MS, GlitchSplash
from ui.theme import apply_theme


def apply_saved_scale() -> None:
    """Interface size (D60): Qt reads ``QT_SCALE_FACTOR`` only when the
    ``QApplication`` is created, so the saved scale is read here, before it,
    from the same ``QSettings`` file the app uses later (same org/app names).
    A ``QT_SCALE_FACTOR`` already in the environment wins."""
    store = QSettings(settings.ORGANIZATION, settings.APPLICATION)
    os.environ.update(settings.scale_environment(settings.get(settings.SCALE_KEY, store), os.environ))


def run() -> int:
    setup_logging()
    install_excepthook()
    if QApplication.instance() is None:
        apply_saved_scale()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setOrganizationName(settings.ORGANIZATION)
    app.setApplicationName(settings.APPLICATION)
    app.setWindowIcon(make_app_icon())
    # Splash first: GlitchSplash grabs the desktop as it is and covers the screen
    # with that still picture, which looks exactly like the desktop. The main
    # window is built and shown underneath while nothing moves (building it blocks
    # the event loop for ~0.7 s), so the animation itself never stalls.
    splash = GlitchSplash(app)
    try:
        splash.show_still()
        settings.migrate_legacy_keys()
        register_all_custom_effects()
        apply_theme(app)
        # Network work of the welcome screen waits for the animation to end.
        MainWindow.startup_hold_ms = DURATION_MS
        window = MainWindow()
        # Maximized, not fullscreen: keeps the native title bar with the
        # minimize / maximize-restore / close buttons. F11 still toggles fullscreen.
        window.showMaximized()
        app.processEvents()
        splash.intro()
        splash.outro()
        window.raise_()
        window.activateWindow()
    finally:
        # Never leave the screen covered by the frozen screenshot.
        if splash.isVisible():
            splash.close()
    # First launch only: the guided tour (ui/tour.py), once the splash has gone.
    QTimer.singleShot(300, window.start_first_run_tour)
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
