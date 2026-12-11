"""Light/dark theming applied app-wide via QSS.

Call :func:`apply_theme` once, right after constructing the QApplication.
Everything else — icons, the preview canvas, muted labels — reads colors
through :func:`get_theme_manager` so a toggle re-renders live instead of
requiring a restart.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from ui import settings
from ui.theme_toolbars import toolbar_rules
from ui.theme_tokens import DARK, LIGHT, METRICS, Palette

SETTINGS_KEY_DARK = "ui/dark_theme"
SETTINGS_KEY_FOLLOW = "ui/follow_system_theme"


def build_stylesheet(p: Palette) -> str:
    m = METRICS
    return f"""
* {{
    font-size: {m.font_base}px;
}}

QMainWindow, QWidget {{
    background: {p.bg};
    color: {p.text};
}}

QToolTip {{
    background: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    padding: {m.pad_field};
    border-radius: {m.radius}px;
}}

#effectPreviewPopup {{
    background: {p.surface};
    border: 1px solid {p.border};
}}

QLabel {{
    color: {p.text};
    background: transparent;
}}
QLabel[class="muted"] {{
    color: {p.muted};
}}
QLabel[class="muted-sm"] {{
    color: {p.muted};
    font-size: {m.font_sm}px;
}}

QLabel[class="error"] {{
    color: {p.danger};
}}

QPushButton {{
    background: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: {m.radius}px;
    padding: {m.pad_button};
    min-height: {m.control_h_lg - 2 - 2 * m.space_xs}px;
    color: {p.text};
}}
QPushButton:hover {{
    border-color: {p.border_strong};
}}
QPushButton:pressed {{
    background: {p.surface};
}}
QPushButton:focus {{
    border-color: {p.focus};
}}
QPushButton:checked:focus {{
    border: 1px solid {p.text};
}}
QPushButton:disabled {{
    color: {p.muted};
    border-color: {p.border};
    background: {p.surface};
}}
QPushButton:checked {{
    border-color: {p.accent};
    color: {p.accent};
    background: {p.surface_alt};
}}
QPushButton[class="primary"] {{
    background: {p.accent};
    border-color: {p.accent};
    color: {p.bg};
    font-weight: 600;
}}
QPushButton[class="primary"]:hover {{
    border-color: {p.text};
    color: {p.bg};
}}
QPushButton[class="primary"]:focus {{
    border: 2px solid {p.text};
}}
QPushButton[class="primary"]:pressed {{
    background: {p.accent_alt};
    border-color: {p.accent_alt};
}}
QPushButton[class="primary"]:disabled {{
    background: {p.border};
    border-color: {p.border};
    color: {p.muted};
}}
QPushButton[class="ghost"] {{
    background: transparent;
    border-color: transparent;
    color: {p.muted};
}}
QPushButton[class="ghost"]:hover {{
    background: {p.surface_alt};
    border-color: {p.border};
    color: {p.text};
}}
QPushButton[class="ghost"]:checked {{
    background: {p.surface_alt};
    border-color: {p.accent};
    color: {p.accent};
    font-weight: 600;
}}
QPushButton[class="ghost"]:checked:focus {{
    border-color: {p.text};
}}
QPushButton[class="danger"] {{
    color: {p.danger};
}}
QPushButton[class="danger"]:hover {{
    background: {p.danger};
    border-color: {p.danger};
    color: {p.bg};
}}

{toolbar_rules(p, m)}
QMenuBar {{
    background: {p.bg};
    color: {p.text};
    border-bottom: 1px solid {p.border};
}}
QMenuBar::item {{
    padding: {m.space_xs}px {m.space_sm}px;
    background: transparent;
    border-radius: {m.radius}px;
}}
QMenuBar::item:selected {{
    background: {p.surface_alt};
    color: {p.text};
}}

QMenu {{
    background: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: {m.radius}px;
    padding: {m.space_xs}px;
}}
QMenu::item {{
    padding: {m.pad_menu};
    border-radius: {m.radius_sm}px;
}}
QMenu::item:selected {{
    background: {p.selection_tint};
    color: {p.text};
}}
QMenu::separator {{
    height: 1px;
    background: {p.border};
    margin: {m.space_xs}px {m.space_sm}px;
}}

