"""Background threads for heavy, full-resolution work (save / batch export).

Each worker owns a *private* pipeline snapshot (see ``main_window``'s use of
``pipeline_from_dict(pipeline_to_dict(...))``) so edits made in the GUI thread
while a worker runs can't race with it reading ``step.values``.
"""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image
from PySide6.QtCore import QCoreApplication, QThread, Signal

from glitcher import Pipeline
from glitcher.animate import AnimationSpec, frame_documents
from glitcher.canvas import Document, render_document
from glitcher.custom_effects import add_custom_effect, register_custom_effect

from ui.batch import DEFAULT_EXTENSION, DEFAULT_SUFFIX, BatchResult, export_batch
from ui.error_logging import logger
from ui.export_options import ExportOptions, layer_export_path
from ui.image_io import downscale_for_preview, read_exif, save_animation, save_image
from ui.image_qt import array_to_qimage
from ui.open_jobs import friendly_open_error


class SaveWorker(QThread):
    progress = Signal(int, int)  # layer index (1-based), total layers
    succeeded = Signal(Path)
    failed = Signal(str)

    def __init__(
        self,
        document: Document,
        dest: Path,
        options: ExportOptions = ExportOptions(),
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self._dest = dest
        self._options = options

    def _render_and_save(self, document: Document, dest: Path, exif: bytes | None = None) -> None:
        rendered = render_document(document, scale=1.0, progress=self.progress.emit)
        if self._options.resize_max_side:
            rendered = downscale_for_preview(rendered, self._options.resize_max_side)
        save_image(rendered, dest, quality=self._options.quality, exif=exif)

    def run(self) -> None:
        try:
            source = self._options.metadata_source
            exif = read_exif(source) if source else None  # the base photo's, nobody else's
            self._render_and_save(self._document, self._dest, exif)
            if self._options.export_layers_separately:
                # A second pass, one single-layer Document per layer — not a
                # slice of the composite, so a layer's own effect pipeline is
                # what ends up in the file (matches what "Save" means per
                # layer everywhere else in the app).
                for i, layer in enumerate(self._document.layers, start=1):
                    self._render_and_save(
                        Document.from_layer(layer), layer_export_path(self._dest, i, layer.name), exif if i == 1 else None
                    )
        except Exception as exc:  # noqa: BLE001 — reported via signal, not raised
            logger.exception("SaveWorker failed")
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(self._dest)


class BatchWorker(QThread):
    progress = Signal(int, int, str)
    succeeded = Signal(object)  # BatchResult
    failed = Signal(str)

    def __init__(
        self,
        pipeline: Pipeline,
        sources: Sequence[Path],
        out_dir: Path,
        suffix: str = DEFAULT_SUFFIX,
        extension: str = DEFAULT_EXTENSION,
        options: ExportOptions = ExportOptions(),
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._pipeline = pipeline
        self._sources = sources
        self._out_dir = out_dir
        self._suffix = suffix
        self._extension = extension
        self._options = options
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            result: BatchResult = export_batch(
                self._pipeline,
                self._sources,
                self._out_dir,
                suffix=self._suffix,
                extension=self._extension,
                quality=self._options.quality,
                resize_max_side=self._options.resize_max_side,
                overwrite=self._options.overwrite,
                progress=self.progress.emit,
                cancel_check=lambda: self._cancelled,
            )
        except ValueError as exc:
            logger.exception("BatchWorker failed")
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(result)


class KeepCustomEffectWorker(QThread):
    """Render a thumbnail and save the current pipeline as a custom effect,
    off the GUI thread.
    """

    succeeded = Signal(object)  # CustomEffectDef
    failed = Signal(str)

    def __init__(self, label: str, pipeline: Pipeline, thumb_source: np.ndarray, parent=None) -> None:
        super().__init__(parent)
        self._label = label
        self._pipeline = pipeline
        self._thumb_source = thumb_source

    def run(self) -> None:
        try:
            thumbnail = self._pipeline.apply(self._thumb_source)
            definition = add_custom_effect(self._label, "", self._pipeline, thumbnail=thumbnail)
            register_custom_effect(definition)
        except Exception as exc:  # noqa: BLE001 — reported via signal, not raised
            logger.exception("KeepCustomEffectWorker failed")
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(definition)


class PreviewWorker(QThread):
    """Render the live composited preview + per-step thumbnails off the GUI
    thread.

    Runs on every debounced param change, so unlike the other workers it
    never shows a busy dialog — ``main_window`` coalesces overlapping
    requests instead (see ``_start_preview_render``) rather than blocking
    the UI while this runs.

    Per-step thumbnails belong to whichever layer is selected in the Steps
    panel, not the whole document, so they're rendered from
    ``thumb_pipeline`` (that layer's own pipeline) against a small
    ``thumb_source`` — independent of how many layers the document has.

    ``layer_cache`` (owned by ``main_window`` and passed in fresh each call)
    lets ``render_document`` skip re-transforming layers whose pipeline/
    scale/rotation haven't changed since the last render — see
    ``glitcher.canvas._transform_layer`` for how the cache key is built.
    """

    succeeded = Signal(object, list, dict, object)  # rendered, step thumbs, layer thumbs, clean render|None
    failed = Signal(str)

    def __init__(
        self,
        document: Document,
        scale: float,
        thumb_pipeline: Pipeline | None,
        thumb_source: np.ndarray | None,
        parent=None,
        low_quality: bool = False,
        layer_cache: dict | None = None,
        layer_thumb_max_side: int = 48,
        render_clean: bool = False,
        clean_layer_cache: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self._scale = scale
        self._thumb_pipeline = thumb_pipeline
        self._thumb_source = thumb_source
        self._layer_thumb_max_side = layer_thumb_max_side
        # While a layer is being dragged, the composite re-renders on every
        # debounce tick (D26's Move tool) — the transform+composite cost is
        # ~O(pixels), so compositing at half resolution and upscaling the
        # result back to the normal preview size is ~4x cheaper and doesn't
        # touch `scale` (main_window's drag math divides screen deltas by
        # the same `_preview_scale()` used for the *displayed* pixmap size,
        # which this keeps unchanged — only the internal render is coarser).
        self._low_quality = low_quality
        self._layer_cache = layer_cache
        # Stage 7.4 (Compare): a second, "clean" (no per-layer pipeline)
        # composite, rendered here rather than by a second worker — this one
        # already has the document snapshot in hand. `clean_layer_cache` is
        # a *separate* dict from `layer_cache`: they'd otherwise thrash each
        # other (each layer id only ever holds one cached render, and the
        # real vs. empty pipeline are different cache keys for the same id).
        self._render_clean = render_clean
        self._clean_layer_cache = clean_layer_cache

    def run(self) -> None:
        try:
            if self._low_quality:
                rendered = render_document(self._document, scale=self._scale * 0.5, layer_cache=self._layer_cache)
                target_w = max(1, round(self._document.width * self._scale))
                target_h = max(1, round(self._document.height * self._scale))
                rendered = np.array(
                    Image.fromarray(rendered, mode="RGBA").resize((target_w, target_h), Image.BILINEAR)
                )
            else:
                rendered = render_document(self._document, scale=self._scale, layer_cache=self._layer_cache)
        except Exception as exc:  # noqa: BLE001 — reported via signal, not raised
            self.failed.emit(str(exc))
            return

        clean_rendered = None
        if self._render_clean:
            clean_doc = replace(
                self._document,
                layers=[replace(layer, pipeline=Pipeline()) for layer in self._document.layers],
            )
            try:
                clean_rendered = render_document(clean_doc, scale=self._scale, layer_cache=self._clean_layer_cache)
            except Exception:  # noqa: BLE001 — Compare just doesn't show a clean side this tick
                clean_rendered = None

        thumbnails: list[np.ndarray | None] = []
        if self._thumb_source is not None and self._thumb_pipeline is not None:
            for step in self._thumb_pipeline.steps:
                try:
                    thumbnails.append(step.effect.apply(self._thumb_source, step.values))
                except Exception:  # noqa: BLE001 — leave that step without a thumbnail
                    thumbnails.append(None)

        # Stage 7.2: a thumbnail per layer, for the Layers panel — reuses
        # `_layer_cache` (D36's per-layer render cache, already populated by
        # the render_document call above) instead of re-transforming every
        # layer a second time just to make a small icon out of it.
        layer_thumbnails: dict[str, np.ndarray] = {}
        if self._layer_cache is not None:
            for layer in self._document.layers:
                cached = self._layer_cache.get(layer.id)
                if cached is not None:
                    layer_thumbnails[layer.id] = downscale_for_preview(cached[1], self._layer_thumb_max_side)

        self.succeeded.emit(rendered, thumbnails, layer_thumbnails, clean_rendered)


class SurpriseWorker(QThread):
    """Render several candidate pipelines to QImages off the GUI thread.

    QImage (unlike QPixmap) is safe to build outside the GUI thread; the
    caller converts each to a QPixmap after receiving ``succeeded``.
    """

    succeeded = Signal(list)  # list[tuple[Pipeline, QImage]]
    failed = Signal(str)

    def __init__(self, candidates: list[Pipeline], thumb_source: np.ndarray, parent=None) -> None:
        super().__init__(parent)
        self._candidates = candidates
        self._thumb_source = thumb_source

    def run(self) -> None:
        items = []
        for candidate in self._candidates:
            try:
                rendered = candidate.apply(self._thumb_source)
            except Exception:  # noqa: BLE001 — skip a candidate that errors
                logger.warning("SurpriseWorker: skipped a candidate", exc_info=True)
                continue
            items.append((candidate, array_to_qimage(rendered)))
        if not items:
            logger.error("SurpriseWorker: no candidate rendered successfully")
            self.failed.emit("Could not render any variant.")
            return
        self.succeeded.emit(items)


class DocumentOpWorker(QThread):
    """Run one full-resolution document operation (merge down, flatten) off
    the GUI thread — both re-render every layer's pipeline, so they belong
    on a thread like Save/Batch do, not inline in a menu handler.

    ``op`` is any callable returning ``(Document, Layer)``; the caller passes
    it a snapshotted document (see ``glitcher.serialize.snapshot_document``)
    so live edits can't race with it.
    """

    succeeded = Signal(object, object)  # Document, Layer
    failed = Signal(str)

    def __init__(self, op, parent=None) -> None:
        super().__init__(parent)
        self._op = op

    def run(self) -> None:
        try:
            document, layer = self._op()
        except Exception as exc:  # noqa: BLE001 — reported via signal, not raised
            logger.exception("DocumentOpWorker failed")
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(document, layer)


class ToolOpWorker(QThread):
    """Run one canvas-tool computation off the GUI thread (Stage 4, plan 4.5)
    — Fill's whole-layer fill and flood-fill measured up to ~1.8s on a large
    photo (``img_test/panorama.png``, 18MP), well past the point a tool
    handler may block the GUI thread (vincolo 6).

    ``op`` is any zero-arg callable that only reads a *snapshot* of the
    layer's pixels (never the live, mutable array — that's not thread-safe)
    and returns its result (or ``None`` for "nothing changed"). The caller
    applies the result — writing into the live array, committing the undo
    patch, touching any widget — back on the GUI thread, from the
    ``succeeded`` slot, never here.
    """

    succeeded = Signal(object)  # the op's return value
    failed = Signal(str)

    def __init__(self, op, parent=None) -> None:
        super().__init__(parent)
        self._op = op

    def run(self) -> None:
        try:
            result = self._op()
        except Exception as exc:  # noqa: BLE001 — reported via signal, not raised
            logger.exception("ToolOpWorker failed")
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(result)


class AnimationWorker(QThread):
    """Render an animation frame by frame and write it out, off the GUI thread.

    Frames render at ``max_side`` rather than full resolution: an animation is
    a lot of frames, and a GIF/WebP nobody can upload is no use — this also
    matches what the on-screen preview showed while the loop was set up.
    """

    progress = Signal(int, int)  # frame (1-based), total
    succeeded = Signal(Path)
    failed = Signal(str)

    def __init__(
        self,
        document: Document,
        spec: AnimationSpec,
        dest: Path,
        max_side: int = 720,
        quality: int | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self._spec = spec
        self._dest = dest
        self._max_side = max_side
        self._quality = quality
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            documents = frame_documents(self._document, self._spec)
            longest = max(self._document.width, self._document.height) or 1
            scale = min(1.0, self._max_side / longest)
            # Layers the animation doesn't touch are identical in every frame,
            # so the per-layer render cache turns them into one render total.
            cache: dict = {}
            frames = []
            for i, document in enumerate(documents, start=1):
                if self._cancelled:
                    break
                self.progress.emit(i, len(documents))
                frames.append(render_document(document, scale=scale, layer_cache=cache))
            if not frames:
                self.failed.emit("Animation cancelled before the first frame.")
                return
            written = save_animation(frames, self._dest, fps=self._spec.fps, quality=self._quality)
        except Exception as exc:  # noqa: BLE001 — reported via signal, not raised
            logger.exception("AnimationWorker failed")
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(written)


# A QThread must never be destroyed while it runs (Qt aborts the process). Open workers
# are parentless and live here, process-wide, from start() until they have finished — an
# abandoned decode, a closed window or a quitting app cannot release the last reference.
_LIVE_OPEN_WORKERS: set = set()
_QUIT_HOOKED = False
QUIT_WAIT_MS = 10_000  # ponytail: past this the app exits with the thread still running; no way to stop Pillow mid-decode


def running_open_workers() -> list:
    """Prune the finished ones (GUI thread only) and return those still running."""
    for worker in [w for w in _LIVE_OPEN_WORKERS if w.isFinished()]:
        _LIVE_OPEN_WORKERS.discard(worker)
    return list(_LIVE_OPEN_WORKERS)


def wait_open_workers(total_ms: int = QUIT_WAIT_MS) -> None:
    """At quit: give the decodes a bounded time to end, then leave them referenced."""
    end = time.monotonic() + total_ms / 1000
    for worker in list(_LIVE_OPEN_WORKERS):
        worker.wait(max(1, int((end - time.monotonic()) * 1000)))
    running_open_workers()


class OpenImageWorker(QThread):
    """Decode one file (image, project or autosave) off the GUI thread.

    ``run_job(job)`` is injected so a test can make it slow. Both signals carry
    the ``job`` so the window can ignore a result whose job it already
    abandoned (a queued signal survives a ``disconnect``). Nothing here touches
    a QPixmap, a widget or a global registry: the window adopts the result in
    its slot.
    """

    succeeded = Signal(object, object)  # job, run_job's result
    failed = Signal(object, str)  # job, a message fit for the user

    def __init__(self, job, run_job) -> None:
        super().__init__(None)
        self._job = job
        self._run_job = run_job

    def start(self, *args) -> None:  # noqa: D102
        global _QUIT_HOOKED
        _LIVE_OPEN_WORKERS.add(self)
        if not _QUIT_HOOKED and QCoreApplication.instance() is not None:
            QCoreApplication.instance().aboutToQuit.connect(wait_open_workers)
            _QUIT_HOOKED = True
        super().start(*args)

    def run(self) -> None:
        try:
            result = self._run_job(self._job)
        except Exception as exc:  # noqa: BLE001 — reported via signal, not raised
            logger.exception("OpenImageWorker failed")
            self.failed.emit(self._job, friendly_open_error(exc, self._job.path))
            return
        self.succeeded.emit(self._job, result)
