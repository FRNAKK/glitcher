"""History panel (WP8): labelled entries, jump back 3 from the panel == 3 undos,
a new edit truncates the future. Real clicks on the panel's list.

Second half (review fixes): undo onto / jumps across a paint stroke (a
PixelPatch entry) give the same document *and pixels* as plain undo/redo; the
panel respects the busy state; a jump closes a live Free Transform session; a
pending edit's label/state survive undo and a click on the current row; open
resets the timeline; keyboard Enter/Space jump, arrows don't fake a state."""

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from glitcher import document_to_dict, get_effect
from glitcher.canvas import with_layer


def run(h):
    w = h.w
    h.check("blank canvas row is 'New'", w._history.labels() == ["New"])
    h.load("people.png")
    h.check("open resets the timeline", w._history.labels() == ["Open people.png"] and w._history.cursor == 0)
    w._history_dock.show()
    w._history_dock.raise_()  # a tab of the right column — raise it for the screenshot
    h.pump(0.3)

    for name in ("rgb_shift", "hue_saturation", "pixel_sort"):
        w._add_step(get_effect(name))
        h.pump(0.8)
    w._on_layer_property_changed(w._selected_layer_id, {"opacity": 0.8})
    h.pump(0.8)
    w._on_duplicate_layer()
    h.pump(0.8)
    w._on_new_empty_layer()
    h.pump(0.8)

    labels = w._history.labels()
    want = [f"Add {get_effect(n).label}" for n in ("rgb_shift", "hue_saturation", "pixel_sort")]
    want += ["Layer Opacity", "Duplicate Layer", "New Layer"]
    h.check("labels are meaningful", labels[-6:] == want)
    h.check("panel rows == history entries", w._history_panel._list.count() == len(labels))
    h.shot("six_actions")

    # Reference: 3 plain undos on the live document, then back.
    top = w._history.cursor
    for _ in range(3):
        w._undo()
        h.pump(0.5)
    expected = document_to_dict(w._document)
    for _ in range(3):
        w._redo()
        h.pump(0.5)
    h.check("back at the top after 3 redos", w._history.cursor == top)

    lst = w._history_panel._list
    rect = lst.visualItemRect(lst.item(top - 3))
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
    h.pump(1.5)
    h.check("click jumped back 3", w._history.cursor == top - 3)
    h.check("document == 3 undos", document_to_dict(w._document) == expected)
    h.check("future rows are still listed", lst.count() == len(labels))
    h.shot("jumped_back")

    w._add_step(get_effect("rgb_shift"))
    h.pump(1.0)
    h.check("new edit truncates the future", not w._history.can_redo and lst.count() == top - 3 + 2)
    h.shot("truncated")

    _stroke_cases(h)
    _busy_case(h)
    _transform_case(h)
    _pending_cases(h)
    _keyboard_cases(h)
    _rereview_cases(h)


def _paint(w, h):
    layer = w._document.layers[0]
    src = w._layer_sources[layer.id]
    before = src[0:20, 0:20].copy()
    after = np.full_like(before, 7)
    src[0:20, 0:20] = after
    w._commit_pixel_patch(layer.id, 0, 0, before, after, label="Brush")
    h.pump(0.6)


def _state(w):
    return document_to_dict(w._document), w._document.layers[0].source[0:20, 0:20].copy()


def _same(a, b):
    return a[0] == b[0] and np.array_equal(a[1], b[1])


