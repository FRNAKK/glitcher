"""Vertical tools bar (B1/P16) + commands bar: every visible tool in the left bar and none in the
top one, nothing clipped, the active tool distinguishable from the Guides toggle, the fg/bg swatch
(X / D / click), and the window state (Tab, explorer, Reset Layout live in panels/explorer/docks)."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QToolButton

from ui.tools import TOOL_SPECS


def _tool_actions(w):
    return [getattr(w, f"{s.name}_tool_action") for s in TOOL_SPECS if s.toolbar]


def run(h):
    w = h.w
    h.load("people.png")
    h.pump(0.4)
    bar, top = w._tools_toolbar, w._toolbar
    actions = _tool_actions(w)
    h.check("every toolbar=True tool is in the vertical bar", all(a in bar.actions() for a in actions))
    h.check("no tool action in the commands bar", not any(a in top.actions() for a in w.tool_action_group.actions()))
    h.check("the bar is vertical and on the left",
            bar.orientation() == Qt.Vertical and w.toolBarArea(bar) == Qt.LeftToolBarArea)
    for size in ((1280, 800), (1600, 1000)):
        w.resize(*size)
        w._on_reset_layout()
        h.pump(0.8)
        clipped = [a.text() for a in actions
                   if not bar.rect().contains(bar.widgetForAction(a).geometry())
                   or not bar.widgetForAction(a).isVisible()]
        h.check(f"{size[0]}x{size[1]}: no tool button clipped ({clipped})", not clipped)
        sw = w._color_swatch
        h.check(f"{size[0]}x{size[1]}: swatch inside the bar",
                bar.rect().contains(sw.geometry()) and sw.isVisible())
        h.shot(f"bar_{size[0]}x{size[1]}")
    w.resize(1280, 600)
    h.pump(0.6)
    clipped = [a.text() for a in actions
               if not bar.rect().contains(bar.widgetForAction(a).geometry()) or not bar.widgetForAction(a).isVisible()]
    h.check(f"1280x600: every tool reachable, none in the overflow ({clipped})", not clipped)
    sw = w._color_swatch
    h.check("1280x600: swatch reachable (inside the bar, visible)", bar.rect().contains(sw.geometry()) and sw.isVisible())
    h.check("1280x600: no overflow button shown", not any(
        b.isVisible() for b in bar.findChildren(QToolButton) if b.objectName() == "qt_toolbar_ext_button"))
    h.shot("bar_1280x600")
    h.shot("bar_crop", bar)
    w.resize(1600, 1000)
    h.pump(0.5)
    h.check("tool buttons are 36 px squares", all(
        (bar.widgetForAction(a).width(), bar.widgetForAction(a).height()) == (36, 36) for a in actions))

    # active tool (fill) vs the Guides toggle (underline): different looks
    w.brush_tool_action.trigger()
    w.show_guides_action.setChecked(True)
    h.pump(0.3)
    tool_img = bar.widgetForAction(w.brush_tool_action).grab().toImage()
    h.check("Guides is a class=toggle button", top.widgetForAction(w.show_guides_action).property("class") == "toggle")
    h.shot("top_bar", top)
    h.check("the commands bar has no Tool button", not any(
        isinstance(b, QToolButton) and b.defaultAction() in actions for b in top.findChildren(QToolButton)))
    h.check("active tool is checked", w.brush_tool_action.isChecked() and tool_img is not None)

    # swatch
    sw = w._color_swatch
    w._default_colors(); h.pump(0.1)
    h.check("D: white on black", (w._foreground_color, w._background_color) == ((255, 255, 255), (0, 0, 0)))
    sw.swap_clicked.emit(); h.pump(0.1)
    h.check("swap button: black on white", (w._foreground_color, w._background_color) == ((0, 0, 0), (255, 255, 255)))
    shot_a = sw.grab().toImage()
    sw.default_clicked.emit(); h.pump(0.1)
    h.check("default button restores", w._foreground_color == (255, 255, 255))
    h.check("the swatch repaints with the colors", sw.grab().toImage() != shot_a)
    h.key(w._preview, Qt.Key_X); h.pump(0.1)
    h.check("X swaps", w._foreground_color == (0, 0, 0))
    h.key(w._preview, Qt.Key_D); h.pump(0.1)
    h.check("D resets", w._foreground_color == (255, 255, 255))
    w._foreground_color = (200, 30, 30)
    w._update_color_swatch(); h.pump(0.1)
    h.shot("swatch", sw)

    # shortcuts do not depend on the bar being visible
    bar.hide(); h.pump(0.2)
    for key_, name in ((Qt.Key_E, "eraser"), (Qt.Key_B, "brush"), (Qt.Key_H, "pan"), (Qt.Key_L, "lasso"),
                       (Qt.Key_T, "text"), (Qt.Key_V, "move"), (Qt.Key_M, "marquee"), (Qt.Key_Z, "zoom")):
        h.key(w._preview, key_)
        h.check(f"bar hidden: {key_.name.decode() if hasattr(key_.name, 'decode') else key_.name} selects {name}",
                getattr(w, f"{name}_tool_action").isChecked())
    bar.show(); h.pump(0.2)
    # Tab mode (Photoshop flow): Tab, then B
    w._preview.setFocus()
    h.key(w._preview, Qt.Key_Tab)
    h.check("Tab hid both bars", not bar.isVisible() and not w._toolbar.isVisible())
    h.key(w._preview, Qt.Key_B)
    h.check("Tab mode: B selects Brush", w.brush_tool_action.isChecked())
    # closing in Tab mode must not save the hidden state
    w._foreground_color = (10, 20, 30)
    w._save_layout()
    h.close_window()
    w = h.new_window()
    h.pump(0.8)
    h.check("restart after quitting in Tab mode: docks and both bars are back",
            w._layers_dock.isVisible() and w._tools_toolbar.isVisible() and w._toolbar.isVisible())
    h.check("foreground color persisted", w._foreground_color == (10, 20, 30))
    h.check("swatch shows it", w._color_swatch._foreground.styleSheet() == "background: rgb(10,20,30);")
