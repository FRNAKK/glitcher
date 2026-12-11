"""Preferences dialog — generated from the registry in ``ui/settings.py``.

Sections on the left, one scrollable form per section on the right, one row per
``Setting`` (the way ``ParamPanel`` is generated from a ``Param`` list). Edits
are staged in the widgets and written on Apply/OK, through
``SettingsManager.set`` so the main window reacts live (theme, shortcut
scheme, autosave timer…). Options marked ``restart`` set
:attr:`SettingsDialog.restart_needed`; the caller offers the restart.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ui import settings
from ui.settings import SECTIONS, Setting
from ui.theme import SETTINGS_KEY_DARK, SETTINGS_KEY_FOLLOW, get_theme_manager
from ui.value_slider import ValueSlider

RESET_ALL_KEY = "advanced/reset_all"


class _Field:
    """One setting's control: how to read it, write it and which widget to show."""

    def __init__(self, widget: QWidget, read: Callable[[], Any], write: Callable[[Any], None]) -> None:
        self.widget = widget
        self.read = read
        self.write = write


def _muted(text: str, small: bool = True) -> QLabel:
    label = QLabel(text)
    label.setProperty("class", "muted-sm" if small else "muted")
    label.setWordWrap(True)
    return label


def _make_text_field(setting: Setting, parent: QWidget) -> _Field:
    edit = QLineEdit()
    edit.setPlaceholderText(setting.label)
    if setting.kind == "str":
        return _Field(edit, edit.text, edit.setText)
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.addWidget(edit, 1)
    button = QPushButton()
    row.addWidget(button)
    if setting.kind == "secret":
        edit.setEchoMode(QLineEdit.Password)
        button.setText("Show")
        button.setCheckable(True)
        button.toggled.connect(
            lambda shown: (edit.setEchoMode(QLineEdit.Normal if shown else QLineEdit.Password),
                           button.setText("Hide" if shown else "Show"))
        )
    else:  # path
        button.setText("Browse…")

        def browse() -> None:
            chosen = QFileDialog.getExistingDirectory(parent, setting.label, edit.text())
            if chosen:
                edit.setText(chosen)

        button.clicked.connect(browse)
    return _Field(holder, edit.text, edit.setText)


def _make_field(setting: Setting, parent: QWidget) -> _Field:
    kind = setting.kind
    if kind == "bool":
        box = QCheckBox(setting.label)
        return _Field(box, box.isChecked, lambda v: box.setChecked(bool(v)))
    if kind in ("int", "float"):
        slider = ValueSlider(
            setting.minimum, setting.maximum, setting.default,
            step=1 if kind == "int" else (setting.maximum - setting.minimum) / 100,
            default=setting.default, integer=kind == "int", label=setting.label,
        )
        return _Field(slider, slider.value, slider.setValue)
    if kind == "choice":
        combo = QComboBox()
        combo.setAccessibleName(setting.label)
        for value, label in setting.choices:
            combo.addItem(label, value)

        def write_choice(value: Any) -> None:
            index = combo.findData(value)
            combo.setCurrentIndex(max(index, 0))

        return _Field(combo, combo.currentData, write_choice)
    return _make_text_field(setting, parent)


