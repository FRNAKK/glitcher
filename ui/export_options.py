"""Export options shared by Save Image As… and Batch Export — no Qt
dependency, so the path-building logic is unit-testable (mirrors
``ui/batch.py``'s split between pure logic and Qt wiring)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ExportOptions:
    quality: int | None = None  # JPEG/WebP only; None = format's own default
    resize_max_side: int | None = None  # None/0 = full resolution
    export_layers_separately: bool = False  # Save Image As… only, ignored by batch
    overwrite: bool = False  # batch only: replace existing files instead of adding _1, _2…
    metadata_source: Path | None = None  # Save Image As… only: copy this file's EXIF (opt-in)


def layer_export_path(dest: Path, index: int, layer_name: str) -> Path:
    """Destination for one layer's separately-exported image, alongside the
    main composite at ``dest`` — same format/extension, named
    ``<stem>_layer<index>_<safe layer name><suffix>``."""
    safe = re.sub(r"[^\w\-]+", "_", layer_name).strip("_") or f"layer{index}"
    suffix = dest.suffix or ".png"
    return dest.with_name(f"{dest.stem}_layer{index}_{safe}{suffix}")
