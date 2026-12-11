"""Dock title bar: float and close are the same size and centred on the name; a floating panel
docks back by its "Dock back" button, by a double click on the title and from View > Panels,
into the area it came from; the icons follow the theme."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from ui.dock_title_bar import DockTitleBar
from ui.theme import get_theme_manager
from ui.theme_tokens import HIT_MIN, ICON_SM


def _bar(dock):
    bar = dock.titleBarWidget()
    assert isinstance(bar, DockTitleBar), "no DockTitleBar"
    return bar


def _pixels(widget):
    return widget.grab().toImage().convertToFormat(QImage.Format_RGBA8888).constBits().tobytes()


def run(h):
    w = h.w
    dock = w._steps_dock  # alone in the left column: it has its title bar
    h.pump(0.5)
    bar = _bar(dock)
    fb, cb, label = bar._float_button, bar._close_button, bar._title
    h.shot("docked_bar", bar)
    from PySide6.QtWidgets import QLineEdit, QPushButton
    from ui.theme_tokens import CONTROL_H, CONTROL_H_LG
    push, field = QPushButton("Text"), QLineEdit("x")
    for probe in (push, field):
        probe.setParent(w)
        probe.ensurePolished()
    h.check(f"a text push button is {CONTROL_H_LG}px high ({push.sizeHint().height()})", push.sizeHint().height() == CONTROL_H_LG)
    h.check(f"a line edit is {CONTROL_H}px high ({field.sizeHint().height()})", field.sizeHint().height() == CONTROL_H)
    push.deleteLater()
    field.deleteLater()

    h.check(f"float and close are the same size ({fb.size().width()}x{fb.size().height()} vs "
            f"{cb.size().width()}x{cb.size().height()})", fb.size() == cb.size())
    h.check(f"hit target is {HIT_MIN}px and the icon {ICON_SM}px ({fb.size()}, {fb.iconSize()})",
            fb.width() == HIT_MIN and fb.height() == HIT_MIN and fb.iconSize().width() == ICON_SM)
    centre = lambda widget: widget.mapTo(bar, widget.rect().center()).y()  # noqa: E731
    h.check(f"buttons and name share the bar's vertical centre ({centre(fb)}, {centre(cb)}, {centre(label)}, "
            f"bar {bar.height() // 2})",
            all(abs(centre(x) - bar.height() // 2) <= 1 for x in (fb, cb, label)))
    h.check("the buttons are not taller than the bar", fb.height() < bar.height())
    h.check("tooltips say what they do", "Float" in fb.toolTip() and "Close" in cb.toolTip())
    h.check("a dock-back button is not shown while docked", not bar._dock_button.isVisible())
    area = w.dockWidgetArea(dock)

    # float by the button, dock back by the explicit button, into the same area
    fb.click()
    h.pump(0.5)
    h.check("float button floats the panel", dock.isFloating())
    bar = _bar(dock)
    h.check("floating: 'Dock back' is visible, float is not", bar._dock_button.isVisible() and not bar._float_button.isVisible())
    h.check(f"Dock back is as tall as close ({bar._dock_button.height()} vs {bar._close_button.height()})",
            bar._dock_button.height() == bar._close_button.height() == HIT_MIN)
    h.shot("floating_bar", dock)
    bar._dock_button.click()
    h.pump(0.5)
    h.check("Dock back returns it to the area it came from", not dock.isFloating() and w.dockWidgetArea(dock) == area)

    # double click on the title
    dock.setFloating(True)
    h.pump(0.5)
    bar = _bar(dock)
    QTest.mouseDClick(bar, Qt.LeftButton, Qt.NoModifier, QPoint(bar.width() // 3, bar.height() // 2))
    h.pump(0.5)
    h.check("double click on the title docks it back", not dock.isFloating() and w.dockWidgetArea(dock) == area)
    QTest.mouseDClick(_bar(dock), Qt.LeftButton, Qt.NoModifier, QPoint(10, _bar(dock).height() // 2))
    h.pump(0.5)
    h.check("double click on a docked title floats it", dock.isFloating())

    # View > Panels
    w._refresh_panels_menu()
    action = next((a for a in w.panels_menu.actions() if a.text().startswith("Dock back")), None)
    h.check("View > Panels lists 'Dock back floating panels', enabled", action is not None and action.isEnabled())
    action.trigger()
    h.pump(0.5)
    h.check("the menu entry docks it back", not dock.isFloating() and w.dockWidgetArea(dock) == area)
    w._refresh_panels_menu()
    action = next(a for a in w.panels_menu.actions() if a.text().startswith("Dock back"))
    h.check("...and is disabled when nothing floats", not action.isEnabled())

    # Reset Layout brings a floated, tabbed panel back to the default arrangement
    w._layers_dock.setFloating(True)
    h.pump(0.4)
    w._on_reset_layout()
    h.pump(0.8)
    h.check("Reset Layout docks every floating panel", not any(d.isFloating() for d in w._docks))

    # the icons follow the theme: compare the icon pixmaps themselves (not the button background)
    bar = _bar(dock)
    icon = lambda b: b.icon().pixmap(ICON_SM, ICON_SM).toImage()  # noqa: E731  (QImage: compared by pixels)
    buttons = {"close": bar._close_button, "float": bar._float_button, "dock back": bar._dock_button}
    before = {k: icon(b) for k, b in buttons.items()}
    get_theme_manager().toggle()
    h.pump(0.6)
    after = {k: icon(b) for k, b in buttons.items()}
    for name in buttons:
        h.check(f"{name} icon is repainted by a theme switch", not before[name].isNull() and before[name] != after[name])
    h.shot("docked_bar_toggled", bar)
    get_theme_manager().toggle()
    h.pump(0.6)
    h.check("...and switching back restores the close icon", icon(bar._close_button) == before["close"])

    # dragging by the title bar (review: setProperty("floating") made this segfault)
    h.check("the QDockWidget 'floating' property is Qt's own (nobody shadows it)", dock.property("floating") is False)
    h.pump(0.3)
    bar = _bar(dock)
    start = QPoint(bar.width() // 3, bar.height() // 2)
    QTest.mousePress(bar, Qt.LeftButton, Qt.NoModifier, start)
    h.pump(0.1)
    for k in range(1, 12):
        QTest.mouseMove(bar, start + QPoint(k * 15, k * 10))
        h.pump(0.05)
    QTest.mouseRelease(bar, Qt.LeftButton, Qt.NoModifier, start + QPoint(165, 110))
    h.pump(0.6)
    h.check("dragging a docked panel by its title bar survives and floats it", dock.isFloating())
    h.check("...and the floating bar is a DockTitleBar with 'Dock back'", _bar(dock)._dock_button.isVisible())
    # drag a floating panel's bar back onto the left column of the window: the floating window
    # follows the cursor, so each step maps the *global* path onto the (moved) bar
    bar = _bar(dock)
    g0 = bar.mapToGlobal(start)
    g1 = w.mapToGlobal(QPoint(60, w.height() // 2))
    QTest.mousePress(bar, Qt.LeftButton, Qt.NoModifier, start)
    h.pump(0.1)
    for k in range(1, 15):
        g = QPoint(g0.x() + (g1.x() - g0.x()) * k // 14, g0.y() + (g1.y() - g0.y()) * k // 14)
        QTest.mouseMove(bar, bar.mapFromGlobal(g))
        h.pump(0.05)
    QTest.mouseRelease(bar, Qt.LeftButton, Qt.NoModifier, bar.mapFromGlobal(g1))
    h.pump(0.6)
    h.check("dragging a floating panel back onto the window docks it", not dock.isFloating())
    # a tab dragged out creates a bar from the title-bar sync, mid-drag
    tab_dock = w._history_dock
    tab_dock.setFloating(True)
    h.pump(0.5)
    h.check("a tabbed panel floated gets a DockTitleBar", isinstance(tab_dock.titleBarWidget(), DockTitleBar))
    tab_dock.setFloating(False)
    h.pump(0.5)
    h.check("...and none again once tabbed", not isinstance(tab_dock.titleBarWidget(), DockTitleBar))