class SettingsDialog(QDialog):
    def __init__(
        self,
        actions: Mapping[str, Callable[[], None]] | None = None,
        *,
        parent: QWidget | None = None,
    ) -> None:
        """``actions`` maps the key of each ``action``-kind setting to its
        handler; an action without a handler is shown disabled."""
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.restart_needed = False
        self._actions = dict(actions or {})
        self._fields: dict[str, _Field] = {}
        self._sections = [s for s in SECTIONS if settings.in_section(s)]  # empty ones stay hidden

        self._list = QListWidget()
        self._list.setAccessibleName("Settings sections")
        self._list.addItems(self._sections)
        self._list.setFixedWidth(self._list.fontMetrics().horizontalAdvance("Files & Autosave") + 56)
        self._stack = QStackedWidget()
        for section in self._sections:
            self._stack.addWidget(self._build_page(section))
        self._list.currentRowChanged.connect(self._stack.setCurrentIndex)

        body = QHBoxLayout()
        body.addWidget(self._list)
        body.addWidget(self._stack, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.RestoreDefaults | QDialogButtonBox.Apply | QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.RestoreDefaults).setText("Restore Defaults")
        buttons.button(QDialogButtonBox.RestoreDefaults).setToolTip("Reset this section to its defaults")
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._restore_section_defaults)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self._apply)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(body, 1)
        layout.addWidget(buttons)

        self._load_all()
        self._list.setCurrentRow(0)
        self.resize(self.fontMetrics().horizontalAdvance("M") * 75, self.fontMetrics().height() * 32)

    # ------------------------------------------------------------- building

    def _build_page(self, section: str) -> QWidget:
        content = QWidget()
        page = QVBoxLayout(content)
        page.setSpacing(18)
        title = QLabel(section)
        font = title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.25)
        title.setFont(font)
        page.addWidget(title)
        for setting in settings.in_section(section):
            page.addWidget(self._build_block(setting))
        page.addStretch(1)  # blocks keep their natural height however tall the page is
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(content)
        return scroll

    def _build_block(self, setting: Setting) -> QWidget:
        """One option: label (+ restart badge), the control, then its help."""
        block = QWidget()
        column = QVBoxLayout(block)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        if setting.kind == "action":
            button = QPushButton(setting.label)
            handler = self._action_handler(setting)
            button.setEnabled(handler is not None)
            if handler is not None:
                button.clicked.connect(lambda _checked=False, h=handler: h())
            column.addWidget(button, 0, Qt.AlignLeft)
        else:
            field = _make_field(setting, self)
            self._fields[setting.key] = field
            if setting.kind != "bool":  # a checkbox carries its own label
                heading = QLabel(setting.label)
                column.addWidget(heading)
            column.addWidget(field.widget)
            if setting.kind == "choice":
                field.widget.setMaximumWidth(field.widget.fontMetrics().horizontalAdvance("M") * 28)
            if setting.restart:
                column.addWidget(_muted("Requires restart"))
        if setting.help:
            column.addWidget(_muted(setting.help))
        return block

    def _action_handler(self, setting: Setting) -> Callable[[], None] | None:
        if setting.key == RESET_ALL_KEY:
            return self._reset_all
        return self._actions.get(setting.key)

    # ---------------------------------------------------------------- state

    def _load_all(self) -> None:
        self._shown: dict[str, Any] = {}
        for key, field in self._fields.items():
            # "Dark theme" shows the palette actually on screen: while following the system the stored
            # manual choice may say the opposite.
            field.write(get_theme_manager().is_dark if key == SETTINGS_KEY_DARK else settings.get(key))
            self._shown[key] = field.read()

    def _restore_section_defaults(self) -> None:
        section = self._sections[self._list.currentRow()]
        for setting in settings.in_section(section):
            if setting.key in self._fields:
                self._fields[setting.key].write(setting.default)

    def _apply(self) -> None:
        for key, field in self._fields.items():
            setting = settings.BY_KEY[key]
            if key in (SETTINGS_KEY_DARK, SETTINGS_KEY_FOLLOW):
                continue  # written together below, in one explicit order
            new = settings.coerce(setting, field.read())
            if setting.restart and new != settings.get(key):
                self.restart_needed = True
            settings.manager().set(key, new)

        self._apply_theme_fields()

    def _apply_theme_fields(self) -> None:
        """Dark + Follow, in one order. The manual preference becomes what the Dark box shows when the
        user touched it, or when they just switched Follow off (so the theme they saw stays). Follow is
        written last and always wins: Dark changed while Follow stays on only sets the preference."""
        dark, follow = self._fields.get(SETTINGS_KEY_DARK), self._fields.get(SETTINGS_KEY_FOLLOW)
        if dark is None or follow is None:
            return
        dark_now, follow_now = bool(dark.read()), bool(follow.read())
        turning_follow_off = self._shown[SETTINGS_KEY_FOLLOW] and not follow_now
        if dark_now != self._shown[SETTINGS_KEY_DARK] or turning_follow_off:
            settings.manager().set(SETTINGS_KEY_DARK, dark_now)
        settings.manager().set(SETTINGS_KEY_FOLLOW, follow_now)
        self._shown[SETTINGS_KEY_DARK], self._shown[SETTINGS_KEY_FOLLOW] = dark_now, follow_now

    def _accept(self) -> None:
        self._apply()
        self.accept()

    def _reset_all(self) -> None:
        answer = QMessageBox.question(
            self, "Reset all settings",
            "Return every option to its default? Your files and layout are not touched.",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
        )
        if answer != QMessageBox.Yes:
            return
        before = {s.key: settings.get(s.key) for s in settings.SETTINGS if s.restart}
        settings.manager().reset_all()
        if any(settings.get(key) != value for key, value in before.items()):
            self.restart_needed = True
        self._load_all()
