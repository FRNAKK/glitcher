"""Opening and saving: images, presets, projects, autosave, animation and batch export.

A mixin of :class:`ui.main_window.MainWindow` — split out of that file
verbatim (2026-10-04); it reads and writes the window's own state via
``self``.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox, QProgressDialog

from glitcher import (
    document_to_dict,
    load_pipeline,
    pipeline_from_dict,
    pipeline_to_dict,
    pipeline_to_text,
    save_pipeline,
    snapshot_document,
)
from glitcher.animate import has_animatable_seed
from glitcher.canvas import add_layer, Document, Layer
from ui.animate_dialog import AnimateDialog
from ui.batch import BatchResult, DEFAULT_EXTENSION, DEFAULT_SUFFIX
from ui.error_logging import logger
from ui.export_options_dialog import ExportOptionsDialog, default_extension
from glitcher.sample import SAMPLE_NAME
from glitcher.mask import register_painted_mask
from ui import settings
from ui.open_jobs import NEW_DOCUMENT_KINDS, OpenJob, run_open_job
from ui.param_widgets import EmptyPanel
from ui.project_io import save_project
from ui.recent_files import get_recent_files, record_recent_file
from ui.workers import (
    AnimationWorker, BatchWorker, KeepCustomEffectWorker, OpenImageWorker, SaveWorker, ToolOpWorker, running_open_workers,
)
from ui.window.constants import EMPTY_PANEL_TEXT, IMAGE_FILTER


SAVE_FILTER = (
    "PNG (*.png);;JPEG (*.jpg *.jpeg);;WebP (*.webp);;AVIF (*.avif);;"
    "JPEG 2000 (*.jp2);;GIF (*.gif);;ICO (*.ico);;TIFF (*.tif *.tiff)"
)

PRESET_FILTER = "Glitcher preset (*.json)"
PROJECT_FILTER = "Glitcher project (*.glitchproj)"

# Stage 7.3 — autosave/recovery.
AUTOSAVE_PATH = Path.home() / ".image_glitcher" / "autosave.glitchproj"


ANIMATION_FILTER = (
    "Animated GIF (*.gif);;Animated WebP (*.webp);;PNG frame sequence (*.png)"
)



class FileIOMixin:

    # ----------------------------------------------------------------- file IO

    def _on_open(self) -> None:
        if self._recovery_pending() or not self._confirm_discard_document("opening a new image"):
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open image", "", IMAGE_FILTER)
        if path:
            self._load_path(path)

    def _load_path(self, path: str, credit: str | None = None) -> None:
        """File → Open: a brand new document, replacing everything (D26) —
        a single layer, but the current pipeline carries over. Decoding runs
        on a worker (D1); :meth:`_adopt_new_image` finishes on the GUI thread.
        Drag&drop and "Add Layer(s)…" use :meth:`_import_layer` instead,
        which *adds* a (blank-pipeline) layer onto the existing document."""
        self._queue_open("new", path, credit)

    def _open_sample(self) -> None:
        """File → Try an Example: the generated image as a new, path-less document —
        same queue, worker and adoption as a file (D1), so anything that follows an open follows this."""
        if self._recovery_pending() or not self._confirm_discard_document("opening the example"):
            return
        self._queue_open("sample", SAMPLE_NAME)

    def _import_layer(self, path: str, credit: str | None = None) -> None:
        """Add one image as a new (blank-pipeline) layer on top of the
        current document — creates the document if none exists yet. Several
        calls in a row queue up and land in order."""
        self._queue_open("layer", path, credit)

    # ------------------------------------------------------- async opening (D1)
    # One worker at a time. A job that replaces the document (new/project/
    # autosave) abandons the running one and clears the queue; layer imports
    # queue behind. State defaults live here, not in __init__, so the mixin is
    # self-contained; every update reassigns (the queue is a tuple).
    _open_worker = None
    _open_job = None
    _open_queue: tuple = ()
    _open_busy = False  # one busy hold covers the whole run of queued jobs

    def _queue_open(self, kind: str, path: str, credit: str | None = None) -> None:
        if kind in NEW_DOCUMENT_KINDS and self._recovery_pending():
            return
        job = OpenJob(kind, str(path), credit, self._document, settings.get("editing/preview_max_side"))
        if kind in NEW_DOCUMENT_KINDS:
            self._abandon_open()
            self._open_queue = ()
        self._open_queue = self._open_queue + (job,)
        if not self._open_busy:
            self._open_busy = True
            self._set_busy(True)
        self.statusBar().showMessage(f"Opening {Path(job.path).name}…")
        self._start_next_open()

    def _recovery_pending(self) -> bool:
        """The user asked to recover an autosave: a later open must not silently replace it.
        Callers ask this *before* any "save first?" prompt, so a refusal costs nothing."""
        if any(j is not None and j.kind == "autosave" for j in (self._open_job, *self._open_queue)):
            self.statusBar().showMessage("Recovering the autosave — open the file once it has loaded.", 6000)
            return True
        return False

    def _start_next_open(self) -> None:
        if not self._open_queue or self._open_worker is not None:
            return
        if running_open_workers():  # an abandoned decode is still running: never two at once
            QTimer.singleShot(50, self._start_next_open)
            return
        job, self._open_queue = self._open_queue[0], self._open_queue[1:]
        worker = OpenImageWorker(job, run_open_job)
        worker.succeeded.connect(self._on_open_succeeded)
        worker.failed.connect(self._on_open_failed)
        self._open_job, self._open_worker = job, worker
        worker.start()

    def _release_open_busy(self) -> None:
        if self._open_busy and self._open_worker is None and not self._open_queue:
            self._open_busy = False
            self._set_busy(False)

    def _abandon_open(self) -> None:
        """Drop the running job: its result is ignored (Pillow cannot be
        interrupted); the module registry keeps the QThread alive until it ends."""
        worker = self._open_worker
        if worker is None:
            return
        for signal in (worker.succeeded, worker.failed):
            try:
                signal.disconnect()
            except RuntimeError:  # already disconnected
                pass
        self._open_worker = self._open_job = None

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming) — reached after the quit was confirmed
        """Never blocks: nothing queued, nothing adopted; a decode still running
        finishes on its own (registry in ui.workers, bounded wait at app quit)."""
        self._open_queue = ()
        self._abandon_open()
        self._release_open_busy()
        super().closeEvent(event)

    def _finish_open(self, job) -> bool:
        """Common start of both result slots; False for a result that is not the live job's."""
        if job is not self._open_job:
            return False
        self._open_worker = self._open_job = None
        self._release_open_busy()  # only when nothing else is queued: the last adoption sees idle actions
        return True

    def _on_open_failed(self, job, message: str) -> None:
        if not self._finish_open(job):
            return
        title = {"project": "Open project failed", "autosave": "Recovery failed"}.get(job.kind, "Open failed")
        try:
            QMessageBox.critical(self, title, message)
        finally:
            self._start_next_open()
            self._release_open_busy()

    def _on_open_succeeded(self, job, result) -> None:
        """The single point where an opened file reaches the document (GUI thread)."""
        if not self._finish_open(job):
            return
        try:
            if job.kind in NEW_DOCUMENT_KINDS and self._document is not job.document \
                    and not self._confirm_discard_document("opening another file"):
                self.statusBar().showMessage(f"Opening {Path(job.path).name} cancelled.", 6000)  # edited while it loaded
            elif job.kind == "layer":
                self._adopt_imported_layer(job, *result)
            elif job.kind in ("new", "sample"):
                self._adopt_new_image(job, *result)
            else:
                self._adopt_project(job, *result)
        finally:
            self._start_next_open()
            self._release_open_busy()

    @staticmethod
    def _register_masks(masks: dict) -> None:
        """Painted masks enter the global registry here, only for an adopted document."""
        for mask_id, raster in masks.items():
            register_painted_mask(mask_id, raster)

    def _adopt_new_image(self, job, arr, preview, thumb) -> None:
        self._end_live_edit()
        path = job.path
        layer = Layer(source=arr, name=Path(path).stem, pipeline=self._pipeline, credit=job.credit)
        self._layer_sources[layer.id] = arr
        if job.kind == "new":  # the example has no file: Save asks where, no recent entry
            self._layer_paths[layer.id] = Path(path)
        self._document = Document.from_layer(layer)
        self._selected_layer_id = layer.id
        self._project_path = None  # a fresh document: Save Project must ask where
        self._update_title()
        self._saved_document_snapshot = document_to_dict(self._document)
        # The worker already downscaled: make _sync_preview_caches a cache hit.
        self._preview_source, self._thumb_source = preview, thumb
        self._preview_caches_key = (arr, job.max_side)
        self._sync_preview_caches()
        self._preview.reset_view()
        self._refresh_layers_panel()
        self.statusBar().showMessage(
            f"Loaded {Path(path).name}  {arr.shape[1]}×{arr.shape[0]}"
        )
        if job.kind == "new":
            record_recent_file(path)
            self._refresh_recent_files()
        self._reset_history(f"Open {Path(path).name}")
        self._render_preview()

    def _adopt_imported_layer(self, job, arr, _preview, _thumb) -> None:
        self._end_live_edit()
        # The first layer always establishes the canvas at (0, 0); later ones
        # cascade a bit so they don't land perfectly stacked on top of it,
        # invisible and hard to grab with the Move tool until dragged apart.
        existing = len(self._document.layers) if self._document is not None else 0
        offset = (existing * 40) % 200
        layer = Layer(source=arr, name=Path(job.path).stem, x=offset, y=offset, credit=job.credit)
        self._layer_sources[layer.id] = arr
        self._layer_paths[layer.id] = Path(job.path)
        self._document = (
            Document.from_layer(layer) if self._document is None else add_layer(self._document, layer)
        )
        self._select_layer(layer.id)
        self.statusBar().showMessage(
            f"Added layer '{layer.name}'  {arr.shape[1]}×{arr.shape[0]}"
        )
        self._set_history_label("New Layer")
        self._render_preview()

    def _on_save(self) -> None:
        if self._document is None or not self._document.layers:
            QMessageBox.information(self, "No image", "Open an image first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save image", f"glitched{default_extension()}", SAVE_FILTER)
        if not path:
            return
        options_dialog = ExportOptionsDialog(
            Path(path).suffix,
            layer_count=len(self._document.layers),
            metadata_source=self._layer_paths.get(self._document.layers[0].id),  # EXIF opt-in lives on the base photo
            parent=self,
        )
        if options_dialog.exec() != QDialog.Accepted:
            return
        options = options_dialog.options()

        document = snapshot_document(self._document)
        self._set_busy(True)
        dialog = QProgressDialog("Rendering full resolution…", "", 0, len(document.layers), self)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setCancelButton(None)
        self._progress_dialog = dialog

        worker = SaveWorker(document, Path(path), options, self)
        worker.progress.connect(self._on_save_progress)
        worker.succeeded.connect(self._on_save_succeeded)
        worker.failed.connect(self._on_save_failed)
        self._active_worker = worker
        dialog.show()
        worker.start()

    def _on_save_progress(self, index: int, total: int) -> None:
        if self._progress_dialog is not None:
            self._progress_dialog.setLabelText(f"Rendering layer {index}/{total}…")
            self._progress_dialog.setValue(index)

    def _on_save_succeeded(self, dest: Path) -> None:
        self._finish_busy()
        self._toast.notify(f"Exported {dest.name} ·", dest)

    def _on_save_failed(self, message: str) -> None:
        self._finish_busy()
        QMessageBox.critical(self, "Save failed", message)

    def _on_save_preset(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save preset", "preset.json", PRESET_FILTER
        )
        if not path:
            return
        try:
            save_pipeline(self._pipeline, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Save preset failed", str(exc))
            return
        self._preset_name = Path(path).name
        self._saved_snapshot = pipeline_to_dict(self._pipeline)
        self._update_dirty()
        self.statusBar().showMessage(f"Saved preset {Path(path).name}")

    def _on_load_preset(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load preset", "", PRESET_FILTER)
        if not path:
            return
        try:
            pipeline = load_pipeline(path)
        except ValueError as exc:
            QMessageBox.critical(self, "Load preset failed", str(exc))
            return
        self._pipeline = pipeline
        self._selected_index = None
        self._preset_name = Path(path).name
        self._saved_snapshot = pipeline_to_dict(self._pipeline)
        self._update_dirty()
        self._refresh_steps()
        self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
        self.statusBar().showMessage(f"Loaded preset {Path(path).name}")
        self._set_history_label("Load Preset")
        self._schedule_preview()

    def _on_export_recipe_text(self) -> None:
        if not self._pipeline.steps:
            QMessageBox.information(self, "Empty pipeline", "Add at least one effect first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export recipe as text", "recipe.txt", "Text (*.txt)")
        if not path:
            return
        try:
            Path(path).write_text(pipeline_to_text(self._pipeline), encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        self.statusBar().showMessage(f"Exported recipe to {Path(path).name}")

    # ------------------------------------------------------------- projects

    def _on_save_project(self) -> None:
        """File ▸ Save Project (Ctrl+S in the Photoshop keymap): straight to
        the project's file once it has one, otherwise ask like Save As."""
        if self._project_path is not None:
            self._save_project_to(str(self._project_path))
        else:
            self._on_save_project_as()

    def _on_save_project_as(self) -> None:
        if self._document is None or not self._document.layers:
            QMessageBox.information(self, "No image", "Open an image first.")
            return
        suggested = str(self._project_path) if self._project_path is not None else "project.glitchproj"
        path, _ = QFileDialog.getSaveFileName(self, "Save project", suggested, PROJECT_FILTER)
        if path:
            self._save_project_to(path)

    def _save_project_to(self, path: str) -> None:
        if self._document is None or not self._document.layers:
            QMessageBox.information(self, "No image", "Open an image first.")
            return
        try:
            resolved_paths = save_project(self._document, self._layer_paths, path)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Save project failed", str(exc))
            return
        self._layer_paths.update(resolved_paths)
        self._saved_document_snapshot = document_to_dict(self._document)
        # Stage 7.3: an autosave older than this explicit save is no longer
        # "newer work to recover" — remember when this happened so a later
        # session's recovery check can tell the two apart.
        QSettings().setValue("autosave/last_explicit_save_ts", time.time())
        self.statusBar().showMessage(f"Saved project {Path(path).name}")
        self._project_path = Path(path)
        self._update_title()
        record_recent_file(path)
        self._refresh_recent_files()

    # --------------------------------------------------------- autosave (7.3)

    def _autosave_tick(self) -> None:
        if self._document is None or not self._has_unsaved_document_changes():
            return
        if self._autosave_worker is not None:
            return  # a previous autosave is still writing — skip this tick
        AUTOSAVE_PATH.parent.mkdir(parents=True, exist_ok=True)
        document = snapshot_document(self._document)
        layer_paths = dict(self._layer_paths)

        def op():
            return save_project(document, layer_paths, AUTOSAVE_PATH)

        worker = ToolOpWorker(op, self)
        worker.succeeded.connect(self._on_autosave_succeeded)
        worker.failed.connect(self._on_autosave_failed)
        self._autosave_worker = worker
        worker.start()

    def _on_autosave_succeeded(self, _resolved_paths: dict) -> None:
        self._autosave_worker = None
        logger.info("Autosaved to %s", AUTOSAVE_PATH)

    def _on_autosave_failed(self, message: str) -> None:
        self._autosave_worker = None
        logger.warning("Autosave failed: %s", message)

    def _discard_autosave(self) -> None:
        """Called on a clean exit — its *absence* is what tells a later
        session "the app died mid-work" (plan 7.3)."""
        try:
            AUTOSAVE_PATH.unlink(missing_ok=True)
            assets_dir = AUTOSAVE_PATH.parent / f"{AUTOSAVE_PATH.name}.assets"
            if assets_dir.is_dir():
                shutil.rmtree(assets_dir, ignore_errors=True)
        except OSError:
            logger.warning("Could not remove the autosave file on a clean exit", exc_info=True)

    def _offer_autosave_recovery(self) -> None:
        if not AUTOSAVE_PATH.exists():
            return
        last_explicit_ts = QSettings().value("autosave/last_explicit_save_ts", 0.0, type=float)
        if AUTOSAVE_PATH.stat().st_mtime <= last_explicit_ts:
            return  # no newer than the last thing the user explicitly saved
        reply = QMessageBox.question(
            self,
            "Recover unsaved work?",
            "It looks like the app closed without saving last time. Recover the autosaved project?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply != QMessageBox.Yes:
            return
        self._queue_open("autosave", str(AUTOSAVE_PATH))

    def _adopt_autosave(self, document, layer_paths, missing_mask_ids, masks) -> None:
        self._end_live_edit()
        self._register_masks(masks)
        self._document = document
        self._saved_document_snapshot = document_to_dict(Document())  # still needs an explicit save
        self._layer_paths.update(layer_paths)
        for layer in document.layers:
            self._layer_sources[layer.id] = layer.source
        self._selected_layer_id = document.layers[-1].id if document.layers else None
        self._sync_preview_caches()
        self._selected_index = None
        self._refresh_steps()
        self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
        self._refresh_layers_panel()
        self._preview.reset_view()
        if missing_mask_ids:
            self.statusBar().showMessage(
                f"Recovered autosave — {len(missing_mask_ids)} painted mask(s) missing their asset"
            )
        else:
            self.statusBar().showMessage("Recovered autosave — save it somewhere to keep it")
        self._reset_history("Recover Autosave")
        self._render_preview()

    def _on_open_project(self) -> None:
        if self._recovery_pending() or not self._confirm_discard_document("opening another project"):
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open project", "", PROJECT_FILTER)
        if path:
            self._open_project_path(path)

    def _open_recent(self, path: str) -> None:
        """File ▸ Open Recent and the welcome screen's list."""
        if not Path(path).is_file():
            QMessageBox.warning(self, "File not found", f"{path}\n\nwas moved or deleted.")
            self._refresh_recent_files()
            return
        if not self._confirm_discard_document("opening another file"):
            return
        if Path(path).suffix == ".glitchproj":
            self._open_project_path(path)
        else:
            self._load_path(path)

    def _refresh_recent_files(self) -> None:
        self._welcome.set_recent(get_recent_files())

    def _open_project_path(self, path: str) -> None:
        self._queue_open("project", path)

    def _adopt_project(self, job, document, layer_paths, missing_mask_ids, masks) -> None:
        if job.kind == "autosave":
            self._adopt_autosave(document, layer_paths, missing_mask_ids, masks)
            return
        path = job.path
        self._end_live_edit()
        self._register_masks(masks)
        self._document = document
        self._saved_document_snapshot = document_to_dict(document)
        self._layer_paths.update(layer_paths)
        for layer in document.layers:
            self._layer_sources[layer.id] = layer.source
        self._selected_layer_id = document.layers[-1].id if document.layers else None
        self._sync_preview_caches()
        self._selected_index = None
        self._refresh_steps()
        self._replace_param_panel(EmptyPanel(EMPTY_PANEL_TEXT))
        self._refresh_layers_panel()
        self._preview.reset_view()
        if missing_mask_ids:
            # Graceful degradation (plan Stage 5): a shared project without
            # its .assets folder still opens — the painted mask(s) just
            # apply no effect until repainted, never a blocking error.
            self.statusBar().showMessage(
                f"Opened project {Path(path).name} — {len(missing_mask_ids)} painted mask(s) "
                "missing their asset file, applying no effect until repainted"
            )
        else:
            self.statusBar().showMessage(f"Opened project {Path(path).name}")
        self._project_path = Path(path)
        self._update_title()
        record_recent_file(path)
        self._refresh_recent_files()
        self._reset_history(f"Open {Path(path).name}")
        self._render_preview()

    def _on_keep_custom_effect(self) -> None:
        if self._source is None or not self._pipeline.steps:
            QMessageBox.information(
                self, "Nothing to save", "Open an image and add at least one effect first."
            )
            return
        name, ok = QInputDialog.getText(self, "Save as Custom Effect", "Name:")
        name = name.strip()
        if not ok or not name:
            return

        snapshot = pipeline_from_dict(pipeline_to_dict(self._pipeline))
        thumb_source = self._thumb_source if self._thumb_source is not None else self._preview_source

        self._set_busy(True)
        dialog = QProgressDialog("Saving custom effect…", "", 0, 0, self)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setCancelButton(None)
        self._progress_dialog = dialog

        worker = KeepCustomEffectWorker(name, snapshot, thumb_source, self)
        worker.succeeded.connect(self._on_keep_custom_effect_succeeded)
        worker.failed.connect(self._on_keep_custom_effect_failed)
        self._active_worker = worker
        dialog.show()
        worker.start()

    def _on_keep_custom_effect_succeeded(self, definition: object) -> None:
        self._finish_busy()
        self._custom_effects_panel.refresh()
        self._custom_effects_dock.show()  # hidden in the default layout: show where it went
        self._custom_effects_dock.raise_()
        self.statusBar().showMessage(f"Saved custom effect '{definition.label}'")

    def _on_keep_custom_effect_failed(self, message: str) -> None:
        self._finish_busy()
        QMessageBox.critical(self, "Save failed", message)

    def _on_export_animation(self) -> None:
        if self._document is None or not self._document.layers:
            QMessageBox.information(self, "No image", "Open an image first.")
            return
        dialog = AnimateDialog(
            self._pipeline,
            self._selected_layer_id,
            has_seeds=has_animatable_seed(self._document),
            parent=self,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        spec = dialog.spec()
        path, _ = QFileDialog.getSaveFileName(
            self, "Export animation", "animation.gif", ANIMATION_FILTER
        )
        if not path:
            return

        document = snapshot_document(self._document)
        self._set_busy(True)
        progress = QProgressDialog("Rendering frames…", "Cancel", 0, spec.frames, self)
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        self._progress_dialog = progress

        worker = AnimationWorker(document, spec, Path(path), max_side=dialog.max_side(), parent=self)
        worker.progress.connect(self._on_animation_progress)
        worker.succeeded.connect(self._on_animation_succeeded)
        worker.failed.connect(self._on_animation_failed)
        progress.canceled.connect(worker.cancel)
        self._active_worker = worker
        progress.show()
        worker.start()

    def _on_animation_progress(self, frame: int, total: int) -> None:
        if self._progress_dialog is not None:
            self._progress_dialog.setLabelText(f"Rendering frame {frame}/{total}…")
            self._progress_dialog.setValue(frame)

    def _on_animation_succeeded(self, dest: Path) -> None:
        self._finish_busy()
        self._toast.notify(f"Exported animation {dest.name} ·", dest)

    def _on_animation_failed(self, message: str) -> None:
        self._finish_busy()
        QMessageBox.critical(self, "Animation failed", message)

    def _on_batch_export(self) -> None:
        if not self._pipeline.steps:
            QMessageBox.information(self, "Empty pipeline", "Add at least one effect first.")
            return
        files, _ = QFileDialog.getOpenFileNames(self, "Select images", "", IMAGE_FILTER)
        if not files:
            return
        out_dir = QFileDialog.getExistingDirectory(self, "Choose output folder")
        if not out_dir:
            return
        options_dialog = ExportOptionsDialog(parent=self)  # extension=None → format picker (batch mode)
        if options_dialog.exec() != QDialog.Accepted:
            return
        options = options_dialog.options()
        extension = options_dialog.extension() or DEFAULT_EXTENSION
        suffix = options_dialog.suffix() or DEFAULT_SUFFIX

        snapshot = pipeline_from_dict(pipeline_to_dict(self._pipeline))
        self._batch_requested_count = len(files)
        self._set_busy(True)
        dialog = QProgressDialog("Starting batch export…", "Cancel", 0, len(files), self)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumDuration(0)
        self._progress_dialog = dialog

        worker = BatchWorker(
            snapshot, [Path(f) for f in files], Path(out_dir), suffix=suffix, extension=extension, options=options, parent=self
        )
        worker.progress.connect(self._on_batch_progress)
        worker.succeeded.connect(self._on_batch_succeeded)
        worker.failed.connect(self._on_batch_failed)
        dialog.canceled.connect(worker.cancel)
        self._active_worker = worker
        dialog.show()
        worker.start()

    def _on_batch_progress(self, index: int, total: int, name: str) -> None:
        if self._progress_dialog is not None:
            self._progress_dialog.setLabelText(f"Batch {index + 1}/{total}: {name}")
            self._progress_dialog.setValue(index)

    def _on_batch_succeeded(self, result: BatchResult) -> None:
        self._finish_busy()
        cancelled = result.total < self._batch_requested_count
        summary = f"Exported {len(result.succeeded)}/{result.total} image(s)"
        if cancelled:
            skipped = self._batch_requested_count - result.total
            summary += f" (cancelled — {skipped} skipped)"
        if result.failed:
            details = "\n".join(f"• {p.name}: {err}" for p, err in result.failed)
            QMessageBox.warning(self, "Batch finished with errors", f"{summary}\n\n{details}")
        elif result.succeeded:
            self._toast.notify(f"{summary} ·", result.succeeded[0])
        else:
            self.statusBar().showMessage(summary)

    def _on_batch_failed(self, message: str) -> None:
        self._finish_busy()
        QMessageBox.critical(self, "Batch failed", message)

    def _set_busy(self, busy: bool) -> None:
        """``True``/``False`` must pair up, one per operation: a count, so a
        Proof finishing while a Fill still computes keeps everything off."""
        self._busy = max(0, self._busy + (1 if busy else -1))
        busy = self._busy > 0
        self.save_action.setEnabled(not busy)
        self.proof_action.setEnabled(not busy)
        self.batch_action.setEnabled(not busy)
        self.animate_action.setEnabled(not busy)
        self.keep_action.setEnabled(not busy)
        self.load_preset_action.setEnabled(not busy)
        for action in (
            self.duplicate_layer_action,
            self.flip_h_action,
            self.flip_v_action,
            self.merge_down_action,
            self.flatten_action,
        ):
            action.setEnabled(not busy)
        if not busy:
            self._update_layer_actions()  # also "+ Add effect" (needs a layer)
        else:
            self._add_button.setEnabled(False)
            self.add_effect_action.setEnabled(False)
        self._surprise_button.setEnabled(not busy)
        self._reroll_button.setEnabled(not busy)
        self._update_history_actions()  # undo/redo + History panel follow _busy
        if busy:
            self._remove_button.setEnabled(False)
            self._duplicate_button.setEnabled(False)
            self._randomize_button.setEnabled(False)
        else:
            self._update_step_buttons()

    def _finish_busy(self) -> None:
        if self._progress_dialog is not None:
            self._progress_dialog.close()
            self._progress_dialog = None
        self._active_worker = None
        self._set_busy(False)