QListWidget {{
    background: {p.surface};
    border: 1px solid transparent;
    border-radius: {m.radius}px;
    outline: none;
    padding: {m.space_xs}px;
}}
/* always 2px so focus/selection never shift the thumbnail */
QFrame[class="variant-tile"] {{
    border: 2px solid {p.border};
}}
QFrame[class="variant-tile"][selected="true"] {{
    border: 2px solid {p.accent};
}}
QFrame[class="variant-tile"]:focus {{
    border: 2px dashed {p.text};
}}
QFrame[class="variant-tile"][selected="true"]:focus {{
    border: 2px solid {p.text};
}}
QListWidget::item {{
    padding: {m.pad_item};
    border-radius: {m.radius_sm}px;
    margin: 1px 0;
}}
QListWidget::item:hover {{
    background: {p.surface_alt};
}}
/* list focus: a ring on the current row only, never a frame around the list */
QListWidget::item:focus {{
    border: 1px solid {p.focus};
}}
QListWidget::item:selected {{
    background: {p.selection_tint};
    color: {p.text};
}}
/* History: the selection is the document's state, the keyboard only moves this focus ring */
QListWidget#historyList::item:focus:!selected {{
    border: 1px dashed {p.muted};
}}

QSlider::groove:horizontal {{
    height: 4px;
    background: {p.border};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {p.accent};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::handle:horizontal:disabled {{
    background: {p.border};
}}
#zoomBar QLabel:disabled {{
    color: {p.muted};
}}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit:!read-only, QTextEdit:!read-only {{
    background: {p.bg};
    border: 1px solid {p.border_strong};
    border-radius: {m.radius}px;
    padding: {m.pad_field};
    min-height: {m.control_h - 2 - 2 * m.space_xs}px;
    color: {p.text};
    selection-background-color: {p.accent};
    selection-color: {p.bg};
}}
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QLineEdit:disabled,
QPlainTextEdit:!read-only:disabled, QTextEdit:!read-only:disabled {{
    color: {p.muted};
    background: {p.bg};
    border-color: {p.border};
}}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus,
QPlainTextEdit:!read-only:focus, QTextEdit:!read-only:focus {{
    border-color: {p.focus};
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
QComboBox QAbstractItemView {{
    background: {p.surface};
    border: 1px solid {p.border};
    selection-background-color: {p.selection_tint};
    selection-color: {p.text};
}}
QLineEdit:read-only {{
    color: {p.muted};
}}

QCheckBox::indicator, QListView::indicator, QListWidget::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid {p.border_strong};
    border-radius: {m.radius_sm}px;
    background: {p.bg};
}}
QCheckBox::indicator:checked, QListView::indicator:checked, QListWidget::indicator:checked {{
    background: {p.accent};
    border-color: {p.accent};
}}
QCheckBox::indicator:focus {{
    border: 2px solid {p.focus};
}}
QCheckBox:disabled, QLabel:disabled, QGroupBox:disabled {{
    color: {p.muted};
}}
QCheckBox::indicator:disabled {{
    background: {p.bg};
    border-color: {p.border};
}}
QCheckBox::indicator:checked:disabled {{
    background: {p.border};
}}
QListWidget:disabled {{
    color: {p.muted};
}}
QTabBar::tab:disabled {{
    color: {p.muted};
}}

QStatusBar {{
    background: {p.bg};
    border: none;
    color: {p.muted};
}}
QStatusBar QLabel {{
    color: {p.muted};
}}

QScrollBar:vertical, QScrollBar:horizontal {{
    background: transparent;
    border: none;
    margin: 2px;
}}
QScrollBar:vertical {{ width: 10px; }}
QScrollBar:horizontal {{ height: 10px; }}
QScrollBar::handle {{
    background: {p.border};
    border-radius: {m.radius_sm}px;
    min-height: 20px;
    min-width: 20px;
}}
QScrollBar::handle:hover {{
    background: {p.muted};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    height: 0;
    width: 0;
}}

QProgressBar, QProgressDialog {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: {m.radius}px;
    color: {p.text};
    text-align: center;
}}
QProgressBar::chunk {{
    background: {p.accent};
    border-radius: {m.radius}px;
}}

QSplitter::handle {{
    background: {p.border};
}}

QGroupBox {{
    border: 1px solid {p.border};
    border-radius: {m.radius}px;
    margin-top: 10px;
    padding-top: 14px;
    color: {p.text};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: {p.muted};
}}

