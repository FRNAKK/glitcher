"""Undo/redo stack: cursor movement, redo-tail truncation, bound, dedup."""

from __future__ import annotations

import pytest

from ui.history import UndoStack


def test_fresh_stack_cannot_undo_or_redo():
    stack = UndoStack()
    stack.reset({"v": 0})
    assert not stack.can_undo
    assert not stack.can_redo


def test_undo_then_redo_round_trip():
    stack = UndoStack()
    stack.reset({"v": 0})
    stack.push({"v": 1})
    stack.push({"v": 2})

    assert stack.undo() == {"v": 1}
    assert stack.undo() == {"v": 0}
    assert not stack.can_undo
    assert stack.redo() == {"v": 1}
    assert stack.redo() == {"v": 2}


def test_push_after_undo_truncates_redo_tail():
    stack = UndoStack()
    stack.reset({"v": 0})
    stack.push({"v": 1})
    stack.undo()  # back to v0
    stack.push({"v": 9})  # diverge — v1 is gone
    assert not stack.can_redo
    assert stack.undo() == {"v": 0}


def test_identical_push_is_ignored():
    stack = UndoStack()
    stack.reset({"v": 0})
    stack.push({"v": 0})
    assert not stack.can_undo


def test_limit_drops_oldest():
    stack = UndoStack(limit=3)
    stack.reset({"v": 0})
    for i in range(1, 6):
        stack.push({"v": i})
    # Only the last 3 states survive: {4},{5} reachable, plus current {5}.
    assert stack.undo() == {"v": 4}
    assert stack.undo() == {"v": 3}
    assert not stack.can_undo


def test_snapshots_are_isolated_copies():
    stack = UndoStack()
    state = {"steps": [1, 2]}
    stack.reset(state)
    stack.push({"steps": [1, 2, 3]})
    state["steps"].append(999)  # mutate caller's object after pushing
    assert stack.undo() == {"steps": [1, 2]}  # stored copy unaffected


def test_undo_when_empty_raises():
    stack = UndoStack()
    stack.reset({"v": 0})
    with pytest.raises(IndexError):
        stack.undo()


def test_peek_reads_without_moving():
    stack = UndoStack()
    stack.reset({"v": 0})
    stack.push({"v": 1})
    assert stack.peek() == {"v": 1}
    assert stack.peek() == {"v": 1}  # calling it again doesn't move the cursor
    assert stack.can_undo
    assert stack.undo() == {"v": 0}


def test_pixel_patch_is_not_deepcopied():
    import numpy as np
    from ui.history import PixelPatch

    patch = PixelPatch(layer_id="a", x=0, y=0, before=np.zeros((2, 2, 4), dtype=np.uint8),
                        after=np.ones((2, 2, 4), dtype=np.uint8))
    stack = UndoStack()
    stack.reset({"v": 0})
    stack.push(patch)
    assert stack.peek() is patch
    assert stack.undo() == {"v": 0}
    assert stack.redo() is patch


def test_unchanged_document_after_a_stroke_is_not_a_new_entry():
    import numpy as np
    from ui.history import PixelPatch

    stack = UndoStack()
    stack.reset({"v": 0})
    patch = PixelPatch(layer_id="a", x=0, y=0, before=np.zeros((2, 2, 4), dtype=np.uint8),
                        after=np.ones((2, 2, 4), dtype=np.uint8), document={"v": 0})
    stack.push(patch)
    assert not stack.push({"v": 0})  # a render after the stroke, nothing changed
    assert stack.peek() is patch
    assert stack.push({"v": 1})


def test_pixel_patch_dedup_never_conflates_two_distinct_strokes():
    import numpy as np
    from ui.history import PixelPatch

    stack = UndoStack()
    stack.reset({"v": 0})
    patch_a = PixelPatch(layer_id="a", x=0, y=0, before=np.zeros((2, 2, 4), dtype=np.uint8),
                          after=np.ones((2, 2, 4), dtype=np.uint8))
    patch_b = PixelPatch(layer_id="a", x=0, y=0, before=np.zeros((2, 2, 4), dtype=np.uint8),
                          after=np.ones((2, 2, 4), dtype=np.uint8))
    stack.push(patch_a)
    stack.push(patch_b)  # same field values as patch_a, but a distinct stroke
    assert stack.undo() is patch_a
    assert stack.can_undo  # the {"v": 0} baseline is still one step further back


def test_labels_follow_entries():
    stack = UndoStack()
    stack.reset({"v": 0})
    stack.push({"v": 1}, "Add Levels")
    stack.push({"v": 2})
    assert stack.labels() == ["Open", "Add Levels", "Edit"]
    assert stack.cursor == 2


def test_label_of_ignored_push_is_dropped():
    stack = UndoStack()
    stack.reset({"v": 0})
    assert stack.push({"v": 0}, "Nope") is False
    assert stack.labels() == ["Open"]


def test_push_after_undo_truncates_future_labels():
    stack = UndoStack()
    stack.reset({"v": 0})
    for i in (1, 2, 3):
        stack.push({"v": i}, f"s{i}")
    stack.undo()
    stack.undo()
    stack.push({"v": 9}, "new")
    assert stack.labels() == ["Open", "s1", "new"]
    assert stack.cursor == 2 and not stack.can_redo


def test_limit_drops_oldest_label_too():
    stack = UndoStack(limit=3)
    stack.reset({"v": 0})
    for i in (1, 2, 3):
        stack.push({"v": i}, f"s{i}")
    assert stack.labels() == ["s1", "s2", "s3"]
    assert stack.cursor == 2


def test_jump_back_n_equals_n_undos():
    a, b = UndoStack(), UndoStack()
    for stack in (a, b):
        stack.reset({"v": 0})
        for i in range(1, 6):
            stack.push({"v": i}, f"s{i}")
    while a.cursor != 2:
        a.undo()
    for _ in range(3):
        b.undo()
    assert a.cursor == b.cursor == 2 and a.peek() == b.peek() == {"v": 2}
    while a.cursor != 5:
        a.redo()
    assert a.peek() == {"v": 5}
