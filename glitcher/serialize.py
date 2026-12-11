"""Serialize a Pipeline to/from a JSON-friendly dict and disk (presets).

Format (version 1)::

    {
      "version": 1,
      "steps": [
        {"effect": "rgb_shift", "values": {"r_dx": 8, ...}, "enabled": true},
        ...
      ]
    }

Restoring is deliberately forgiving about *parameters* but strict about
*structure*:

* Unknown parameter keys are dropped and missing ones fall back to the
  effect's defaults — so presets keep loading as effects gain/lose params.
* An unknown effect name, a malformed document, or a future schema version is
  a hard error (``ValueError``): we never silently drop a step or guess.

All functions are pure and return *new* objects — nothing is mutated in place.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from glitcher.canvas import BLEND_MODES, Document, Layer
from glitcher.mask import is_neutral, sanitize_mask
from glitcher.pipeline import Pipeline, PipelineStep
from glitcher.registry import get_effect

SCHEMA_VERSION = 1
DOCUMENT_SCHEMA_VERSION = 1


def step_to_dict(step: PipelineStep) -> dict[str, Any]:
    """Convert a single step to a JSON-friendly dict."""
    return {
        "effect": step.effect.name,
        "values": dict(step.values),
        "enabled": bool(step.enabled),
        "mask": dict(step.mask),
    }


def pipeline_to_dict(pipeline: Pipeline) -> dict[str, Any]:
    """Convert a whole pipeline to a JSON-friendly dict."""
    return {
        "version": SCHEMA_VERSION,
        "steps": [step_to_dict(step) for step in pipeline.steps],
    }


def step_from_dict(data: Any) -> PipelineStep:
    """Rebuild a PipelineStep from a dict, validating and filling defaults."""
    if not isinstance(data, dict):
        raise ValueError(f"step must be an object, got {type(data).__name__}")

    name = data.get("effect")
    if not isinstance(name, str) or not name:
        raise ValueError("step is missing a string 'effect' name")

    try:
        effect_cls = get_effect(name)
    except KeyError as exc:
        raise ValueError(f"unknown effect '{name}'") from exc

    effect = effect_cls()
    values = effect.default_values()

    provided = data.get("values", {})
    if provided and not isinstance(provided, dict):
        raise ValueError(f"effect '{name}': 'values' must be an object")
    # Keep only known parameters; ignore anything stale or unexpected.
    merged = {**values, **{k: provided[k] for k in values if k in provided}}

    enabled = data.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError(f"effect '{name}': 'enabled' must be a boolean")

    provided_mask = data.get("mask", {})
    if provided_mask and not isinstance(provided_mask, dict):
        raise ValueError(f"effect '{name}': 'mask' must be an object")
    # Same forgiving merge as values: a preset written before per-step masks
    # existed (or by a build with different mask params) still loads.
    mask = sanitize_mask(provided_mask)
    # mask_id/rev (Stage 5, painted masks) aren't in DEFAULT_MASK — the
    # forgiving merge above would otherwise silently drop them on every
    # round-trip (preset load, undo/redo, project open), losing which
    # raster a painted-mask step refers to.
    for extra_key in ("mask_id", "rev"):
        if extra_key in provided_mask:
            mask[extra_key] = provided_mask[extra_key]

    return PipelineStep(effect=effect, values=merged, enabled=enabled, mask=mask)


def pipeline_from_dict(data: Any) -> Pipeline:
    """Rebuild a Pipeline from a dict produced by :func:`pipeline_to_dict`."""
    if not isinstance(data, dict):
        raise ValueError("preset must be a JSON object")

    version = data.get("version", SCHEMA_VERSION)
    if not isinstance(version, int) or version > SCHEMA_VERSION:
        raise ValueError(
            f"unsupported preset version {version!r} "
            f"(this build understands up to {SCHEMA_VERSION})"
        )

    steps = data.get("steps")
    if not isinstance(steps, list):
        raise ValueError("preset is missing a 'steps' list")

    return Pipeline(steps=[step_from_dict(s) for s in steps])


def pipeline_to_text(pipeline: Pipeline) -> str:
    """A human-readable summary of a pipeline, for sharing a recipe as plain
    text (e.g. pasted into a chat) — distinct from the JSON preset format
    above, which is for reloading it back into the app, not for reading."""
    if not pipeline.steps:
        return "Glitcher recipe (no effects)\n"
    lines = [f"Glitcher recipe ({len(pipeline.steps)} effect(s))"]
    for i, step in enumerate(pipeline.steps, start=1):
        values = ", ".join(f"{k}={v}" for k, v in step.values.items())
        suffix = "" if step.enabled else " [disabled]"
        if not is_neutral(step.mask):
            suffix += f" [mix={step.mask['amount']}, mask={step.mask['shape']}, blend={step.mask['blend']}"
            if step.mask["shape"] == "luma":
                suffix += f", luma={step.mask['luma_low']}-{step.mask['luma_high']}"
            suffix += "]"
        lines.append(f"{i}. {step.effect.label} — {values}{suffix}")
    return "\n".join(lines) + "\n"


def save_pipeline(pipeline: Pipeline, path: str | Path) -> None:
    """Write a pipeline to ``path`` as pretty-printed JSON."""
    payload = pipeline_to_dict(pipeline)
    text = json.dumps(payload, indent=2, sort_keys=False)
    Path(path).write_text(text, encoding="utf-8")


def layer_to_dict(layer: Layer) -> dict[str, Any]:
    """Convert a layer's *structure* to a JSON-friendly dict — no pixels.

    Pixel data is kept separately (see :func:`document_from_dict`); a
    ``Document``/``Layer`` snapshot used for undo must stay cheap to
    deep-copy on every push.
    """
    return {
        "id": layer.id,
        "name": layer.name,
        "pipeline": pipeline_to_dict(layer.pipeline),
        "x": layer.x,
        "y": layer.y,
        "scale": layer.scale,
        "scale_y": layer.scale_y,
        "rotation": layer.rotation,
        "opacity": layer.opacity,
        "blend_mode": layer.blend_mode,
        "visible": layer.visible,
        "text_spec": layer.text_spec,
        "credit": layer.credit,
    }


def document_to_dict(doc: Document) -> dict[str, Any]:
    """Convert a whole document's structure to a JSON-friendly dict — no
    pixels (see :func:`layer_to_dict`)."""
    return {
        "version": DOCUMENT_SCHEMA_VERSION,
        "width": doc.width,
        "height": doc.height,
        "layers": [layer_to_dict(layer) for layer in doc.layers],
    }


def layer_from_dict(data: Any, sources: dict[str, np.ndarray]) -> Layer:
    """Rebuild a Layer from a dict, sourcing its pixels from ``sources`` by
    layer id (see :func:`layer_to_dict` for why pixels aren't in the dict)."""
    if not isinstance(data, dict):
        raise ValueError(f"layer must be an object, got {type(data).__name__}")

    layer_id = data.get("id")
    if not isinstance(layer_id, str) or not layer_id:
        raise ValueError("layer is missing a string 'id'")
    if layer_id not in sources:
        raise ValueError(f"no pixel source provided for layer '{layer_id}'")

    blend_mode = data.get("blend_mode", "normal")
    if blend_mode not in BLEND_MODES:
        raise ValueError(f"layer '{layer_id}': unknown blend mode '{blend_mode}'")

    return Layer(
        source=sources[layer_id],
        id=layer_id,
        name=data.get("name", "Layer"),
        pipeline=pipeline_from_dict(data.get("pipeline", {"version": SCHEMA_VERSION, "steps": []})),
        x=int(data.get("x", 0)),
        y=int(data.get("y", 0)),
        scale=float(data.get("scale", 1.0)),
        scale_y=None if data.get("scale_y") is None else float(data["scale_y"]),
        rotation=float(data.get("rotation", 0.0)),
        opacity=float(data.get("opacity", 1.0)),
        blend_mode=blend_mode,
        visible=bool(data.get("visible", True)),
        text_spec=data.get("text_spec"),
        credit=data["credit"] if isinstance(data.get("credit"), str) else None,
    )


def document_from_dict(data: Any, sources: dict[str, np.ndarray]) -> Document:
    """Rebuild a Document from a dict produced by :func:`document_to_dict`,
    given each layer's pixels by id (see :func:`layer_from_dict`)."""
    if not isinstance(data, dict):
        raise ValueError("document must be a JSON object")

    version = data.get("version", DOCUMENT_SCHEMA_VERSION)
    if not isinstance(version, int) or version > DOCUMENT_SCHEMA_VERSION:
        raise ValueError(
            f"unsupported document version {version!r} "
            f"(this build understands up to {DOCUMENT_SCHEMA_VERSION})"
        )

    layers = data.get("layers")
    if not isinstance(layers, list):
        raise ValueError("document is missing a 'layers' list")

    return Document(
        layers=[layer_from_dict(l, sources) for l in layers],
        width=int(data.get("width", 0)),
        height=int(data.get("height", 0)),
    )


def snapshot_document(doc: Document) -> Document:
    """A hand-off copy of ``doc`` safe to pass to a background worker.

    Each layer's pipeline is independently copied (steps/values), so edits
    made on the GUI thread afterwards (which mutate a layer's live
    ``Pipeline.steps`` in place — see ``MainWindow._pipeline``) can't race
    with a worker reading it. Pixel arrays are shared by reference, never
    copied: a ``Layer.source`` is never mutated after creation, so sharing
    it is safe and avoids an expensive full-image copy per render.
    """
    new_layers = [
        replace(layer, pipeline=pipeline_from_dict(pipeline_to_dict(layer.pipeline)))
        for layer in doc.layers
    ]
    return replace(doc, layers=new_layers)


def load_pipeline(path: str | Path) -> Pipeline:
    """Read and validate a pipeline preset from ``path``."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"could not read preset: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"preset is not valid JSON: {exc}") from exc
    return pipeline_from_dict(data)
