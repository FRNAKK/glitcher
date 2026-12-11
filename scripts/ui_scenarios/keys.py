"""Keyboard shortcuts through real key events (Fatti #23), plus Z for Zoom."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog



def run(h):
    w, check, key = h.w, h.check, h.key
    h.load("people.png")
    w._import_layer(h.image("luna.png"))
    h.pump(1.5)
    target = w._preview
    target.setFocus()
    h.pump(0.2)

    key(target, Qt.Key_V); check("V -> Move", w.move_tool_action.isChecked())
    key(target, Qt.Key_E); check("E -> Eraser", w._active_tool is w._tools["eraser"])
    key(target, Qt.Key_5); check("5 -> eraser opacity 50%", abs(w._tools["eraser"].opacity - 0.5) < 1e-9)
    w._tools["eraser"].hardness = 0.5
    key(target, Qt.Key_BraceRight, Qt.ShiftModifier)
    check("Shift+] -> harder (0.75)", abs(w._tools["eraser"].hardness - 0.75) < 1e-9)
    key(target, Qt.Key_BraceLeft, Qt.ShiftModifier)
    key(target, Qt.Key_BraceLeft, Qt.ShiftModifier)
    check("Shift+[ x2 -> softer (0.25)", abs(w._tools["eraser"].hardness - 0.25) < 1e-9)
    key(target, Qt.Key_B); check("B -> Brush", w._active_tool is w._tools["brush"])
    key(target, Qt.Key_Z); check("Z -> Zoom", w._active_tool is w._tools["zoom"] and w.zoom_tool_action.isChecked())
    key(target, Qt.Key_H); check("H -> Pan", w.pan_tool_action.isChecked())

    n = len(w._document.layers)
    key(target, Qt.Key_J, Qt.ControlModifier, settle=1)
    check("Ctrl+J duplicates layer", len(w._document.layers) == n + 1)
    top = w._selected_layer_id
    key(target, Qt.Key_BracketLeft, Qt.AltModifier)
    check("Alt+[ selects layer below", w._selected_layer_id != top)
    sel = w._selected_layer_id
    idx = [layer.id for layer in w._document.layers].index(sel)
    key(target, Qt.Key_BracketRight, Qt.ControlModifier)
    check("Ctrl+] brings forward", [layer.id for layer in w._document.layers].index(sel) == idx + 1)
    key(target, Qt.Key_3)
    check("3 (no paint tool) -> layer opacity 30%",
          abs(next(layer for layer in w._document.layers if layer.id == sel).opacity - 0.3) < 1e-9)

    steps = len(w._pipeline.steps)
    key(target, Qt.Key_L, Qt.ControlModifier)
    check("Ctrl+L adds Levels", len(w._pipeline.steps) == steps + 1 and w._pipeline.steps[-1].effect.name == "levels")
    key(target, Qt.Key_I, Qt.ControlModifier)
    check("Ctrl+I adds Invert (solarize 0)",
          w._pipeline.steps[-1].effect.name == "solarize" and w._pipeline.steps[-1].values["threshold"] == 0)
    key(target, Qt.Key_U, Qt.ControlModifier | Qt.ShiftModifier)
    check("Ctrl+Shift+U desaturates", w._pipeline.steps[-1].values.get("saturation") == 0.0)
    key(target, Qt.Key_Z, Qt.ControlModifier); h.pump(1)
    check("Ctrl+Z undoes", len(w._pipeline.steps) == steps + 2)
    key(target, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier); h.pump(1)
    check("Ctrl+Shift+Z redoes", len(w._pipeline.steps) == steps + 3)

    target.setFocus(); key(target, Qt.Key_Tab)
    check("Tab hides panels", not w._layers_dock.isVisible() and not w._toolbar.isVisible()
          and not w._tools_toolbar.isVisible())
    h.shot("panels_hidden")
    target.setFocus(); key(target, Qt.Key_Tab)
    check("Tab shows panels and both toolbars", w._layers_dock.isVisible()
          and w._toolbar.isVisible() and w._tools_toolbar.isVisible())
    w._seed_spin.setFocus(); key(w._seed_spin, Qt.Key_Tab)
    check("Tab in a field still moves focus", w._layers_dock.isVisible())
    w._foreground_color = (10, 20, 30); target.setFocus(); key(target, Qt.Key_D)
    check("D -> default colors", w._foreground_color == (255, 255, 255))

    calls = []
    project = h.tmp / "keys.glitchproj"
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (calls.append(1), (str(project), ""))[1])
    key(target, Qt.Key_S, Qt.ControlModifier); h.pump(1)
    check("Ctrl+S (photoshop) asks once, saves project", len(calls) == 1 and project.exists())
    key(target, Qt.Key_S, Qt.ControlModifier); h.pump(1)
    check("Ctrl+S again saves without asking", len(calls) == 1)
    check("title shows project", "keys.glitchproj" in w.windowTitle())
    w._apply_keymap("glitcher")
    check("classic scheme: Ctrl+S = Export Image",
          w.save_action.shortcut().toString() == "Ctrl+S" and w.save_project_action.shortcut().isEmpty())
    w._apply_keymap("photoshop")
    check("tooltip shows shortcut", "Ctrl" in w.save_project_action.toolTip() or "⌘" in w.save_project_action.toolTip())
    html = w._build_shortcuts_html()
    check("help lists Adjustments + Arrange + Zoom", "Levels" in html and "Bring Forward" in html and "Zoom" in html)

    sel = w._selected_layer_id
    w._preview.setFocus()
    key(w._preview, Qt.Key_BraceRight, Qt.ControlModifier | Qt.ShiftModifier)
    check("Ctrl+Shift+] (as brace) -> to front", w._document.layers[-1].id == sel)
    key(w._preview, Qt.Key_BracketLeft, Qt.ControlModifier | Qt.ShiftModifier)
    check("Ctrl+Shift+[ (as bracket) -> to back", w._document.layers[0].id == sel)

    names = [a.text() for a in w.tool_action_group.actions()]
    check("tool actions come from TOOL_SPECS in toolbar order",
          names == ["Pan", "Move", "Brush", "Eraser", "Fill", "Picker", "Text", "Zoom",
                     "Marquee", "Ellipse Marquee", "Lasso", "Free Transform"])
    w._discard_autosave()
