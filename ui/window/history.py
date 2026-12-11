"""Undo/redo, dirty tracking and the window title.

A mixin of :class:`ui.main_window.MainWindow` — split out of that file
verbatim (2026-10-04); it reads and writes the window's own state via
``self``.
"""

from __future__ import annotations

import copy
from typing import Any

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from glitcher import __version__, document_from_dict, document_to_dict, pipeline_to_dict
from glitcher.canvas import Document, mark_pixels_changed
from ui.history import PixelPatch
from ui.param_widgets import EmptyPanel
from ui.window.constants import EMPTY_PANEL_TEXT


class HistoryMixin:

    # ------------------------------------------------------------- undo / redo

    def _undo(self) -> None:
        if not self._prepare_history_move() or not self._history.can_undo:
            return
        # The entry being *left* (not the destination) is what decides
        # whether this undo reverses a paint stroke — see PixelPatch's
        # docstring in ui/history.py and D47 in CLAUDE.md for why it has to
        # be this one and not `state` below.
        leaving = self._history.peek()
        state = self._history.undo()
        if isinstance(leaving, PixelPatch):
            self._apply_pixel_patch(leaving, use_before=True)
        else:
            self._restore(state)  # may land on a stroke entry: _restore takes its structure
        self.statusBar().showMessage("Undo")

    def _redo(self) -> None:
        if not self._prepare_history_move() or not self._history.can_redo:
            return
        state = self._history.redo()
        if isinstance(state, PixelPatch):
            self._apply_pixel_patch(state, use_before=False)
        else:
            self._restore(state)
        self.statusBar().showMessage("Redo")

    def _prepare_history_move(self, cancel_is_a_step: bool = True) -> bool:
        """Shared gate of undo, redo and a History panel jump. False = don't
        move the cursor:

        * busy — a worker (Fill computing, Save, merge…) is about to write
          into / read from the document state as it was when it started;
        * mid canvas gesture — the first undo/redo only drops it, as in
          Photoshop (``_end_live_edit``; a jump passes
          ``cancel_is_a_step=False``: drop it, then go on).

        Otherwise a pending edit is recorded first (``_flush_pending_edit``)."""
        if self._busy:
            return False
        if self._end_live_edit() and cancel_is_a_step:
            return False
        self._flush_pending_edit()
        return True

    def _end_live_edit(self) -> bool:
        """Cancel an uncommitted canvas gesture — a Move-tool drag or a Free
        Transform session; True if there was one. Both hold a layer id and
        its old position and would write them over whatever state replaces
        the document under them (undo, a jump, an Open — callers that swap
        the document must call this *before*)."""
        if self._cancel_layer_drag():
            return True
        return self._dragging_layer and self._dispatch_tool_key(Qt.Key_Escape, Qt.NoModifier)

    def _flush_pending_edit(self) -> None:
        """Record a debounced edit (its render hasn't run yet) as its own
        entry now. Undo/redo/jump and a stroke commit all stop the debounce:
        the edit used to be dropped from history — undo then reverted it
        *and* the entry before — and its label stayed pending for whatever
        edit came next."""
        if self._debounce.isActive():
            self._debounce.stop()
            self._capture_history()

    def _apply_pixel_patch(self, patch: PixelPatch, use_before: bool) -> None:
        """Undo/redo of one paint stroke (Stage 4) — mutate the shared array
        back to ``before``/``after`` in place, in the touched bounding box
        only. No document rebuild: a stroke never changes structure, and
        ``self._layer_sources[patch.layer_id]`` is the *same array object*
        ``self._document`` already holds (Layer.source is never replaced by
        painting, only mutated), so writing into it is immediately visible
        without touching ``self._document`` at all."""
        data = patch.before if use_before else patch.after
        source = self._layer_sources.get(patch.layer_id)
        if source is None:
            return
        h, w = data.shape[:2]
        source[patch.y : patch.y + h, patch.x : patch.x + w] = data
        self._layer_pixels_changed(patch.layer_id)
        if not self._jumping_history:  # a jump refreshes once, at the end
            self._sync_preview_caches()
            self._refresh_layers_panel()
        self._restoring = True  # suppress _capture_history — nothing structural changed
        self._render_restored()

    def _layer_pixels_changed(self, layer_id: str) -> None:
        """A paint stroke (or its undo/redo) rewrote this layer's pixels in
        place. Two consequences, both easy to miss:

        * renders cached for the old pixels must not be reused — the stroke
          used to vanish on release whenever the layer had any effect step;
        * the layer no longer matches the image file it was opened from, so
          it must not be saved as a reference to that file — painted strokes
          were silently lost on Save Project / autosave. Forgetting the path
          makes the next save write the current pixels as a sidecar PNG.
        """
        source = self._layer_sources.get(layer_id)
        if source is not None:
            mark_pixels_changed(source)
        self._preview_caches_key = None  # same array, new pixels: _sync_preview_caches must redo them
        self._layer_paths.pop(layer_id, None)

    def _commit_pixel_patch(
        self, layer_id: str, x: int, y: int, before: np.ndarray, after: np.ndarray, label: str = "Paint"
    ) -> None:
        """Called by a paint tool once per stroke (Stage 4), *after* the
        tool has already written ``after`` into the layer's array — this
        only records the patch as one undo entry, it doesn't apply it.
        ``label`` names the entry (tools get theirs bound at press time by
        ``_make_tool_context``); a still-pending debounced edit is recorded
        first, as its own entry under its own ``_set_history_label`` name."""
        self._flush_pending_edit()
        self._history.push(
            PixelPatch(
                layer_id=layer_id, x=x, y=y, before=before, after=after,
                document=copy.deepcopy(document_to_dict(self._document)),  # text_spec is shared
            ),
            label,
        )
        self._layer_pixels_changed(layer_id)
        self._update_dirty()
        self._sync_preview_caches()
        self._refresh_layers_panel()
        # `_render_preview` unconditionally calls `_capture_history`; push's
        # dedup now compares a dict with a stroke entry's `document` and
        # would drop that capture anyway — `_restoring` just skips the
        # serialization (same flag `_restore` uses).
        self._restoring = True
        self._debounce.stop()
        self._render_preview()
        self._restoring = False
        self._update_history_actions()

    def _restore(self, snapshot: dict[str, Any] | PixelPatch) -> None:
        if isinstance(snapshot, PixelPatch):
            # Undo landed on a stroke entry: its pixels are already in place
            # (only leaving a stroke rewrites pixels), its structure isn't.
            # A copy: PixelPatch is never deep-copied by UndoStack.
            snapshot = copy.deepcopy(snapshot.document)
        # `self._layer_sources` accumulates every layer's pixels for the
        # whole session (never pruned on remove — see __init__) precisely so
        # a redo can bring a deleted layer's pixels back here.
        try:
            document = document_from_dict(snapshot, self._layer_sources)
        except ValueError as exc:
            QMessageBox.critical(self, "Restore failed", str(exc))
            return
        self._document = document
        if not any(l.id == self._selected_layer_id for l in document.layers):
            self._selected_layer_id = document.layers[-1].id if document.layers else None
        if self._jumping_history:
            self._jump_restored_structure = True  # the jump refreshes once, at the end
        else:
            self._refresh_after_restore()
        self._restoring = True
        self._render_restored()

    def _refresh_after_restore(self) -> None:
        """Panels and preview caches after the document was swapped by undo/redo/jump."""
        self._sync_preview_caches()
        self._selected_index = None
        self._refresh_steps()
        self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
        self._refresh_layers_panel()

    def _render_restored(self) -> None:
        """Last step of every undo/redo: render (history capture is already
        suppressed by ``_restoring``, which this clears) — unless a History
        panel jump is mid-way, which renders once at the end (D65)."""
        self._debounce.stop()
        self._history_label = None  # a name set for an edit that never got recorded
        if self._jumping_history:
            self._restoring = False
            return  # the jump renders and updates the panel once, at the end
        self._render_preview()
        self._restoring = False
        self._update_history_actions()

    def _jump_to_history(self, index: int) -> None:
        """History panel click: replay undo/redo until the cursor reaches
        ``index`` — PixelPatches are incremental, so there is no shortcut —
        refreshing panels and preview caches and rendering only once, at the
        end (each step only rebuilds the document dict: ~0.1 ms, Fatti #40).
        ponytail: still one document_from_dict per step; a direct restore of
        the target dict plus only the crossed patches would skip those, add
        it if a 50-step jump on a many-layer document ever feels slow."""
        if self._jumping_history or index == self._history.cursor:
            return  # the current row: nothing to do (and a pending edit stays pending)
        # Closes a transform session / records a pending edit first, so the
        # loop below moves the cursor on its first step.
        if not self._prepare_history_move(cancel_is_a_step=False) or not 0 <= index < len(self._history.labels()):
            return  # (a pending edit just recorded drops the redo row clicked)
        self._jumping_history = True
        self._jump_restored_structure = False
        try:
            while self._history.cursor != index:
                before = self._history.cursor
                (self._undo if index < before else self._redo)()
                if self._history.cursor == before:
                    break  # e.g. a restore refused
        finally:
            self._jumping_history = False
            # Even if a step raised: the panels must not show a state the document left. Only
            # strokes crossed = what N undos do: pixels and layer thumbnails, the step stays selected.
            if self._jump_restored_structure:
                self._refresh_after_restore()
            else:
                self._sync_preview_caches()
                self._refresh_layers_panel()
        self._restoring = True
        self._render_restored()
        label = self._history.labels()[self._history.cursor]
        verb = "Jumped to" if self._history.cursor == index else "Stopped at"
        self.statusBar().showMessage(f"{verb} '{label}'")

    def _reset_history(self, label: str) -> None:
        """A document opened from disk replaces the old one wholesale: the old
        document's entries must not stay reachable from the History panel.
        (The opener has already called ``_end_live_edit`` on the old one.)"""
        self._history.reset(document_to_dict(self._document or Document()), label)
        self._history_label = None
        self._update_history_actions()

    def _set_history_label(self, text: str) -> None:
        """Name the next history entry; consumed by the next ``_capture_history``
        (a paint stroke names its own entry, see ``_commit_pixel_patch``) and
        dropped by undo/redo. Call it right before the edit's render is scheduled."""
        self._history_label = text

    def _take_history_label(self, default: str = "Edit") -> str:
        label, self._history_label = self._history_label or default, None
        return label

    def _capture_history(self) -> None:
        self._update_dirty()
        if self._restoring or self._dragging_layer:
            return
        self._history.push(
            document_to_dict(self._document if self._document is not None else Document()),
            self._take_history_label(),
        )
        self._update_history_actions()

    def _update_history_actions(self) -> None:
        idle = not self._busy  # any render mid-busy calls this: don't re-enable
        self.undo_action.setEnabled(idle and self._history.can_undo)
        self.redo_action.setEnabled(idle and self._history.can_redo)
        self._history_panel.setEnabled(idle)
        self._history_panel.set_entries(self._history.labels(), self._history.cursor)

    def _update_dirty(self) -> None:
        current = pipeline_to_dict(self._pipeline)
        if self._saved_snapshot is None:
            self._dirty = bool(self._pipeline.steps)
        else:
            self._dirty = current != self._saved_snapshot
        self._update_title()

    def _update_title(self) -> None:
        title = f"Glitcher v{__version__}"
        if getattr(self, "_project_path", None) is not None:
            title += f" — {self._project_path.name}"
        if self._preset_name:
            title += f" — {self._preset_name}{' *' if self._dirty else ''}"
        self.setWindowTitle(title)

    def _has_unsaved_document_changes(self) -> bool:
        current = document_to_dict(self._document) if self._document is not None else document_to_dict(Document())
        return current != self._saved_document_snapshot

    def _confirm_discard_document(self, verb: str) -> bool:
        """Guard for anything that discards the whole document (File > Open,
        Open Project, Quit) — prompts to save first if there are unsaved
        changes. Returns True once it's safe to proceed with `verb`."""
        if not self._has_unsaved_document_changes():
            return True
        reply = QMessageBox.question(
            self,
            "Unsaved changes",
            f"This document has unsaved changes. Save before {verb}?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if reply == QMessageBox.Cancel:
            return False
        if reply == QMessageBox.Save:
            self._on_save_project()
            if self._has_unsaved_document_changes():
                return False  # save dialog was cancelled
        return True
