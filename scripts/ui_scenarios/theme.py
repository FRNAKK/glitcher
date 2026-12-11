"""Theme tokens in the real UI (A1): list check indicators, the keyboard focus ring on
toolbar / list / tab / ValueSlider / checkbox, the `toggle` vs tool `:checked` look, and
"Follow system theme" realigning the palette live (schema simulated through Qt's styleHints)."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QLineEdit, QListWidget, QListWidgetItem, QTabBar, QToolButton, QVBoxLayout, QWidget,
)

from ui import settings
from ui.theme import get_theme_manager
from ui.value_slider import ValueSlider


def _showcase(h):
    box = QWidget()
    box.setWindowTitle("theme showcase")
    lay = QVBoxLayout(box)
    tool = QToolButton(); tool.setText("Tool"); tool.setCheckable(True); tool.setChecked(True)
    toggle = QToolButton(); toggle.setText("Toggle"); toggle.setCheckable(True); toggle.setChecked(True)
    toggle.setProperty("class", "toggle")
    plain = QToolButton(); plain.setText("Plain")
    check = QCheckBox("Checkbox"); check.setChecked(True)
    tabs = QTabBar(); tabs.addTab("One"); tabs.addTab("Two")
    lst = QListWidget()
    for i, state in enumerate((Qt.Checked, Qt.Unchecked, Qt.Checked)):
        item = QListWidgetItem(f"Row {i}")
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(state)
        lst.addItem(item)
    slider = ValueSlider(0, 100, 40, integer=True)
    field = QLineEdit("field")
    for wdg in (tool, toggle, plain, check, tabs, lst, slider, field):
        lay.addWidget(wdg)
    box.resize(320, 420)
    box.show()
    box.activateWindow()
    h.pump(0.5)
    return box, {"tool": tool, "toggle": toggle, "plain": plain, "check": check, "tabs": tabs,
                 "list": lst, "slider": slider, "field": field}


def run(h):
    w = h.w
    h.load("people.png")
    box, ws = _showcase(h)
    h.shot("showcase", box)
    for name in ("plain", "check", "tabs", "list", "slider", "field"):
        ws[name].setFocus(Qt.TabFocusReason)
        h.pump(0.2)
        h.check(f"{name} takes keyboard focus", ws[name].hasFocus())
        h.shot(f"focus_{name}", box)
    ws["plain"].setFocus(Qt.TabFocusReason)
    box.close()

    # the real toolbars: Tab must reach every button (QToolBar gave them NoFocus, Fatti #52)
    buttons = [b for b in w.findChildren(QToolButton) if b.isVisible() and b.isEnabled()
               and (w._toolbar.isAncestorOf(b) or w._tools_toolbar.isAncestorOf(b))]
    h.check("every toolbar button accepts Tab focus",
            all(b.focusPolicy() & Qt.TabFocus for b in buttons) and len(buttons) > 20)
    w.activateWindow()
    reached = set()
    w.setFocus()
    for _ in range(300):
        w.focusNextPrevChild(True)
        fw = w.focusWidget()
        if fw in buttons:
            reached.add(fw)
    h.check(f"a real Tab walk reaches every toolbar button ({len(reached)}/{len(buttons)})",
            len(reached) == len(buttons))
    selected = next(b for b in w._tools_toolbar.findChildren(QToolButton) if b.isChecked())
    plain = w._tools_toolbar.widgetForAction(w.brush_tool_action)
    guides = w._toolbar.widgetForAction(w.show_guides_action)
    for name, button in (("tool_selected", selected), ("tool_plain", plain), ("toggle", guides)):
        button.setFocus(Qt.TabFocusReason)
        h.pump(0.2)
        h.check(f"{name}: focus ring on the real toolbar", button.hasFocus())
        h.shot(f"focus_toolbar_{name}")
        h.shot(f"focus_toolbar_{name}_zoom", button.parentWidget())
    w.setFocus()

    # the same distinction in the showcase, pixel-checked: the focused+selected tool differs
    # both from the selected one and from the focused plain one
    ws2 = _showcase(h)
    box2, w2 = ws2
    tool, plain = w2["tool"], w2["plain"]
    shot = {}
    for name, widget, focused in (("sel", tool, False), ("sel_focus", tool, True), ("plain_focus", plain, True)):
        (widget if focused else w2["field"]).setFocus(Qt.TabFocusReason)
        h.pump(0.2)
        shot[name] = widget.grab().toImage()
    h.check("selected+focus differs from selected", shot["sel"] != shot["sel_focus"])
    h.check("plain+focus differs from selected+focus", shot["plain_focus"] != shot["sel_focus"])
    box2.close()

    # follow-system: the offscreen platform reports no scheme, so the OS is simulated by
    # answering ThemeManager._system_dark and emitting Qt's own colorSchemeChanged signal.
    hints = QGuiApplication.styleHints()
    tm = get_theme_manager()
    os_dark = {"value": True}
    tm._system_dark = lambda: os_dark["value"]

    def os_switch(dark):
        os_dark["value"] = dark
        hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
        h.pump(0.3)

    tm.set_dark(False)  # the manual choice: light
    settings.manager().set("ui/follow_system_theme", True)
    h.pump(0.3)
    h.check("turning the setting on aligns with the OS (dark)", tm.is_dark is True)
    os_switch(False)
    h.check("OS goes light while following -> light", tm.is_dark is False)
    h.shot("follow_light")
    os_switch(True)
    h.check("OS goes dark while following -> dark", tm.is_dark is True)
    h.check("the manual preference was not rewritten by the OS", settings.get("ui/dark_theme") is False)
    h.shot("follow_dark")
    settings.manager().set("ui/follow_system_theme", False)
    h.check("unfollowing returns to the saved manual theme (light)", tm.is_dark is False)
    os_switch(True)
    h.check("not following: an OS change leaves the theme alone", tm.is_dark is False)
    del tm._system_dark
    tm.set_dark(h.theme == "dark")
