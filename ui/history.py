"""Bounded undo/redo history of pipeline snapshots.

Each snapshot is either a plain JSON-friendly dict (see
:mod:`glitcher.serialize`) or, since Stage 4 of the pro-UI-tools plan, a
:class:`PixelPatch` recording one paint-tool stroke — so the stack stays
decoupled from Qt and from live effect instances. The model is a linear
timeline with a cursor:

* :meth:`reset` seeds the timeline with a baseline state.
* :meth:`push` records a new state, discarding any redo tail.
* :meth:`undo` / :meth:`redo` move the cursor and return the state to apply.
* :meth:`peek` reads the entry at the current cursor without moving it.

Snapshots are never mutated; callers pass in copies and get the stored object
back to rebuild from.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

import numpy as np

DEFAULT_LIMIT = 50


@dataclass(eq=False)
class PixelPatch:
    """One paint-tool commit (a brush stroke or a fill) — the rectangular
    region of one layer's pixels touched, before and after.

    ``eq=False`` for the same reason ``glitcher.canvas.Layer`` is
    (vincolo 8/D8 in CLAUDE.md): a numpy array in an auto-generated
    ``__eq__`` raises "truth value of an array is ambiguous". Falling back
    to identity comparison is also exactly what :meth:`UndoStack.push`'s
    dedup check needs — two distinct strokes are never "equal" just because
    they happen to touch the same pixels.

    ``before``/``after`` are only the touched bounding box, not the whole
    layer — a full-resolution copy per stroke would cost tens of MB each on
    a large image.

    ``document`` is the document's structure (``document_to_dict``) at the
    moment of the stroke: undo can *land* on a stroke entry from a later
    structural one, and then has to restore this — the patch's pixels are
    already in place, but the steps/layers must go back to how they were.
    """

    layer_id: str
    x: int
    y: int
    before: np.ndarray
    after: np.ndarray
    document: dict[str, Any] | None = None

    def __deepcopy__(self, memo: dict) -> "PixelPatch":
        return self  # immutable by contract — UndoStack never needs an actual copy


class UndoStack:
    def __init__(self, limit: int = DEFAULT_LIMIT) -> None:
        if limit < 1:
            raise ValueError("history limit must be >= 1")
        self._limit = limit
        self._states: list[Any] = []
        self._labels: list[str] = []
        self._cursor = -1

    def reset(self, state: Any, label: str = "Open") -> None:
        """Start a fresh timeline whose only entry is ``state``."""
        self._states = [copy.deepcopy(state)]
        self._labels = [label]
        self._cursor = 0

    def labels(self) -> list[str]:
        """One label per entry, oldest first (the history panel's rows)."""
        return list(self._labels)

    @property
    def cursor(self) -> int:
        return self._cursor

    def push(self, state: Any, label: str = "Edit") -> bool:
        """Record ``state`` as the new present, dropping any redo history.

        No-op when ``state`` equals the current entry (for a stroke entry:
        its ``document``), so repeated identical
        commits (e.g. a slider settling on the same value) don't pile up.
        Returns whether an entry was actually recorded.
        """
        if self._cursor >= 0 and state == self._comparable(self._states[self._cursor], state):
            return False
        del self._states[self._cursor + 1 :]
        del self._labels[self._cursor + 1 :]
        self._states.append(copy.deepcopy(state))
        self._labels.append(label)
        if len(self._states) > self._limit:
            self._states.pop(0)
            self._labels.pop(0)
        self._cursor = len(self._states) - 1
        return True

    @staticmethod
    def _comparable(current: Any, state: Any) -> Any:
        """A stroke entry stands for its document structure when the new
        state is a structure: an unchanged document right after a stroke
        (Compare toggled, a no-op Free Transform…) isn't a new entry."""
        if isinstance(current, PixelPatch) and not isinstance(state, PixelPatch):
            return current.document
        return current

    def peek(self) -> Any:
        """The entry at the current cursor position, without moving —
        callers use this *before* calling :meth:`undo` to see what they're
        about to leave (needed to undo a :class:`PixelPatch` in the right
        direction; see ``ui/main_window.py:_undo``)."""
        return self._states[self._cursor]

    @property
    def can_undo(self) -> bool:
        return self._cursor > 0

    @property
    def can_redo(self) -> bool:
        return 0 <= self._cursor < len(self._states) - 1

    def undo(self) -> Any:
        """Move back one step and return the state to restore."""
        if not self.can_undo:
            raise IndexError("nothing to undo")
        self._cursor -= 1
        return copy.deepcopy(self._states[self._cursor])

    def redo(self) -> Any:
        """Move forward one step and return the state to restore."""
        if not self.can_redo:
            raise IndexError("nothing to redo")
        self._cursor += 1
        return copy.deepcopy(self._states[self._cursor])