def _stroke_cases(h):
    """Fix 1: one Ctrl+Z onto a stroke entry, and jumps across strokes."""
    w = h.w
    h.load("people.png")  # (the pipeline carries over on open)
    _paint(w, h)
    steps = len(w._pipeline.steps)
    w._add_step(get_effect("hue_saturation"))
    h.pump(0.8)
    w._undo()
    h.pump(0.8)
    h.check("undo onto a stroke entry restores structure", len(w._pipeline.steps) == steps)
    h.check("undo onto a stroke entry keeps the stroke", np.all(w._document.layers[0].source[0:20, 0:20] == 7))

    h.load("people.png")
    w._add_step(get_effect("rgb_shift")); h.pump(0.6)
    _paint(w, h)
    w._add_step(get_effect("hue_saturation")); h.pump(0.6)
    _paint(w, h)
    w._add_step(get_effect("scanlines")); h.pump(0.6)
    top = w._history.cursor
    refs = {top: _state(w)}
    for i in range(top - 1, -1, -1):
        w._undo(); h.pump(0.4)
        refs[i] = _state(w)
    for _ in range(top):
        w._redo(); h.pump(0.4)
    h.check("undo/redo round trip", _same(_state(w), refs[top]))
    ok = True
    for target in (0, top, 2, 4, 1, top):  # crosses both strokes, both ways
        w._jump_to_history(target); h.pump(0.6)
        ok &= w._history.cursor == target and _same(_state(w), refs[target])
    h.check("jumps across strokes == N undo/redo (document + pixels)", ok)


def _busy_case(h):
    """Fix 2: while busy (e.g. a Fill computing) the panel can't jump."""
    w = h.w
    cursor = w._history.cursor
    w._set_busy(True)
    w._add_step(get_effect("rgb_shift")); h.pump(0.6)  # a capture mid-busy must not re-enable undo
    h.check("busy: undo stays disabled", not w.undo_action.isEnabled())
    h.check("busy: panel disabled", not w._history_panel.isEnabled())
    w._jump_to_history(0); h.pump(0.4)
    h.check("busy: a jump is ignored", w._history.cursor == cursor + 1)
    w._set_busy(False)
    h.check("idle: panel enabled again", w._history_panel.isEnabled() and w.undo_action.isEnabled())


def _transform_case(h):
    """Fix 3/7: a jump (either way) closes a live Free Transform first; Esc
    afterwards rewrites nothing."""
    w = h.w
    h.load("people.png")
    w._on_new_empty_layer(); h.pump(0.6)
    w._add_step(get_effect("rgb_shift")); h.pump(0.6)
    top = w._history.cursor
    w._undo(); w._undo(); h.pump(0.6)  # the new layer is gone in this state
    w._on_free_transform(); h.pump(0.3)
    h.check("transform session open", w._dragging_layer)
    w._dispatch_tool_key(Qt.Key_Right, Qt.ShiftModifier); h.pump(0.3)
    w._jump_to_history(top)
    message = w.statusBar().currentMessage()  # before the async render's own message
    h.pump(1.0)
    h.check("forward jump lands", w._history.cursor == top)
    h.check("transform session closed by the jump", not w._dragging_layer)
    h.check("status tells the truth", message == f"Jumped to '{w._history.labels()[top]}'")
    doc = document_to_dict(w._document)
    w._dispatch_tool_key(Qt.Key_Escape, Qt.NoModifier); h.pump(0.6)
    h.check("Esc after the jump changes nothing", document_to_dict(w._document) == doc and w._history.cursor == top)

    w._on_free_transform(); h.pump(0.3)
    w._dispatch_tool_key(Qt.Key_Right, Qt.ShiftModifier); h.pump(0.3)
    w._redo(); h.pump(0.4)
    h.check("redo mid-transform cancels the session like undo", not w._dragging_layer)


def _pending_edit(w):
    """A real debounced edit (a param tweak), not yet rendered/recorded."""
    w._selected_index = len(w._pipeline.steps) - 1
    step = w._pipeline.steps[w._selected_index]
    key = next(k for k, v in step.values.items() if isinstance(v, (int, float)) and not isinstance(v, bool))
    w._on_params_changed({**step.values, key: step.values[key] + 1})
    return f"Edit {step.effect.label}"


def _pending_cases(h):
    """Fix 5/6: a debounced edit isn't lost by a click on the current row or
    by undo (undo reverts just that edit), and its label isn't inherited."""
    w = h.w
    h.load("people.png")
    w._add_step(get_effect("rgb_shift")); h.pump(0.6)
    n = len(w._history.labels())
    label = _pending_edit(w)
    w._jump_to_history(w._history.cursor); h.pump(0.6)
    h.check("click on the current row keeps the pending edit", w._history.labels() == w._history.labels()[:n] + [label])

    before = document_to_dict(w._document)
    _pending_edit(w)
    w._undo(); h.pump(0.4)
    h.check("undo mid-debounce reverts just the pending edit",
            document_to_dict(w._document) == before and w._history.can_redo)
    # An edit that names nothing (like the reviewer's lock toggle) gets the default.
    w._document = with_layer(w._document, w._selected_layer_id, opacity=0.3)
    w._render_preview(); h.pump(0.6)
    h.check("no stale label after undo", w._history.labels()[-1] == "Edit")


