"""Regression for the two "my freehand stroke vanished" bugs (commit 0ad7256,
Fatti #24): (a) with a step in the pipeline the stroke disappeared on release
(render cache blind to in-place writes); (b) a layer opened from a file and then
painted was saved as a reference to the original file, losing the stroke."""

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QFileDialog

from glitcher import get_effect
from ui.project_io import load_project


def is_red(pixel):
    return pixel[0] > 200 and pixel[1] < 60 and pixel[2] < 60


def run(h):
    w = h.w
    h.load("people.png")
    w._add_step(get_effect("hue_saturation"))
    h.pump(2)
    w._foreground_color = (255, 0, 0)
    scale = w._preview_scale()

    def rendered_at(x, y):
        return tuple(int(v) for v in w._last_rendered_array[round(y * scale), round(x * scale)][:3])

    def source_at(doc, x, y):
        return tuple(int(v) for v in doc.layers[0].source[y, x][:3])

    def at(x, y):
        return QPointF(x * scale, y * scale)

    w.brush_tool_action.trigger()
    h.pump(0.2)
    w._tools["brush"].size = 40
    w._tools["brush"].hardness = 1.0
    w._on_tool_pressed(at(30, 30)); w._on_tool_moved(at(60, 30)); w._on_tool_released(at(60, 30))
    h.pump(2)
    h.check("stroke is in the layer pixels", is_red(source_at(w._document, 30, 30)))
    h.check("(a) stroke stays visible after release with a step in the pipeline", is_red(rendered_at(30, 30)))

    project = h.tmp / "paint.glitchproj"
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(project), ""))
    w._on_save_project_as(); h.pump(1)
    doc, _, _ = load_project(project)
    h.check("(b) save + reopen keeps the stroke", is_red(source_at(doc, 30, 30)))

    w._on_tool_pressed(at(30, 60)); w._on_tool_released(at(30, 60)); h.pump(1.5)
    w._on_save_project(); h.pump(1)
    doc, _, _ = load_project(project)
    h.check("(b2) a second stroke + Save (no dialog) keeps it", is_red(source_at(doc, 30, 60)))

    w._undo(); h.pump(1.5)
    h.check("(c) undo removes the stroke from the render", not is_red(rendered_at(30, 60)))
    w._redo(); h.pump(1.5)
    h.check("(c) redo brings it back", is_red(rendered_at(30, 60)))
    w._discard_autosave()
