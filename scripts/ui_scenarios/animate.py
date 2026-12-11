"""Animate dialog: tracks list (add/remove, several at once, reseed combined), the wave
selector shows cycles/seed only where they matter, OK is disabled with nothing to animate,
spec() carries the tracks. Screenshots in the active theme."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialogButtonBox, QWidget
from ui.animate_dialog import AnimateDialog


def run(h):
    w = h.w
    h.load("people.png")
    h.add_steps()
    h.pump(0.5)
    pipeline, layer_id = w._pipeline, w._selected_layer_id
    dlg = AnimateDialog(pipeline, layer_id, has_seeds=False, parent=w)
    dlg.show()
    h.pump(0.3)
    ok = dlg._buttons.button(QDialogButtonBox.Ok)
    h.check("no seeds and no tracks: OK disabled", not ok.isEnabled())
    h.shot("animate_empty", dlg)

    for i in range(dlg._wave_combo.count()):
        if dlg._wave_combo.itemData(i) == "random":
            dlg._wave_combo.setCurrentIndex(i)
    h.check("random shows the seed, hides cycles", not dlg._seed.isHidden() and dlg._cycles.isHidden())
    for i in range(dlg._wave_combo.count()):
        if dlg._wave_combo.itemData(i) == "sine":
            dlg._wave_combo.setCurrentIndex(i)
    h.check("sine shows cycles, hides the seed", dlg._seed.isHidden() and not dlg._cycles.isHidden())
    dlg._add_track()
    dlg._step_combo.setCurrentIndex(min(1, dlg._step_combo.count() - 1))
    dlg._add_track()
    h.pump(0.2)
    h.check("two tracks listed and OK enabled", dlg._list.count() == 2 and ok.isEnabled())
    spec = dlg.spec()
    h.check("spec is 'tracks' mode with both tracks", spec.mode == "tracks" and len(spec.tracks) == 2)
    h.shot("animate_tracks", dlg)
    dlg._list.setCurrentRow(0)
    dlg._remove_track()
    h.check("remove drops the selected track", dlg._list.count() == 1)

    # a track set up but not added is added by OK, not dropped
    n = len(dlg.spec().tracks)
    dlg._wave_combo.setCurrentIndex(2)
    h.check("editing a track marks it pending (OK stays enabled)", ok.isEnabled() and dlg._dirty)
    dlg.accept()
    h.check("accept() adds the pending track", len(dlg.spec().tracks) == n + 1 and not dlg._dirty)

    # a11y audit: nothing nameless, From/To labelled separately
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QListWidget
    from ui.value_slider import ValueSlider
    nameless = []
    for child in dlg.findChildren(QWidget):
        if isinstance(child, QAbstractButton):
            bad = not (child.text() or child.accessibleName())
        elif isinstance(child, (ValueSlider, QComboBox, QListWidget)):
            bad = not child.accessibleName()
        else:
            continue
        if bad:
            nameless.append(type(child).__name__)
    h.check(f"no nameless controls {nameless}", not nameless)
    h.check("From and To sliders are named separately",
            (dlg._start_slider.accessibleName(), dlg._end_slider.accessibleName()) == ("From", "To"))

    # Tab order follows the visual order even after the sliders were rebuilt
    dlg._step_combo.setCurrentIndex(0)
    dlg._wave_combo.setCurrentIndex(1)  # sine: cycles visible
    h.pump(0.2)
    order = [dlg._param_combo, dlg._wave_combo, dlg._start_slider, dlg._end_slider,
             dlg._cycles, dlg._add_btn, dlg._remove_btn, dlg._list, dlg._pingpong,
             dlg._frames_spin, dlg._fps_spin, dlg._size_spin]
    ok_chain = True
    for a, b in zip(order, order[1:]):
        w = a.nextInFocusChain()
        while w is not b and not w.isVisibleTo(dlg) or w.focusPolicy() == Qt.NoFocus:
            w = w.nextInFocusChain()
            if w is a:
                break
        ok_chain = ok_chain and w is b
    h.check("Tab order: Parameter, Wave, From, To, Cycles, Add track, list, Frames, FPS, size", ok_chain)

    dlg2 = AnimateDialog(pipeline, layer_id, has_seeds=True, parent=w)
    h.check("seeds present: reseed on, OK enabled, mode reseed", dlg2.spec().mode == "reseed"
            and dlg2._buttons.button(QDialogButtonBox.Ok).isEnabled())
    dlg2.deleteLater()
    dlg.deleteLater()