def _keyboard_cases(h):
    """Fix 10/11: Enter/Space jump, arrows don't select a fake state; an
    identical refresh doesn't scroll the list."""
    w = h.w
    h.load("people.png")
    for _ in range(3):
        w._add_step(get_effect("rgb_shift")); h.pump(0.5)
    lst = w._history_panel._list
    lst.setFocus(); h.pump(0.2)
    top = w._history.cursor
    h.key(lst, Qt.Key_Up)
    h.check("arrow doesn't move the state", w._history.cursor == top)
    h.check("arrow doesn't highlight a fake state", [i.row() for i in lst.selectedIndexes()] in ([], [top]))
    h.key(lst, Qt.Key_Return, settle=0.8)
    h.check("Enter jumps to the focused row", w._history.cursor == top - 1)
    h.key(lst, Qt.Key_Up)
    h.key(lst, Qt.Key_Space, settle=0.8)
    h.check("Space jumps to the focused row", w._history.cursor == top - 2)

    for _ in range(30):
        w._history.push({"filler": _}, "Filler")
    w._update_history_actions(); h.pump(0.2)
    bar = lst.verticalScrollBar()
    bar.setValue(0)
    w._update_history_actions(); h.pump(0.2)
    h.check("identical refresh keeps the scroll position", bar.value() == 0)


def _rereview_cases(h):
    _open_closes_transform(h)
    _no_empty_entry_after_stroke(h)
    _busy_is_counted(h)
    _move_drag_then_undo(h)
    _patch_document_is_a_copy(h)
    _long_jump_refreshes_once(h)
    from ui.window.docks import WINDOW_STATE_KEY
    h.check("L4: window state key bumped past the v6 layout", WINDOW_STATE_KEY == "ui/window_state_v8")


def _esc_is_safe(w):
    try:
        w._dispatch_tool_key(Qt.Key_Escape, Qt.NoModifier)
        return True
    except Exception:  # noqa: BLE001
        return False


def _open_closes_transform(h):
    """H1: Ctrl+T, arrows, then Open — the session must not survive the new document."""
    w = h.w
    h.load("people.png")
    w._on_free_transform(); h.pump(0.3)
    w._dispatch_tool_key(Qt.Key_Right, Qt.ShiftModifier); h.pump(0.3)
    h.load("people.png")
    h.check("H1: open closes the transform session", not w._dragging_layer)
    w._add_step(get_effect("rgb_shift")); h.pump(0.6)
    h.check("H1: edits after open are recorded", len(w._history.labels()) == 2)
    h.check("H1: Esc after open is safe", _esc_is_safe(w))


def _no_empty_entry_after_stroke(h):
    """M1: an unchanged document after a stroke records nothing."""
    w = h.w
    h.load("people.png")
    _paint(w, h)
    n = len(w._history.labels())
    w.compare_action.setChecked(True); h.pump(0.6)
    w.compare_action.setChecked(False); h.pump(0.6)
    w._on_free_transform(); h.pump(0.3)
    w._undo(); h.pump(0.6)  # drops the (unchanged) transform
    h.check("M1: no empty entry after a stroke", len(w._history.labels()) == n and w._history.cursor == n - 1)


def _busy_is_counted(h):
    """M2: Proof finishing while a Fill computes must not re-enable undo."""
    w = h.w
    w._add_step(get_effect("rgb_shift")); h.pump(0.6)
    w._set_busy(True)   # Fill
    w._set_busy(True)   # Proof
    w._set_busy(False)  # Proof done
    h.check("M2: still busy after one of two operations ends",
            not w.undo_action.isEnabled() and not w._history_panel.isEnabled())
    h.check("M2: Proof disabled while busy", not w.proof_action.isEnabled())
    w._set_busy(False)  # Fill done
    h.check("M2: idle after both", w.undo_action.isEnabled() and w.proof_action.isEnabled())