#sectionCard {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: {m.radius}px;
}}
#sectionHeader {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {p.border};
    border-radius: {m.radius}px;
    font-weight: 600;
    font-size: {m.font_base}px;
    padding: {m.pad_header};
    text-align: left;
    color: {p.text};
}}
#sectionHeader:hover {{
    background: {p.surface_alt};
}}

#previewCanvas {{
    border: none;
}}
#zoomBar {{
    background: transparent;
}}
#zoomBar QPushButton {{
    padding: 0 {m.space_sm}px;
    min-height: {m.control_h - 2}px;
}}

QPushButton[class="icon"] {{
    padding: 0;
    min-height: {m.control_h - 2}px;
}}
QLabel[class="welcome-title"] {{
    font-size: {m.font_title}px;
    font-weight: 600;
}}
QPushButton[class="recent"] {{
    background: transparent;
    border: none;
    color: {p.text};
    text-align: left;
    padding: {m.pad_item};
}}
QPushButton[class="recent"]:hover {{
    background: {p.surface_alt};
}}
QPushButton[class="link"], QPushButton[class="link-sm"] {{
    background: transparent;
    border: none;
    color: {p.text};
    text-align: left;
    padding: {m.pad_tight};
}}
QPushButton[class="link-sm"] {{
    color: {p.muted};
    font-size: {m.font_sm}px;
}}
QPushButton[class="link"]:hover, QPushButton[class="link-sm"]:hover {{
    color: {p.accent};
}}
QPushButton[class="link"]:disabled, QPushButton[class="link-sm"]:disabled {{
    background: transparent;
    border: none;
    color: {p.muted};
}}
QPushButton[class="state-note"] {{
    background: transparent;
    border: none;
    color: {p.muted};
    font-size: {m.font_sm}px;
    text-align: left;
    padding: {m.pad_note};
}}
QPushButton[class="state-link"] {{
    background: transparent;
    border: none;
    color: {p.accent};
    font-size: {m.font_sm}px;
    text-align: left;
    text-decoration: underline;
    padding: {m.pad_note};
}}
QPushButton[class="state-link"]:hover {{
    color: {p.accent_alt};
}}
/* text-like buttons size to their text: the 32px push-button height is for real buttons */
QPushButton[class="link"], QPushButton[class="link-sm"], QPushButton[class="state-note"],
QPushButton[class="state-link"], QPushButton[class="recent"] {{
    min-height: 0;
}}
QPushButton[class="state-note"]:disabled {{
    background: transparent;
    border: none;
    color: {p.muted};
}}

/* a gap of window background between the panels: they read as separate cards */
QMainWindow::separator {{
    background: {p.bg};
    width: {m.space_xs}px;
    height: {m.space_xs}px;
}}
QMainWindow::separator:hover {{
    background: {p.accent};
}}
QDockWidget {{
    color: {p.muted};
    font-size: {m.font_sm}px;
    font-weight: 600;
}}
QDockWidget::title {{
    background: {p.surface};
    border: none;
    padding: {m.space_sm}px {m.space_md}px;
    text-align: left;
}}
/* the custom title bar (ui/dock_title_bar.py): a drag handle, the name, float/dock + close */
QWidget[class="dock-title"] {{
    background: {p.surface};
    border: none;
}}
QLabel[class="dock-title-text"] {{
    color: {p.muted};
    font-size: {m.font_sm}px;
    font-weight: 600;
}}
QDockWidget[floating="true"] QWidget[class="dock-title"] {{
    background: {p.surface_alt};
}}
QPushButton[class="title-button"] {{
    padding: 0;
    min-height: {m.hit_min - 2}px;
    border: 1px solid transparent;
    background: transparent;
}}
QPushButton[class="title-button"]:hover {{
    background: {p.surface_alt};
}}
QPushButton[class="title-button"]:pressed {{
    background: {p.border};
}}
QPushButton[class="title-button"]:focus {{
    border: 1px solid {p.focus};
}}
QPushButton[class="title-button-text"] {{
    padding: 0 {m.space_sm}px;
    min-height: {m.hit_min - 2}px;
    max-height: {m.hit_min}px;
    font-size: {m.font_sm}px;
}}
QDockWidget > QWidget {{
    background: {p.surface};
}}
QDockWidget QScrollArea, QDockWidget QScrollArea > QWidget > QWidget {{
    background: {p.surface};
}}

