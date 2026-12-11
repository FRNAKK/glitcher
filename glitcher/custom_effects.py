"""Custom effects: user-composed chains of built-in effects, saved to disk
and registered as a normal, reusable effect.

Storage: one JSON (+ an optional PNG thumbnail) per definition, named by id,
under ``~/.image_glitcher/custom_effects/``:

* the JSON holds ``id``, ``name`` (the stable registry key), ``label``,
  ``description`` and the sub-pipeline as produced by
  :func:`glitcher.serialize.pipeline_to_dict`.
* the PNG, if a thumbnail was provided, is the RGBA render used to preview
  the effect in the UI.

All functions are pure and return *new* objects — nothing is mutated in place.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from glitcher.base import BaseEffect
from glitcher.mask import apply_mix
from glitcher.pipeline import Pipeline
from glitcher.registry import is_registered, register_effect
from glitcher.serialize import pipeline_from_dict, pipeline_to_dict

logger = logging.getLogger(__name__)

DEFAULT_CUSTOM_EFFECTS_DIR: Path = Path.home() / ".image_glitcher" / "custom_effects"


@dataclass(frozen=True)
class CustomEffectDef:
    id: str
    name: str  # stable registry key, e.g. "custom_<id>"
    label: str
    description: str
    sub_pipeline: Pipeline
    created_at: str
    thumb_path: Path | None = None


def add_custom_effect(
    label: str,
    description: str,
    sub_pipeline: Pipeline,
    thumbnail: np.ndarray | None = None,
    base_dir: Path = DEFAULT_CUSTOM_EFFECTS_DIR,
) -> CustomEffectDef:
    base_dir.mkdir(parents=True, exist_ok=True)

    effect_id = uuid.uuid4().hex
    created_at = datetime.now().isoformat(timespec="seconds")

    thumb_path = None
    if thumbnail is not None:
        thumb_path = base_dir / f"{effect_id}.png"
        Image.fromarray(thumbnail, mode="RGBA").save(thumb_path)

    definition = CustomEffectDef(
        id=effect_id,
        name=f"custom_{effect_id}",
        label=label,
        description=description or "Custom effect.",
        sub_pipeline=sub_pipeline,
        created_at=created_at,
        thumb_path=thumb_path,
    )

    payload = {
        "id": definition.id,
        "name": definition.name,
        "label": definition.label,
        "description": definition.description,
        "created_at": definition.created_at,
        "pipeline": pipeline_to_dict(sub_pipeline),
    }
    (base_dir / f"{effect_id}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return definition


def _definition_from_dict(data: dict[str, Any], json_path: Path) -> CustomEffectDef:
    thumb_path = json_path.with_suffix(".png")
    return CustomEffectDef(
        id=data["id"],
        name=data["name"],
        label=data["label"],
        description=data["description"],
        sub_pipeline=pipeline_from_dict(data["pipeline"]),
        created_at=data["created_at"],
        thumb_path=thumb_path if thumb_path.exists() else None,
    )


# What a definition on disk can raise when parsed: bad JSON, a missing key,
# an effect it references that isn't registered (yet, or anymore).
_DEFINITION_ERRORS = (OSError, ValueError, KeyError, TypeError)


def _read_raw_definitions(base_dir: Path) -> list[tuple[Path, dict[str, Any]]]:
    """Every readable JSON object under ``base_dir`` — an unreadable file is
    logged and skipped: one corrupt file must never stop the app starting."""
    if not base_dir.exists():
        return []
    raw: list[tuple[Path, dict[str, Any]]] = []
    for json_path in sorted(base_dir.glob("*.json")):
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("Skipping unreadable custom effect %s: %s", json_path, exc)
            continue
        if isinstance(data, dict):
            raw.append((json_path, data))
        else:
            logger.warning("Skipping custom effect %s: not a JSON object", json_path)
    return raw


def list_custom_effects(base_dir: Path = DEFAULT_CUSTOM_EFFECTS_DIR) -> list[CustomEffectDef]:
    definitions = []
    for json_path, data in _read_raw_definitions(base_dir):
        try:
            definitions.append(_definition_from_dict(data, json_path))
        except _DEFINITION_ERRORS as exc:
            logger.warning("Skipping invalid custom effect %s: %s", json_path, exc)
    definitions.sort(key=lambda d: d.created_at, reverse=True)
    return definitions


def load_custom_effect(
    effect_id: str, base_dir: Path = DEFAULT_CUSTOM_EFFECTS_DIR
) -> CustomEffectDef:
    json_path = base_dir / f"{effect_id}.json"
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"no such custom effect: {effect_id!r}") from exc
    return _definition_from_dict(data, json_path)


def delete_custom_effect(effect_id: str, base_dir: Path = DEFAULT_CUSTOM_EFFECTS_DIR) -> None:
    (base_dir / f"{effect_id}.json").unlink(missing_ok=True)
    (base_dir / f"{effect_id}.png").unlink(missing_ok=True)


def build_effect_class(definition: CustomEffectDef) -> type[BaseEffect]:
    """Dynamically build a `BaseEffect` subclass that runs `definition`'s
    sub-pipeline, exposing every sub-effect's params flattened and prefixed
    by step index so names never collide between sub-steps.
    """
    steps = definition.sub_pipeline.steps
    params: list[Any] = []
    # (flat_param_name, step_index, original_param_name) for each exposed param
    param_routes: list[tuple[str, int, str]] = []
    for i, step in enumerate(steps):
        for p in step.effect.params:
            flat_name = f"s{i}_{p.name}"
            # `default` becomes the value configured in the editor, not the
            # underlying param's generic default — otherwise adding this
            # custom effect to a pipeline would reset it to generic values
            # instead of the recipe the user actually tuned and saved.
            configured = step.values.get(p.name, p.default)
            params.append(
                dataclasses.replace(
                    p, name=flat_name, label=f"{step.effect.label} — {p.label}", default=configured
                )
            )
            param_routes.append((flat_name, i, p.name))

    def apply(self: BaseEffect, img: Any, values: dict[str, Any]) -> Any:
        out = img
        for i, step in enumerate(steps):
            if not step.enabled:
                continue
            sub_values = {orig: values[flat] for flat, j, orig in param_routes if j == i}
            # Same mix/mask semantics as Pipeline.apply — a custom effect
            # built from masked sub-steps keeps those masks.
            out = apply_mix(out, step.effect.apply(out, sub_values), step.mask)
        return out

    return type(
        f"CustomEffect_{definition.id}",
        (BaseEffect,),
        {
            "name": definition.name,
            "label": definition.label,
            "description": definition.description,
            "params": tuple(params),
            "apply": apply,
        },
    )


def register_custom_effect(definition: CustomEffectDef) -> type[BaseEffect]:
    """Build and register `definition`'s effect class. Safe to call more than
    once for the same definition — a later call is a no-op if already
    registered under that name.
    """
    if is_registered(definition.name):
        from glitcher.registry import get_effect

        return get_effect(definition.name)
    cls = build_effect_class(definition)
    register_effect(cls)
    return cls


def register_all_custom_effects(base_dir: Path = DEFAULT_CUSTOM_EFFECTS_DIR) -> None:
    """Load every saved custom effect and register it. Call once per
    entrypoint (GUI, CLI) — not on `glitcher.effects` import, so that stays
    a pure, fast, disk-free operation for tests.
    """
    # A custom effect can nest another one, so a definition only parses once
    # the effects it uses are registered: keep passing over the pending ones
    # until a pass registers nothing new. What's left references an effect
    # that doesn't exist (anymore) — logged and skipped, never fatal.
    pending = _read_raw_definitions(base_dir)
    while pending:
        still_pending = []
        for json_path, data in pending:
            try:
                register_custom_effect(_definition_from_dict(data, json_path))
            except _DEFINITION_ERRORS:
                still_pending.append((json_path, data))
        if len(still_pending) == len(pending):
            break
        pending = still_pending
    for json_path, _data in pending:
        logger.warning("Skipping custom effect %s: it uses an effect that isn't available", json_path)
