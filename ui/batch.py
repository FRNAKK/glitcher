"""Apply a pipeline to many image files at full resolution (batch export).

Pure processing logic with no Qt dependency, so it can be unit-tested and, if
needed, driven from a script. The GUI wires a file/folder picker and a status
callback on top of :func:`export_batch`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

from glitcher.pipeline import Pipeline

from ui.image_io import downscale_for_preview, load_image, save_image

DEFAULT_SUFFIX = "_glitched"
DEFAULT_EXTENSION = ".png"

# progress(index, total, filename) — called before each file is processed.
ProgressFn = Callable[[int, int, str], None]
# cancel_check() — polled before each file; a true return stops the run early.
CancelCheckFn = Callable[[], bool]


@dataclass
class BatchResult:
    """Outcome of a batch run; failures are collected, never raised mid-run."""

    succeeded: list[Path] = field(default_factory=list)
    failed: list[tuple[Path, str]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.succeeded) + len(self.failed)


def _normalize_extension(extension: str) -> str:
    ext = extension.strip().lower()
    if not ext.startswith("."):
        ext = "." + ext
    return ext


def output_path(source: Path, out_dir: Path, suffix: str, extension: str) -> Path:
    """Build the destination path for one source file."""
    return out_dir / f"{source.stem}{suffix}{extension}"


def unique_output_path(dest: str | Path) -> Path:
    """``dest`` if free, else ``name_1.ext``, ``name_2.ext``... (first free).

    Only a hint (check-then-use): writers should call :func:`reserve_output_path`.
    ``lexists`` so a dangling symlink counts as taken and is never written through.
    """
    dest = Path(dest)
    n = 0
    candidate = dest
    while os.path.lexists(candidate):
        n += 1
        candidate = dest.with_name(f"{dest.stem}_{n}{dest.suffix}")
    return candidate


def reserve_output_path(dest: str | Path) -> Path:
    """Like :func:`unique_output_path` but atomic: the returned (empty) file was
    created with ``O_EXCL``, so no concurrent run can claim it and a symlink is
    never followed."""
    dest = Path(dest)
    n = 0
    while True:
        candidate = dest if n == 0 else dest.with_name(f"{dest.stem}_{n}{dest.suffix}")
        try:
            os.close(os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
            return candidate
        except FileExistsError:
            n += 1


def claim_output_path(
    dest: str | Path,
    *,
    source: str | Path | None = None,
    overwrite: bool = False,
    claimed: set[Path] | None = None,
) -> tuple[Path, bool]:
    """Pick where to write. Returns ``(path, reserved)``; ``reserved`` means an
    empty placeholder was created (remove it if the write fails).

    Without ``overwrite`` the path is reserved atomically. With it, the path is
    used as is — except that the source file itself is refused (``ValueError``)
    and a path already written in this run (``claimed``) is uniquified anyway.
    """
    dest = Path(dest)
    claimed = claimed if claimed is not None else set()
    real = Path(os.path.realpath(dest))
    if overwrite and real not in claimed:
        if source is not None and real == Path(os.path.realpath(source)):
            raise ValueError(f"refusing to overwrite the source image {source}")
        claimed.add(real)
        return dest, False
    path = reserve_output_path(dest)
    claimed.add(Path(os.path.realpath(path)))
    return path, True


def validate_output_args(suffix: str, ext: str, quality: int | None, max_side: int | None) -> None:
    # suffix/extension end up inside a filename: no separators, no "..".
    for label, text in (("suffix", suffix), ("extension", ext)):
        if any(c in text for c in "/\\\0") or ".." in text:
            raise ValueError(f"invalid {label} {text!r}: must not contain path separators or '..'")
    if quality is not None and not 1 <= quality <= 100:
        raise ValueError(f"quality must be between 1 and 100, got {quality}")
    if max_side is not None and max_side < 1:
        raise ValueError(f"max side must be at least 1, got {max_side}")


def export_batch(
    pipeline: Pipeline,
    sources: Sequence[str | Path],
    out_dir: str | Path,
    *,
    suffix: str = DEFAULT_SUFFIX,
    extension: str = DEFAULT_EXTENSION,
    quality: int | None = None,
    resize_max_side: int | None = None,
    overwrite: bool = False,
    progress: ProgressFn | None = None,
    cancel_check: CancelCheckFn | None = None,
) -> BatchResult:
    """Apply ``pipeline`` to each source image and write results to ``out_dir``.

    ``quality`` (JPEG/WebP only) and ``resize_max_side`` (downscale the
    longest side before saving, if smaller than the source) are forwarded to
    every file — see :func:`ui.image_io.save_image`/``downscale_for_preview``.

    Existing files are never replaced unless ``overwrite`` is true: a taken
    name gets a ``_1``/``_2`` suffix (:func:`unique_output_path`).

    Per-file errors are captured in :class:`BatchResult.failed` so one bad file
    does not abort the whole run. Raises ``ValueError`` only for invalid
    arguments (no sources, unwritable output directory). If ``cancel_check``
    starts returning true, the run stops before its next file — files already
    processed stay in ``succeeded``/``failed``; the rest are simply omitted.
    """
    source_paths = [Path(s) for s in sources]
    if not source_paths:
        raise ValueError("no source files given")

    out = Path(out_dir)
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ValueError(f"cannot create output directory '{out}': {exc}") from exc

    ext = _normalize_extension(extension)
    validate_output_args(suffix, ext, quality, resize_max_side)
    result = BatchResult()
    claimed: set[Path] = set()
    total = len(source_paths)

    for index, src in enumerate(source_paths):
        if cancel_check is not None and cancel_check():
            break
        if progress is not None:
            progress(index, total, src.name)
        dest = output_path(src, out, suffix, ext)
        reserved = False
        try:
            dest, reserved = claim_output_path(dest, source=src, overwrite=overwrite, claimed=claimed)
            arr = load_image(src)
            rendered = pipeline.apply(arr)
            if resize_max_side:
                rendered = downscale_for_preview(rendered, resize_max_side)
            save_image(rendered, dest, quality=quality)
            result.succeeded.append(dest)
        except Exception as exc:  # noqa: BLE001 — record, continue with next file
            if reserved:
                dest.unlink(missing_ok=True)  # don't leave an empty placeholder behind
            result.failed.append((src, str(exc)))

    return result
