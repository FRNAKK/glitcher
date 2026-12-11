"""Preferences and interface scale: the Settings dialog, live application of
changed options, and View ▸ Interface Size.

A mixin of :class:`ui.main_window.MainWindow` (D55). Options are applied live
through ``SettingsManager.changed``; the few that need a restart (interface
scale, undo-step limit) offer one afterwards.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QProcess, QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import QMessageBox

from ui import settings
from ui.explorer.keys import ensure_template, keys_path
from ui.recent_files import clear_recent_files
from ui.settings_dialog import SettingsDialog
from ui.theme import get_theme_manager

SHOW_GUIDES_KEY = "window/show_guides"
AUTOSAVE_ENABLED_KEY = "files/autosave_enabled"
AUTOSAVE_MINUTES_KEY = "files/autosave_minutes"
PREVIEW_SIDE_KEY = "editing/preview_max_side"
KEYMAP_KEY = "ui/keymap"
DARK_KEY = "ui/dark_theme"
HISTORY_KEY = "editing/history_limit"
RECENT_KEY = "files/recent_max"


def restart_command() -> tuple[str, list[str]]:
    """The program and arguments that relaunch this exact process (works for
    ``python -m glitcher``, a console script and a plain script alike)."""
    return sys.orig_argv[0], list(sys.orig_argv[1:])


def next_scale(current: int, delta: int) -> int:
    """The interface scale ``delta`` steps from ``current`` (clamped to the
    available choices; ``delta == 0`` means back to 100%)."""
    if delta == 0:
        return settings.DEFAULT_SCALE
    choices = settings.SCALE_CHOICES
    index = choices.index(current) if current in choices else choices.index(settings.DEFAULT_SCALE)
    return choices[max(0, min(len(choices) - 1, index + delta))]


class SettingsMixin:
    def _build_settings_actions(self) -> None:
        """Called after ``_build_actions`` (needs ``show_guides_action``) and
        before the menus/keymap place these actions."""
        def action(attr: str, label: str, tip: str, slot) -> QAction:
            act = QAction(label, self)
            act.setStatusTip(tip)
            act.triggered.connect(lambda _checked=False: slot())
            setattr(self, attr, act)
            return act

        action("settings_action", "Settings…", "Open the preferences", self._open_settings)
        self.settings_action.setMenuRole(QAction.PreferencesRole)
        action("interface_larger_action", "Larger", "Make the whole interface bigger (after a restart)",
               lambda: self._step_interface_scale(1))
        action("interface_smaller_action", "Smaller", "Make the whole interface smaller (after a restart)",
               lambda: self._step_interface_scale(-1))
        action("interface_actual_action", "Actual Size", "Return the interface to 100% (after a restart)",
               lambda: self._step_interface_scale(0))

        # The guides toggle lives in the View menu/toolbar; keep the registry
        # (and so the Settings dialog) in step with it.
        self.show_guides_action.toggled.connect(lambda on: settings.manager().set(SHOW_GUIDES_KEY, on))
        settings.manager().changed.connect(self._on_setting_changed)

    # ----------------------------------------------------------- the dialog

    def _open_settings(self) -> None:
        dialog = SettingsDialog(
            {
                "files/clear_recent": self._clear_recent_files,
                "explorer/open_keys_file": self._open_keys_file,
                "advanced/open_log_folder": self._open_log_folder,
                "advanced/reset_layout": self._on_reset_layout,
            },
            parent=self,
        )
        dialog.exec()
        if dialog.restart_needed:
            self._offer_restart()

    def _open_keys_file(self) -> None:
        try:
            path = ensure_template()
        except OSError as exc:
            QMessageBox.warning(self, "API keys file", f"Could not create {keys_path()}:\n{exc.strerror or exc}")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.statusBar().showMessage(f"Could not open the API keys file; edit it by hand: {path}")

    def _clear_recent_files(self) -> None:
        clear_recent_files()
        self._refresh_recent_files()
        self.statusBar().showMessage("Recent files cleared")

    # ------------------------------------------------------ live application

    def _on_setting_changed(self, key: str) -> None:
        value = settings.get(key)
        if key == DARK_KEY:
            get_theme_manager().set_manual(value)
        elif key == KEYMAP_KEY:
            self._apply_keymap(value)
        elif key == SHOW_GUIDES_KEY:
            self.show_guides_action.setChecked(value)
        elif key == PREVIEW_SIDE_KEY:
            self._sync_preview_caches()
            self._schedule_preview()
        elif key in (AUTOSAVE_ENABLED_KEY, AUTOSAVE_MINUTES_KEY):
            self._apply_autosave_settings()
        elif key == RECENT_KEY:
            self._refresh_recent_files()

    def _apply_autosave_settings(self) -> None:
        self._autosave_timer.setInterval(settings.get(AUTOSAVE_MINUTES_KEY) * 60 * 1000)
        if settings.get(AUTOSAVE_ENABLED_KEY):
            self._autosave_timer.start()
        else:
            self._autosave_timer.stop()

    # ------------------------------------------------------ interface scale

    def _step_interface_scale(self, delta: int) -> None:
        current = settings.get(settings.SCALE_KEY)
        target = next_scale(current, delta)
        if target == current:
            self.statusBar().showMessage(f"Interface size is already {current}%")
            return
        settings.manager().set(settings.SCALE_KEY, target)
        self._offer_restart()

    def _offer_restart(self) -> None:
        box = QMessageBox(
            QMessageBox.Question, "Restart to apply",
            "Some changes take effect after Glitcher restarts.", parent=self,
        )
        restart = box.addButton("Restart Now", QMessageBox.AcceptRole)
        box.addButton("Later", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is restart:
            self._restart_app()

    def _restart_app(self) -> None:
        """Relaunch after ``close()`` has been accepted, so the unsaved-work
        guard in ``closeEvent`` still gets its say."""
        if self.close():
            program, args = restart_command()
            QProcess.startDetached(program, args)