QTabBar {{
    background: {p.bg};
    font-size: {m.font_base}px;
}}
QTabBar::tab {{
    background: {p.bg};
    color: {p.muted};
    border: none;
    border-bottom: 2px solid transparent;
    border-top-left-radius: {m.radius}px;
    border-top-right-radius: {m.radius}px;
    padding: {m.pad_tab};
    min-height: {m.control_h - 2}px;
}}
QTabBar::tab:selected {{
    background: {p.surface};
    color: {p.text};
    font-weight: 600;
    border-bottom: 2px solid {p.accent};
}}
QTabBar::tab:hover:!selected {{
    color: {p.text};
}}
QTabBar::tab:focus {{
    border: 1px solid {p.focus};
    border-bottom: 2px solid {p.accent};
}}
"""


class ThemeManager(QObject):
    """Owns the current palette and re-applies the stylesheet on toggle.

    Widgets that bake a color into a pixmap or a per-widget QBrush (icons,
    the preview canvas) can't rely on the QSS reapply alone — they should
    connect to :attr:`changed` and re-render themselves.
    """

    changed = Signal()

    def __init__(self, app: QApplication) -> None:
        super().__init__()
        self._app = app
        self._manual = settings.get(SETTINGS_KEY_DARK)  # the user's own choice, never overwritten by the OS
        self._dark = self._effective()
        self._apply_stylesheet()
        app.styleHints().colorSchemeChanged.connect(self._on_system_scheme)
        settings.manager().changed.connect(self._on_setting)

    @staticmethod
    def _system_dark() -> bool | None:
        """The OS color scheme, or None when the platform doesn't report one."""
        scheme = QApplication.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Unknown:
            return None
        return scheme == Qt.ColorScheme.Dark

    def _effective(self) -> bool:
        """The OS scheme while following it (and it is known), else the manual choice."""
        system = self._system_dark() if settings.get(SETTINGS_KEY_FOLLOW) else None
        return self._manual if system is None else system

    def _refresh(self) -> None:
        dark = self._effective()
        if dark != self._dark:
            self._dark = dark
            self._apply_stylesheet()
            self.changed.emit()

    def _on_system_scheme(self, _scheme=None) -> None:
        self._refresh()

    def _on_setting(self, key: str) -> None:
        if key == SETTINGS_KEY_FOLLOW:
            self._refresh()

    @property
    def palette(self) -> Palette:
        return DARK if self._dark else LIGHT

    @property
    def is_dark(self) -> bool:
        return self._dark

    def set_dark(self, dark: bool) -> None:
        """An explicit choice by the user: stored as the manual theme. Picking a theme that
        differs from the one the OS dictates ends "follow system"."""
        self._manual = dark
        settings.manager().set(SETTINGS_KEY_DARK, dark)
        if dark != self._dark and settings.get(SETTINGS_KEY_FOLLOW):
            settings.manager().set(SETTINGS_KEY_FOLLOW, False)
        self._refresh()

    def set_manual(self, dark: bool) -> None:
        """Store the manual preference without touching "follow system" (used when the setting changes)."""
        self._manual = dark
        self._refresh()

    def toggle(self) -> None:
        self.set_dark(not self._dark)

    def _apply_stylesheet(self) -> None:
        self._app.setStyleSheet(build_stylesheet(self.palette))


_manager: ThemeManager | None = None


# The platform's own UI face, so the app reads like a native one (Fusion alone falls back to
# whatever face Qt finds first, which off-screen on Windows is a condensed display font).
UI_FONT_FAMILIES = ("Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Helvetica Neue", "Inter", "Noto Sans")


def _apply_ui_font(app: QApplication) -> None:
    available = set(QFontDatabase.families())
    for family in UI_FONT_FAMILIES:
        if family in available:
            font = QFont(app.font())
            font.setFamily(family)
            app.setFont(font)
            return


def apply_theme(app: QApplication) -> ThemeManager:
    app.setStyle("Fusion")
    _apply_ui_font(app)
    global _manager
    _manager = ThemeManager(app)
    return _manager


def get_theme_manager() -> ThemeManager:
    """Return the app-wide :class:`ThemeManager`, creating one lazily.

    The lazy path exists for throwaway verification scripts that build a
    ``MainWindow()`` directly without going through :func:`apply_theme`
    first (see CLAUDE.md, vincolo 4).
    """
    global _manager
    if _manager is None:
        app = QApplication.instance()
        if app is None:
            raise RuntimeError("a QApplication must exist before requesting the theme manager")
        _manager = ThemeManager(app)
    return _manager
