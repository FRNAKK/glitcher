"""Save/open a whole layered Document as a portable ``.glitchproj`` project.

Layers with a known source file on disk are referenced by that path, not
embedded (D26/HANDOFF.md Phase 6) — small and text-diffable, at the cost of
breaking if a referenced image moves. Layers with *no* source file — created
in-session by Merge Down/Flatten (D40) or a paint tool (Stage 4) — have their
pixels written as a sidecar PNG next to the project file, in
``<project name>.assets/<layer id>.png``, referenced by a path relative to
the project file so the pair stays movable together (Stage 0.1). A painted
mask's raster (Stage 5) is saved the same way, as
``<project name>.assets/mask_<mask_id>.png`` — grayscale, not referenced
from the JSON at all (only the ``mask_id`` is, inside the step's mask dict,
via document_to_dict/glitcher/serialize.py), registered back into
``glitcher.mask``'s in-memory registry on load. The document/layer schema
itself is entirely ``document_to_dict``/``document_from_dict``
(glitcher/serialize.py); this module only adds the path round-trip on top.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from glitcher import document_from_dict, document_to_dict
from glitcher.canvas import Document
from glitcher.mask import get_painted_mask, register_painted_mask

from ui.image_io import load_image


def _painted_mask_ids(document: Document) -> list[str]:
    """Every distinct painted-mask id referenced by any layer's pipeline,
    in a stable order (first appearance) — used by both save and load."""
    ids: list[str] = []
    for layer in document.layers:
        for step in layer.pipeline.steps:
            if step.mask.get("shape") == "painted":
                mask_id = step.mask.get("mask_id")
                if mask_id and mask_id not in ids:
                    ids.append(mask_id)
    return ids


def save_project(
    document: Document, layer_paths: dict[str, Path], dest: str | Path
) -> dict[str, Path]:
    """Write ``document`` as a ``.glitchproj`` file at ``dest``.

    Returns the (possibly extended) ``layer_paths`` mapping — every layer that
    had no known source file gets one written to it now, as a sidecar PNG; the
    caller (``MainWindow._on_save_project``) should merge this back into its
    own bookkeeping dict so a later save recognizes those layers as already
    referenced.
    """
    dest = Path(dest)
    assets_dir = dest.parent / f"{dest.name}.assets"
    resolved_paths = dict(layer_paths)

    payload = document_to_dict(document)
    for layer_data, layer in zip(payload["layers"], document.layers):
        path = resolved_paths.get(layer.id)
        if path is None:
            assets_dir.mkdir(parents=True, exist_ok=True)
            sidecar = assets_dir / f"{layer.id}.png"
            Image.fromarray(layer.source, mode="RGBA").save(sidecar)
            path = sidecar
            resolved_paths[layer.id] = path
            layer_data["path"] = str(Path(sidecar.parent.name) / sidecar.name)
        else:
            # Absolute, always: a *relative* source path would be resolved
            # against the project file's own folder on load (that's what a
            # sidecar path means, just above), so a project saved anywhere
            # other than the working directory would look for the image in
            # the wrong place. Found by the Stage 7.3 autosave check, which
            # writes its project to ~/.image_glitcher/ — far from any CWD.
            path = Path(path).resolve()
            resolved_paths[layer.id] = path
            layer_data["path"] = str(path)

    for mask_id in _painted_mask_ids(document):
        raster = get_painted_mask(mask_id)
        if raster is None:
            continue  # painted but never actually registered — nothing to save
        assets_dir.mkdir(parents=True, exist_ok=True)
        arr = raster[..., 0] if raster.ndim == 3 else raster
        Image.fromarray(arr.astype(np.uint8), mode="L").save(assets_dir / f"mask_{mask_id}.png")

    dest.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return resolved_paths


def load_project(path: str | Path) -> tuple[Document, dict[str, Path], list[str]]:
    """``read_project`` plus registering the painted masks (the global registry)."""
    document, layer_paths, missing, masks = read_project(path)
    for mask_id, raster in masks.items():
        register_painted_mask(mask_id, raster)
    return document, layer_paths, missing


def read_project(path: str | Path) -> tuple[Document, dict[str, Path], list[str], dict[str, np.ndarray]]:
    """Pure read, safe on a worker thread: touches no global state. The fourth
    value is the painted masks found next to the project, for the caller to
    ``register_painted_mask`` when (and only if) it adopts the document.

    Returns the rebuilt Document, each layer's source path (for
    ``MainWindow._layer_paths``, so a later Save Project can round-trip it
    again), and the list of painted-mask ids referenced by the project whose
    sidecar PNG was *not* found — the caller should warn about these (mask
    degrades to "no effect" there, never a blocking error, plan Stage 5)."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"could not read project: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"project is not valid JSON: {exc}") from exc

    layers_data = data.get("layers") if isinstance(data, dict) else None
    if not isinstance(layers_data, list):
        raise ValueError("project is missing a 'layers' list")

    project_dir = Path(path).parent
    sources = {}
    layer_paths: dict[str, Path] = {}
    for layer_data in layers_data:
        raw_path = layer_data.get("path") if isinstance(layer_data, dict) else None
        layer_id = layer_data.get("id") if isinstance(layer_data, dict) else None
        if not isinstance(raw_path, str) or not raw_path:
            raise ValueError(f"layer '{layer_id}' is missing a 'path'")
        img_path = Path(raw_path)
        if not img_path.is_absolute():
            # A sidecar asset path (Stage 0.1) is relative to the project
            # file itself, so the pair stays movable together.
            img_path = project_dir / img_path
        try:
            sources[layer_id] = load_image(img_path)
        except Exception as exc:  # noqa: BLE001 — surfaced as a single clear error
            detail = str(exc).replace(str(img_path), img_path.name).replace(raw_path, img_path.name)
            raise ValueError(f"could not load layer image '{img_path.name}': {detail}") from exc
        layer_paths[layer_id] = img_path

    try:
        document = document_from_dict(data, sources)
    except (KeyError, TypeError, AttributeError) as exc:
        # Callers (Open Project, autosave recovery) handle ValueError only.
        raise ValueError(f"project is malformed: {exc!r}") from exc

    assets_dir = project_dir / f"{Path(path).name}.assets"
    missing_mask_ids: list[str] = []
    masks: dict[str, np.ndarray] = {}
    for mask_id in _painted_mask_ids(document):
        sidecar = assets_dir / f"mask_{mask_id}.png"
        if not sidecar.exists():
            missing_mask_ids.append(mask_id)
            continue
        try:
            masks[mask_id] = np.array(Image.open(sidecar).convert("L"))
        except OSError:
            missing_mask_ids.append(mask_id)

    return document, layer_paths, missing_mask_ids, masks
