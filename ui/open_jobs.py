"""What "open a file" computes off the GUI thread, and how its failures read.

Qt-free: ``run_open_job`` decodes (and downscales the preview caches) so the
GUI-thread adoption is only assignments; ``friendly_open_error`` turns Pillow's
and the project loader's exceptions into one sentence a person can act on.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from glitcher.sample import make_sample_image
from ui.image_io import downscale_for_preview, load_image
from ui.project_io import read_project

IMAGE_KINDS = ("new", "layer", "sample")  # decoded as one image; the others are projects
NEW_DOCUMENT_KINDS = ("new", "sample", "project", "autosave")  # replace the whole document
# Pillow warns above MAX_IMAGE_PIXELS and raises above twice that: made explicit so the
# "too large" message below states the real limit (200 MP = an 800 MB RGBA array).
Image.MAX_IMAGE_PIXELS = 100_000_000
OPEN_LIMIT_MEGAPIXELS = 200
THUMB_MAX_SIDE = 48  # same as ui.window.constants (kept here to stay Qt-free)


@dataclass(frozen=True, eq=False)
class OpenJob:
    """``document`` is the window's document when the job was queued (identity
    only): if it changed by adoption time, replacing it asks again."""

    kind: str  # new | layer | sample (generated, no file) | project | autosave
    path: str
    credit: str | None = None
    document: object = None
    max_side: int = 0  # the preview cap, read on the GUI thread


def run_open_job(job: OpenJob):
    if job.kind in IMAGE_KINDS:
        arr = make_sample_image() if job.kind == "sample" else load_image(job.path)
        return arr, downscale_for_preview(arr, job.max_side), downscale_for_preview(arr, THUMB_MAX_SIDE)
    return read_project(job.path)


def _is_bomb(exc: BaseException | None) -> bool:
    while exc is not None:  # a project wraps its layer image's error
        if isinstance(exc, Image.DecompressionBombError):
            return True
        exc = exc.__cause__
    return False


def friendly_open_error(exc: BaseException, path: str) -> str:
    """One sentence, file names only (never an absolute path)."""
    name = Path(path).name
    if _is_bomb(exc):
        return f"{name} is too large to open safely (over {OPEN_LIMIT_MEGAPIXELS} megapixels)."
    if isinstance(exc, MemoryError):
        return f"Not enough memory to open {name}."
    if isinstance(exc, FileNotFoundError):
        return f"{name} was moved or deleted."
    if isinstance(exc, UnidentifiedImageError):
        return f"{name} is not an image this app can read, or the file is damaged."
    if isinstance(exc, ValueError):
        text = str(exc)
    elif isinstance(exc, OSError):
        text = f"{name} could not be read ({exc.strerror or (exc.args[0] if exc.args else type(exc).__name__)}); the file may be truncated or damaged."
    else:
        text = f"{name} could not be opened: {exc}"
    parent = str(Path(path).parent)
    return text.replace(parent + "/", "").replace(parent + "\\", "")
