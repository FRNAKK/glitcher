"""Live preview rendering, Compare/Proof, zoom, keyboard and drag & drop.

A mixin of :class:`ui.main_window.MainWindow` — split out of that file
verbatim (2026-10-04); it reads and writes the window's own state via
``self``.
"""

from __future__ import annotations

from math import ceil
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

from glitcher import snapshot_document
from glitcher.canvas import find_layer, render_document
from ui.layers_panel import LAYER_THUMB_SIZE, thumb_icon
from ui.workers import PreviewWorker, ToolOpWorker
from ui.image_io import IMAGE_EXTENSIONS
from ui.window.constants import THUMB_ICON_SIZE


IMAGE_EXTS = IMAGE_EXTENSIONS


# Stage 7.5 — biggest full-resolution crop a proof will put on screen.
PROOF_MAX_SIDE = 4096



class PreviewMixin:

    # ----------------------------------------------------------------- preview

    # ------------------------------------------------- compare / proof (7.4, 7.5)

    def _on_compare_toggled(self, checked: bool) -> None:
        if not checked:
            self._preview.set_compare_image(None)
            self.statusBar().showMessage("Compare off")
        else:
            if self.proof_action.isChecked():
                self.proof_action.setChecked(False)  # a proof is a still frame; comparing it isn't
            self.statusBar().showMessage("Compare on — drag the divider on the canvas")
        self._render_preview()  # the clean side is only rendered while Compare is on

    def _on_proof_toggled(self, checked: bool) -> None:
        if not checked:
            self._preview.set_proof_mode(False)
            self._render_preview()
            self.statusBar().showMessage("Back to the live preview")
            return
        if self._document is None or self._preview_source is None:
            self.proof_action.setChecked(False)
            QMessageBox.information(self, "Nothing to proof", "Open an image first.")
            return
        if self.compare_action.isChecked():
            self.compare_action.setChecked(False)
        self._start_proof_render()

    def _proof_region(self) -> tuple[int, int, int, int]:
        """The visible area in document pixels, clamped to the canvas and
        capped — zoomed all the way out, "the visible area" is the whole
        image, and a full-resolution pixmap of a 24MP document helps nobody
        judge detail."""
        scale = self._preview_scale()
        visible = self._preview.visible_scene_rect()
        cx = (visible.center().x()) / scale
        cy = (visible.center().y()) / scale
        half_w = min(visible.width() / scale, PROOF_MAX_SIDE) / 2
        half_h = min(visible.height() / scale, PROOF_MAX_SIDE) / 2
        x0 = max(0, int(cx - half_w))
        y0 = max(0, int(cy - half_h))
        x1 = min(self._document.width, int(cx + half_w))
        y1 = min(self._document.height, int(cy + half_h))
        return x0, y0, max(x0 + 1, x1), max(y0 + 1, y1)

    def _start_proof_render(self) -> None:
        """Render the whole document at 1:1 on a worker, then show the
        visible crop of it. Deliberately *not* a cropped render: a
        non-local effect (pixel_sort sorts whole rows, seam_slice picks
        rows by global gradient) gives a different answer when it only sees
        a crop — which would make the proof lie about the very thing it
        exists to show."""
        x0, y0, x1, y1 = self._proof_region()
        document = snapshot_document(self._document)
        self._set_busy(True)
        dialog = QProgressDialog("Rendering at full resolution…", "", 0, len(document.layers), self)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setCancelButton(None)
        self._progress_dialog = dialog

        worker = ToolOpWorker(lambda: render_document(document, scale=1.0)[y0:y1, x0:x1], self)
        worker.succeeded.connect(lambda crop: self._on_proof_rendered(crop, x1 - x0, y1 - y0))
        worker.failed.connect(self._on_proof_failed)
        self._proof_worker = worker
        self._active_worker = worker
        dialog.show()
        worker.start()

    def _on_proof_rendered(self, crop: np.ndarray, width: int, height: int) -> None:
        self._proof_worker = None
        self._finish_busy()
        self._preview.set_proof_mode(True)
        self._preview.set_image(crop)
        self._preview.reset_view()
        self.statusBar().showMessage(
            f"Proof at 100% — {width}×{height} px of the export. Press Proof again for the live preview."
        )

    def _on_proof_failed(self, message: str) -> None:
        self._proof_worker = None
        self._finish_busy()
        self.proof_action.setChecked(False)
        QMessageBox.critical(self, "Proof failed", message)

    def _schedule_preview(self) -> None:
        if self.proof_action.isChecked():
            # "until you touch something" (plan 7.5): any edit drops the
            # frozen full-res still and goes back to the live preview.
            self.proof_action.setChecked(False)
            return
        self._debounce.start()

    def _render_preview(self) -> None:
        self._capture_history()
        if self._preview_source is None:
            # Nothing left to render (e.g. the last layer was just removed)
            # — don't chain into another render even if one was pending.
            self._preview_render_pending = False
            self._preview.set_image(None)
            return
        self._start_preview_render()

    def _start_preview_render(self) -> None:
        # Compositing every layer's pipeline (and re-applying the selected
        # layer's steps for their thumbnails) can take a couple hundred ms
        # with several effects/layers stacked — enough to stall menu/click
        # handling if run on the GUI thread. Render off-thread; a snapshot
        # avoids racing edits made to a layer's pipeline while this renders
        # (same pattern as SaveWorker).
        if self._document is None:
            return
        if self._preview_worker is not None:
            self._preview_render_pending = True
            return
        self._preview_render_pending = False
        # `setOverrideCursor` pushes onto a stack — push exactly once per
        # render *chain* (this call can re-enter itself via
        # _on_preview_rendered/_on_preview_failed below whenever edits pile
        # up faster than a slow effect renders), not once per link in the
        # chain, or restoreOverrideCursor()'s single pop at the end leaves
        # the cursor stuck busy.
        if not self._preview_chain_active:
            self._preview_chain_active = True
            self.statusBar().showMessage("Rendering…")
            QApplication.setOverrideCursor(Qt.BusyCursor)
            self._preview.set_busy(True)
        document = snapshot_document(self._document)
        thumb_pipeline = (
            find_layer(document, self._selected_layer_id).pipeline
            if self._selected_layer_id is not None
            else None
        )
        worker = PreviewWorker(
            document,
            self._preview_scale(),
            thumb_pipeline,
            self._thumb_source,
            self,
            low_quality=self._dragging_layer,
            layer_cache=self._layer_render_cache,
            layer_thumb_max_side=ceil(LAYER_THUMB_SIZE * self._thumb_dpr()),
            render_clean=self.compare_action.isChecked() or self._preview.holding_clean,
            clean_layer_cache=self._clean_layer_render_cache,
        )
        worker.succeeded.connect(self._on_preview_rendered)
        worker.failed.connect(self._on_preview_failed)
        self._preview_worker = worker
        worker.start()

    def _end_preview_chain_if_done(self) -> bool:
        """Returns True and pops the busy cursor once the chain has
        genuinely settled (no pending re-render); otherwise starts the next
        link and returns False."""
        if self._preview_render_pending:
            self._start_preview_render()
            return False
        if self._preview_chain_active:
            self._preview_chain_active = False
            QApplication.restoreOverrideCursor()
            self._preview.set_busy(False)
        return True

    def _on_preview_rendered(
        self, out: np.ndarray, thumbnails: list, layer_thumbnails: dict, clean: np.ndarray | None
    ) -> None:
        self._preview_worker = None
        if self._preview_source is not None:
            compare_on = self.compare_action.isChecked()
            self._preview.set_compare_image(clean if compare_on else None)
            if self._preview.holding_clean and not compare_on:
                self._preview.set_clean_image(clean)
            # Still something to show — a stale result finishing after the
            # image/last layer was removed mid-render must not flash back in.
            self._preview.set_image(out)
            self._last_rendered_array = out  # for the Picker tool (Stage 4)
            # QListWidgetItem.setIcon() emits itemChanged same as a checkbox
            # toggle would — without blocking signals here, every render's
            # thumbnail refresh re-triggers _on_item_check -> _schedule_preview(),
            # which schedules the *next* render, forever, with zero user input.
            self._step_list.blockSignals(True)
            for i in range(self._step_list.count()):
                item = self._step_list.item(i)
                thumb = thumbnails[i] if i < len(thumbnails) else None
                item.setIcon(thumb_icon(thumb, THUMB_ICON_SIZE) if thumb is not None else QIcon())
            self._step_list.blockSignals(False)
            # Stage 7.2 — never rendered on the GUI thread (vincolo 6): these
            # came from PreviewWorker, reusing the per-layer render cache.
            # update_thumbnails (not _refresh_layers_panel) so a render tick
            # never pays for rebuilding the whole list.
            self._layer_thumbnails.update(layer_thumbnails)
            self._layers_panel.update_thumbnails(self._layer_thumbnails)
        if not self._end_preview_chain_if_done():
            return
        steps = sum(1 for s in self._pipeline.steps if s.enabled)
        self.statusBar().showMessage(f"Preview rendered · {steps} {'effect' if steps == 1 else 'effects'} active")

    def _on_preview_failed(self, message: str) -> None:
        self._preview_worker = None
        if not self._end_preview_chain_if_done():
            return
        self.statusBar().showMessage(f"Effect error: {message}")

    def _on_zoom_changed(self, percent: int) -> None:
        self._zoom_percent_label.setText(f"{percent}%")
        clamped = max(self._zoom_slider.minimum(), min(self._zoom_slider.maximum(), percent))
        self._zoom_slider.blockSignals(True)
        self._zoom_slider.setValue(clamped)
        self._zoom_slider.blockSignals(False)

    def _on_zoom_slider_changed(self, value: int) -> None:
        self._preview.zoom_to(value / 100.0)

    # --------------------------------------------------------------- shortcuts

    def _on_hold_clean_started(self) -> None:
        """The canvas began showing the clean render (key held): render it once
        if Compare is not already holding it. The key handling itself lives in
        ``PreviewLabel`` (an app-level filter, so a focused list or combo
        cannot swallow the key)."""
        if self._document is None or self._preview_source is None:
            return
        if not self._preview.has_clean_image:
            self._start_preview_render()

    # ------------------------------------------------------------ drag & drop

    @staticmethod
    def _image_paths_from_mime(mime: Any) -> list[str]:
        if not mime.hasUrls():
            return []
        paths = []
        for url in mime.urls():
            local = url.toLocalFile()
            if local and Path(local).suffix.lower() in IMAGE_EXTS:
                paths.append(local)
        return paths

    def dragEnterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._image_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._image_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        # Unlike File → Open (a deliberate "replace everything"), a drop
        # always *adds* layer(s) on top of whatever document is already
        # open — one file or several, same as "Add Layer(s)…".
        paths = self._image_paths_from_mime(event.mimeData())
        if not paths:
            return
        for path in paths:
            self._import_layer(path)
        event.acceptProposedAction()
