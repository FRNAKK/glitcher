"""Accessibility (E2): every control a screen reader meets has a name. The audit walks the window and
the main dialogs; a negative control proves it can fail (constraint 16). Also: Tab order in the text
dialog, the variant tiles by keyboard, and "Dark theme" showing the palette on screen while following
the system."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QDockWidget, QLineEdit, QListWidget, QPushButton, QToolBar, QWidget,
)

from PySide6.QtGui import QColor

from ui import settings
from ui.export_options_dialog import ExportOptionsDialog
from ui.settings_dialog import SettingsDialog
from ui.text_layer_dialog import TextLayerDialog
from ui.theme import get_theme_manager
from ui.value_slider import ValueSlider
from ui.variants_dialog import VariantsDialog


def _is_internal(widget: QWidget) -> bool:
    """Qt's own children (a combo's line edit, a scroll area's viewport/bars, a ValueSlider's editor)."""
    parent = widget.parentWidget()
    return isinstance(parent, (QComboBox, ValueSlider)) or widget.objectName().startswith("qt_")


def unnamed(root: QWidget) -> list[str]:
    """Visible controls without a name a screen reader could say."""
    bad = []
    for widget in root.findChildren(QWidget):
        if not widget.isVisibleTo(root) or _is_internal(widget):
            continue
        name = widget.accessibleName().strip()
        if isinstance(widget, QAbstractButton):
            named = bool(name or widget.text().strip().replace("&", ""))
        elif isinstance(widget, (ValueSlider, QListWidget, QComboBox, QDockWidget, QToolBar)):
            named = bool(name or (widget.windowTitle().strip() if isinstance(widget, (QDockWidget, QToolBar)) else ""))
        elif isinstance(widget, QLineEdit):
            named = bool(name or widget.placeholderText())
        else:
            continue
        if not named:
            where = type(widget.parentWidget()).__name__
            bad.append(f"{type(widget).__name__}#{widget.objectName() or '?'}<{where}>{widget.toolTip()[:24]}")
    return bad


def _tab_chain(first: QWidget, limit: int = 40) -> list[QWidget]:
    chain, widget = [first], first.nextInFocusChain()
    while widget is not first and len(chain) < limit:
        if widget.isVisibleTo(first.window()) and widget.focusPolicy() & Qt.TabFocus:
            chain.append(widget)
        widget = widget.nextInFocusChain()
    return chain


def run(h):
    w, check = h.w, h.check
    h.load("people.png")
    h.add_steps()
    w._import_layer(h.image("luna.png"))
    h.pump(1.5)

    # negative controls: an unnamed icon-only button and an unnamed ValueSlider MUST be reported
    base = len(unnamed(w))
    probe = QPushButton(w)
    probe.setIcon(QIcon(QPixmap(8, 8)))
    probe.show()
    slider = ValueSlider(0, 10, 3, integer=True, parent=w)
    slider.show()
    check("audit catches an unnamed icon-only button and an unnamed ValueSlider", len(unnamed(w)) == base + 2)
    probe.setAccessibleName("probe")
    slider.setAccessibleName("probe")
    check("audit accepts them once named", len(unnamed(w)) == base)
    probe.hide(); probe.deleteLater(); slider.hide(); slider.deleteLater()
    h.pump(0.2)

    bad = unnamed(w)
    check(f"main window: every control is named {bad}", not bad)
    named_sliders = [s for s in w.findChildren(ValueSlider) if s.isVisible()]
    check("main window shows named ValueSliders", len(named_sliders) >= 2
          and all(s.accessibleName() for s in named_sliders))
    s = named_sliders[0]
    old = s.accessibleDescription()
    s.setValue(s._min if s.value() == s._max else s._max)  # the first one may already sit at its max
    check("ValueSlider description follows the value", s.accessibleDescription() != old and s.text() in s.accessibleDescription())

    # dialogs
    for title, make in (
        ("text layer", lambda: TextLayerDialog(parent=w)),
        ("export options", lambda: ExportOptionsDialog(extension=".jpg", parent=w)),
        ("settings", lambda: SettingsDialog(parent=w)),
    ):
        dialog = make()
        dialog.show(); h.pump(0.4)
        bad = unnamed(dialog)
        check(f"{title} dialog: every control is named {bad}", not bad)
        h.shot(f"dialog_{title.replace(' ', '_')}", dialog)
        dialog.close(); dialog.deleteLater()

    # text layer: no QSpinBox, Tab leaves the text box and reaches the size slider
    text = TextLayerDialog(parent=w); text.show(); h.pump(0.3)
    check("text dialog size is a ValueSlider", isinstance(text._size_spin, ValueSlider))
    text._text_edit.setFocus(); h.pump(0.1)
    chain = _tab_chain(text._text_edit)
    check("Tab order: text, font, size, alignment, color",
          [c for c in chain if c in (text._text_edit, text._size_spin, text._align_combo, text._color_button)]
          == [text._text_edit, text._size_spin, text._align_combo, text._color_button])
    check("Tab in the text box moves focus (tabChangesFocus)", text._text_edit.tabChangesFocus())
    # QA M3: the color button's label contrasts with the color it shows (white on white in dark)
    from ui.text_layer_dialog import _relative_luminance as lum
    for rgb in ("#ffffff", "#000000", "#ff2200", "#ffff00", "#00ffff", "#00ff00", "#808080"):
        text._color = QColor(rgb); text._update_color_button(); h.pump(0.1)
        img = text._color_button.grab().toImage()
        dpr = img.devicePixelRatio()
        bg = lum(QColor(img.pixel(int(6 * dpr), img.height() // 2)))
        ink = [lum(QColor(img.pixel(x, y))) for x in range(img.width() // 4, img.width() * 3 // 4)
               for y in range(img.height() // 4, img.height() * 3 // 4)]
        far = max(ink, key=lambda v: abs(v - bg))  # the glyph pixels: the ones farthest from the fill
        ratio = (max(far, bg) + 0.05) / (min(far, bg) + 0.05)
        check(f"color button {rgb}: label contrast {ratio:.1f}:1 >= 4.5 (measured on pixels)", ratio >= 4.5)
    text.close()

    # variants dialog: tiles are focusable, named, selectable by keyboard, QSS-driven look
    pix = []
    for i in range(3):
        p = QPixmap(90, 60); p.fill(Qt.GlobalColor.red if i == 0 else Qt.GlobalColor.blue); pix.append((i, p))
    dialog = VariantsDialog(pix, parent=w); dialog.show(); h.pump(0.3)
    tile = dialog._tiles[1]
    tile.setFocus(Qt.TabFocusReason); h.pump(0.1)
    h.key(tile, Qt.Key_Space)
    check("Space on a focused tile selects it", dialog.selected_payload() == 1 and dialog._use_button.isEnabled())
    check("a selected tile is flagged for screen readers", tile.accessibleDescription() == "selected")
    check("selecting changes the tile look (QSS property, not inline color)",
          tile.styleSheet() == "" and tile.property("selected") is True)
    dialog._tiles[0].setFocus(Qt.TabFocusReason); h.pump(0.1)
    h.shot("variants_selected", dialog)
    dialog.close()

    # Settings: "Dark theme" shows the effective palette while following the system
    tm = get_theme_manager()
    hints = QGuiApplication.styleHints()
    tm._system_dark = lambda: True
    tm.set_dark(False)
    settings.manager().set("ui/follow_system_theme", True)
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark); h.pump(0.3)
    check("precondition: following, manual=light, effective=dark", tm.is_dark and settings.get("ui/dark_theme") is False)
    dlg = SettingsDialog(parent=w); dlg.show(); h.pump(0.3)
    dlg._list.setCurrentRow(dlg._sections.index(settings.BY_KEY["ui/dark_theme"].section)); h.pump(0.2)
    box = dlg._fields["ui/dark_theme"].widget
    check("Dark theme checkbox shows the effective (dark) palette", box.isChecked())
    h.shot("settings_follow_dark", dlg)

    def apply(dark=None, follow=None):
        d = SettingsDialog(parent=w); d.show(); h.pump(0.2)
        if dark is not None:
            d._fields["ui/dark_theme"].write(dark)
        if follow is not None:
            d._fields["ui/follow_system_theme"].write(follow)
        d._apply(); d.close(); h.pump(0.2)

    def state():
        return settings.get("ui/dark_theme"), settings.get("ui/follow_system_theme"), tm.is_dark

    def os_switch(dark):
        tm._system_dark = lambda: dark
        hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light); h.pump(0.3)

    dlg.close()
    apply()
    check("Apply without touching anything keeps preference (light) and follow", state() == (False, True, True))
    # case A: only Follow is unticked; the box showed Dark, so the theme stays dark and becomes the preference
    apply(follow=False)
    check("unticking only Follow keeps what the Dark box showed (dark preference, dark theme)", state() == (True, False, True))
    # Dark changed while Follow stays on: sets the preference, follow survives, the OS still decides
    settings.manager().set("ui/follow_system_theme", True); os_switch(False)
    apply(dark=True)
    check("Dark changed with Follow on: preference set, Follow kept, OS decides (light)", state() == (True, True, False))
    # case B: Follow switched on and Dark changed in the same Apply: Follow wins, Dark is the preference
    settings.manager().set("ui/follow_system_theme", False); settings.manager().set("ui/dark_theme", False)
    tm.set_dark(False); os_switch(True)
    apply(dark=False, follow=True)  # dialog opens light/not following; user ticks Follow only
    check("Follow ticked alone: follows the OS (dark)", state() == (False, True, True))
    settings.manager().set("ui/follow_system_theme", False); tm.set_dark(False)
    apply(dark=True, follow=True)
    check("Follow + Dark ticked together: Follow stays on, Dark is the preference", state() == (True, True, True))

    del tm._system_dark
    tm.set_dark(h.theme == "dark")
    h.pump(0.3)

    # every other dialog opened from a menu
    from glitcher import all_effects
    from ui.animate_dialog import AnimateDialog
    from ui.command_palette import CommandPalette
    from ui.custom_effect_editor import CustomEffectEditorDialog
    from ui.explorer.detail import CreditsDialog
    from ui.mood_editor import MoodEditorDialog

    if not w._pipeline.steps:
        h.add_steps(("rgb_shift", "scanlines"))
    animate = AnimateDialog(w._pipeline, w._selected_layer_id, has_seeds=True, parent=w)
    animate._add_track()  # the From/To sliders only exist while a parameter is picked
    others = (
        ("animate", animate),
        ("command palette", CommandPalette(all_effects(), w)),
        ("mood editor", MoodEditorDialog(parent=w)),
        ("custom effect editor", CustomEffectEditorDialog(None, w)),
        ("credits", CreditsDialog(["luna\nsomeone, CC0"], w)),
    )
    animate_seen = 0
    for title, dialog in others:
        dialog.show(); h.pump(0.4)
        if title == "animate":
            animate_seen = len([x for x in dialog.findChildren(ValueSlider) if x.isVisibleTo(dialog)])
        bad = unnamed(dialog)
        check(f"{title} dialog: every control is named {bad}", not bad)
        if title == "custom effect editor":  # QA m10: one "+ Add effect", not two
            adds = [b for b in dialog.findChildren(QPushButton) if b.isVisibleTo(dialog) and b.text() == "+ Add effect"]
            check(f"custom effect editor has a single '+ Add effect' ({len(adds)})", len(adds) == 1)
        h.shot(f"dialog_{title.replace(' ', '_')}", dialog)
        dialog.close(); dialog.deleteLater()
    check("animate dialog audited with From/To sliders present (the audit saw them)", animate_seen >= 5)

    # a checked "ghost" button shows a ring when it has the keyboard focus
    ghost = QPushButton("Ghost on", w)
    ghost.setProperty("class", "ghost"); ghost.setCheckable(True); ghost.setChecked(True)
    other = QPushButton("other", w)
    ghost.move(10, 60); other.move(120, 60); ghost.show(); other.show()
    w.activateWindow(); h.pump(0.3)
    other.setFocus(Qt.TabFocusReason); h.pump(0.2)
    plain = ghost.grab().toImage()
    ghost.setFocus(Qt.TabFocusReason); h.pump(0.2)
    check("checked ghost button looks different with focus", ghost.grab().toImage() != plain)
    h.shot("ghost_focus", ghost)
    ghost.hide(); other.hide(); ghost.deleteLater(); other.deleteLater()
