"""Surprise me appends the picked effects after the existing ones, never
replacing them, and a single Undo takes the whole addition back."""

from PySide6.QtWidgets import QDialog

import ui.window.steps as steps_mod


class _PickFirst:
    """Stands in for VariantsDialog: accepts the first variant without showing."""

    def __init__(self, items, title="", parent=None):
        self._payload = items[0][0]

    def exec(self):
        return QDialog.Accepted

    def selected_payload(self):
        return self._payload


def _wait_idle(h, timeout=60.0):
    waited = 0.0
    while h.w._busy and waited < timeout:
        h.pump(0.3)
        waited += 0.3


def run(h):
    w = h.w
    h.load("people.png")
    real_dialog = steps_mod.VariantsDialog
    steps_mod.VariantsDialog = _PickFirst
    try:
        w._seed_spin.setValue(7)
        w._on_generate_pipeline()
        h.pump(1.0)
        before = list(w._pipeline.steps)
        h.check("Generate gave at least one step", len(before) >= 1)

        w._on_surprise_me()
        _wait_idle(h)
        h.pump(1.0)
        after = list(w._pipeline.steps)
        h.check("Surprise me added effects", len(after) > len(before))
        h.check("the existing steps are kept, same objects, same order",
                all(a is b for a, b in zip(after, before)))
        h.check("the effect list shows every step", w._step_list.count() == len(after))
        h.check("the last added effect is selected", w._step_list.currentRow() == len(after) - 1)

        w._on_surprise_me()
        _wait_idle(h)
        h.pump(1.0)
        again = list(w._pipeline.steps)
        h.check("a second Surprise me adds on top again", len(again) > len(after)
                and all(a is b for a, b in zip(again, after)))
        h.shot("surprise_steps")

        w._undo()
        h.pump(1.0)
        h.check("one Undo removes only the last Surprise me addition",
                [s.effect.name for s in w._pipeline.steps] == [s.effect.name for s in after])
    finally:
        steps_mod.VariantsDialog = real_dialog