def _move_drag_then_undo(h):
    """M3: Ctrl+Z mid Move-tool drag ends the drag first (like Transform)."""
    w = h.w
    h.load("people.png")
    w._on_duplicate_layer(); h.pump(0.6)
    cursor = w._history.cursor
    layer = w._document.layers[-1]
    origin = (layer.x, layer.y)
    scale = w._preview_scale()
    centre = QPointF(layer.source.shape[1] / 2 * scale, layer.source.shape[0] / 2 * scale)
    w._on_layer_drag_started(centre)
    w._on_layer_drag_moved(centre + QPointF(30, 30))
    w._undo(); h.pump(0.4)
    try:
        w._on_layer_drag_moved(centre + QPointF(60, 60))
        w._on_layer_drag_ended(); h.pump(0.6)
        ok = True
    except Exception:  # noqa: BLE001
        ok = False
    h.check("M3: drag events after the undo are harmless", ok)
    moved = w._document.layers[-1]
    h.check("M3: undo cancelled the drag, nothing else",
            w._drag_layer_id is None and w._history.cursor == cursor and (moved.x, moved.y) == origin)


def _patch_document_is_a_copy(h):
    """L3: a stroke entry's structure shares no mutable dict with the live document."""
    w = h.w
    h.load("people.png")
    w._document = with_layer(w._document, w._document.layers[0].id, text_spec={"text": "a"})
    w._render_preview(); h.pump(0.4)
    _paint(w, h)
    patch = w._history.peek()
    h.check("L3: patch.document copied at creation",
            patch.document["layers"][0]["text_spec"] is not w._document.layers[0].text_spec)
    w._add_step(get_effect("rgb_shift")); h.pump(0.6)
    w._undo(); h.pump(0.6)
    h.check("L3: restore doesn't hand out the stored dict",
            w._document.layers[0].text_spec is not patch.document["layers"][0]["text_spec"])


def _long_jump_refreshes_once(h):
    """Fatti #40: a long jump downscaled the selected layer twice per step (~68 ms a step on
    24 MP); now once at the end, and the preview caches still follow painted pixels."""
    import ui.window.layers as layers_mixin
    from ui import settings

    w = h.w
    h.load("people.png")
    for i in range(6):
        w._on_layer_property_changed(w._selected_layer_id, {"opacity": 0.4 + i * 0.1})
        w._flush_pending_edit()
    _paint(w, h)
    _paint(w, h)
    top = w._history.cursor
    real, calls = layers_mixin.downscale_for_preview, []
    layers_mixin.downscale_for_preview = lambda *a: calls.append(1) or real(*a)
    try:
        w._jump_to_history(0)
        landed_back, back = w._history.cursor, len(calls)
        w._jump_to_history(top)
        landed_top = w._history.cursor
    finally:
        layers_mixin.downscale_for_preview = real
    h.pump(0.8)
    h.check(f"long jump: lands on 0 then on {top} ({landed_back}, {landed_top})", (landed_back, landed_top) == (0, top))
    h.check(f"long jump: preview caches rebuilt once per jump, not per step ({back}, {len(calls) - back}"
            f" downscales for {top} steps)", 1 <= back <= 2 and len(calls) - back <= 2)
    fresh = real(w._source, settings.get("editing/preview_max_side"))
    h.check("long jump: preview cache matches the painted pixels", np.array_equal(w._preview_source, fresh))

    # A jump that crosses only strokes behaves like N undos: the selected step stays selected.
    w._add_step(get_effect("rgb_shift")); h.pump(0.6)
    _paint(w, h)
    _paint(w, h)
    w._step_list.setCurrentRow(0); h.pump(0.3)
    selected, top = w._selected_index, w._history.cursor
    w._jump_to_history(top - 2); h.pump(0.6)
    h.check(f"jump across strokes only keeps the selected step ({selected} -> {w._selected_index})",
            w._history.cursor == top - 2 and selected is not None and w._selected_index == selected)
