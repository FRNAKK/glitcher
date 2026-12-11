"""25-step behavioral smoke (Fatti #22): every major window action runs
without an exception. A step passes if it does not raise."""

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QFileDialog

from ui.project_io import load_project
from ui.theme import get_theme_manager


def run(h):
    w = h.w
    project = h.tmp / "smoke.glitchproj"
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(project), ""))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(project), ""))

    h.load("people.png")
    h.add_steps()
    step = h.step
    step("select step + change param", lambda: (
        w._step_list.setCurrentRow(1),
        w._on_params_changed({**w._pipeline.steps[1].values, "r_dx": 30})))
    step("undo", w._undo)
    step("redo", w._redo)
    step("duplicate step", w._duplicate_selected)
    step("randomize step", w._randomize_selected)
    step("generate pipeline", w._on_generate_pipeline)
    step("reroll unlocked", w._reroll_unlocked)
    step("import second layer", lambda: w._import_layer(h.image("luna.png")))
    h.check("two layers after import", len(w._document.layers) == 2)
    step("duplicate layer", w._on_duplicate_layer)
    step("flip layer", lambda: w._on_flip_layer(True))
    step("merge down", w._on_merge_down, settle=2)
    step("flatten", w._on_flatten, settle=2)
    step("brush tool stroke", lambda: (
        w.brush_tool_action.trigger(),
        w._on_tool_pressed(QPointF(50, 50)), w._on_tool_moved(QPointF(80, 90)), w._on_tool_released(QPointF(80, 90))))
    step("undo stroke", w._undo)
    step("pan tool", w.pan_tool_action.trigger)
    step("compare on/off", lambda: (w.compare_action.setChecked(True), h.pump(1), w.compare_action.setChecked(False)))
    step("proof on/off", lambda: (w.proof_action.setChecked(True), h.pump(2), w.proof_action.setChecked(False)))
    step("save project", w._on_save_project, settle=1.5)
    h.check("project file written", project.exists())
    step("open project", w._on_open_project, settle=2)
    h.check("project reopens with layers", bool(load_project(project)[0].layers))
    step("autosave tick", w._autosave_tick, settle=1.5)
    step("theme toggle x2", lambda: (get_theme_manager().toggle(), h.pump(0.3), get_theme_manager().toggle()))
    step("reset layout", w._on_reset_layout)
    step("canvas size fit", w._on_fit_canvas_to_layers)
    step("remove step", w._remove_selected)
    step("reset pipeline", w._reset_pipeline)
    h.shot("end")
    w._discard_autosave()
