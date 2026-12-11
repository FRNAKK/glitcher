"""C3: hold backslash / C to see the clean image (and always get the render back),
the animated zoom (exact landing, instant with Reduce motion) and the working badge."""

from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt, QThread
from PySide6.QtTest import QTest

import ui.window.preview as wp
from dataclasses import replace

from glitcher import Pipeline
from glitcher.canvas import render_document


def run(h):
    w = h.w
    h.load("people.png")
    h.add_steps(("rgb_shift", "scanlines"))
    view = w._preview
    view.setFocus()
    h.pump(1.0)
    live = view.viewport().grab().toImage()
    h.shot("live")

    for label, key in (("backslash", Qt.Key_Backslash), ("C", Qt.Key_C)):
        QTest.keyPress(view, key)
        h.pump(1.5)
        held = view.viewport().grab().toImage()
        h.check(f"{label}: press shows a different canvas (clean)", held != live and view.holding_clean)
        h.check(f"{label}: the item underneath is hidden", not view._pixmap_item.isVisible())
        if key == Qt.Key_C:
            h.shot("held")
            clean_doc = replace(w._document, layers=[replace(l, pipeline=Pipeline()) for l in w._document.layers])
            clean = render_document(clean_doc, scale=w._preview_scale())
        QTest.keyRelease(view, key)
        h.pump(0.5)
        h.check(f"{label}: release restores the render", view.viewport().grab().toImage() == live
                and not view.holding_clean and view._pixmap_item.isVisible())
        h.check(f"{label}: no clean pixmap kept at rest", not view.has_clean_image)

    # The held canvas is pixel-identical to a canvas showing the clean render
    view.end_hold_clean()
    view.set_image(clean)
    h.pump(0.3)
    def below_badge(img):  # the "Original" badge sits in the top-left corner
        return img.copy(0, 80, img.width(), img.height() - 80)

    as_clean = below_badge(view.viewport().grab().toImage())
    QTest.keyPress(view, Qt.Key_C)
    h.pump(1.0)
    h.check("held canvas == the clean render", below_badge(view.viewport().grab().toImage()) == as_clean)
    QTest.keyRelease(view, Qt.Key_C)
    w._render_preview()
    h.pump(1.0)
    h.check("render back after the clean check", view.viewport().grab().toImage() == live)

    # Focus on a list or combo must not swallow the key (type-ahead) nor move the selection
    from PySide6.QtWidgets import QComboBox, QLineEdit
    combos = w._mood_dock.findChildren(QComboBox)
    for name, widget in (("steps list", w._step_list), ("layers list", w._layers_panel._list),
                         *[(f"combo {i}", c) for i, c in enumerate(combos)]):
        if not widget.isVisible():
            continue
        widget.setFocus()
        h.pump(0.1)
        before_row = widget.currentRow() if hasattr(widget, "currentRow") else widget.currentIndex()
        QTest.keyPress(widget, Qt.Key_C)
        h.pump(0.6)
        started = view.holding_clean
        QTest.keyRelease(widget, Qt.Key_C)
        h.pump(0.2)
        after_row = widget.currentRow() if hasattr(widget, "currentRow") else widget.currentIndex()
        h.check(f"C with focus on {name} starts the hold, selection unchanged",
                started and before_row == after_row and not view.holding_clean)
    edit = QLineEdit(w)
    edit.show()
    edit.setFocus()
    QTest.keyClick(edit, Qt.Key_C)
    h.check("C in a text field types, no hold", edit.text().lower() == "c" and not view.holding_clean)
    edit.deleteLater()
    view.setFocus()
    # another key (Cmd/Ctrl) pressed mid-hold ends it even if C's release is lost
    QTest.keyPress(view, Qt.Key_C)
    h.pump(0.3)
    QTest.keyPress(view, Qt.Key_Control)
    h.check("a modifier press ends the hold", not view.holding_clean)
    QTest.keyRelease(view, Qt.Key_Control)
    QTest.keyRelease(view, Qt.Key_C)

    # The badge stays in the corner while panning
    view.zoom_to(4.0)
    h.pump(0.2)
    view._busy._place()
    corner = view._busy.pos()
    view.horizontalScrollBar().setValue(view.horizontalScrollBar().value() + 40)
    h.pump(0.2)
    view._busy._place()
    h.check("badge does not move with the pan", view._busy.pos() == corner)
    view.reset_view()
    h.pump(0.2)

    # Compare on: the hold shows the clean over the whole canvas, release goes back to the split
    w.compare_action.setChecked(True)
    h.pump(1.5)
    split = view.viewport().grab().toImage()
    QTest.keyPress(view, Qt.Key_C)
    h.pump(0.5)
    h.check("hold with Compare on shows the clean", view.viewport().grab().toImage() != split)
    QTest.keyRelease(view, Qt.Key_C)
    h.pump(0.4)
    h.check("release returns to the split view", view.viewport().grab().toImage() == split)
    w.compare_action.setChecked(False)
    h.pump(0.8)

    # Release must always restore: window deactivation, canvas hidden, quick tap
    QTest.keyPress(view, Qt.Key_C)
    h.pump(1.0)
    QCoreApplication.sendEvent(w, QEvent(QEvent.WindowDeactivate))
    h.check("window deactivation ends the hold", not view.holding_clean and view._pixmap_item.isVisible())
    QTest.keyRelease(view, Qt.Key_C)
    QTest.keyPress(view, Qt.Key_C)
    h.pump(0.5)
    view.hide()
    h.check("hiding the canvas (explorer) ends the hold", not view.holding_clean)
    view.show()
    h.pump(0.3)
    QTest.keyRelease(view, Qt.Key_C)
    QTest.keyClick(view, Qt.Key_C)
    h.check("a quick tap ends cleanly", not view.holding_clean and view._pixmap_item.isVisible())

    # Shortcuts for Compare
    h.key(w, Qt.Key_B, Qt.ControlModifier | Qt.ShiftModifier)
    h.check("Ctrl+Shift+B toggles Compare", w.compare_action.isChecked())
    h.key(w, Qt.Key_B, Qt.ControlModifier | Qt.ShiftModifier)
    h.check("Ctrl+Shift+B toggles Compare off", not w.compare_action.isChecked())

    # Zoom: animated and exact; instant with Reduce motion
    view.reset_view()
    fit = view.zoom_level
    view.zoom_in()
    h.check("zoom in is animated (not yet at the goal)", abs(view.zoom_level - fit * 1.15) > 1e-9)
    h.pump(0.4)
    h.check("zoom in lands exactly", abs(view.zoom_level - fit * 1.15) < 1e-9)
    view.actual_size()
    h.pump(0.4)
    h.check("1:1 lands exactly on 100%", view.zoom_level == 1.0)
    view.fit_animated()
    h.pump(0.4)
    h.check("Fit lands exactly on the fit zoom", abs(view.zoom_level - fit) < 1e-9 and view._fit_mode)
    QSettings().setValue("ui/reduce_motion", True)
    view.actual_size()
    h.check("Reduce motion: instant", view.zoom_level == 1.0)
    view.fit_animated()
    h.check("Reduce motion: Fit instant", abs(view.zoom_level - fit) < 1e-9)

    # Working badge: only after 200 ms, gone at the end, nothing running at rest
    busy = view._busy
    running = busy._spin.State.Running
    h.check("badge hidden at rest, no timers",
            not busy.isVisible() and not busy._delay.isActive() and busy._spin.state() != running)

    class Slow(wp.PreviewWorker):
        def run(self):
            QThread.msleep(900)
            super().run()

    original = wp.PreviewWorker
    wp.PreviewWorker = Slow
    try:
        w._schedule_preview()
        h.pump(0.1)
        h.check("badge not shown before 200 ms", not busy.isVisible())
        h.pump(0.35)
        h.check("badge visible on a slow render", busy.isVisible())
        h.check("static with Reduce motion", busy._spin.state() != running)
        h.shot("busy_static", view)
        QSettings().setValue("ui/reduce_motion", False)
        h.pump(1.5)
        h.check("badge gone when the render ends", not busy.isVisible())
        w._schedule_preview()
        h.pump(0.5)
        h.check("badge spins without Reduce motion", busy.isVisible() and busy._spin.state() == running)
        h.shot("busy_spinning", view)
        h.pump(1.5)
        h.check("spin stops at the end", busy._spin.state() != running and not busy.isVisible())
    finally:
        wp.PreviewWorker = original
        QSettings().setValue("ui/reduce_motion", False)
