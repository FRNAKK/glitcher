"""Generate a whole glitch pipeline from a "mood" + a reproducible seed.

A mood biases *which* effects get picked (via weights) and *how strong*
their parameters are (via an intensity range fed to
:func:`glitcher.randomize.randomize_values`). The same ``(mood_id, seed)``
always produces the same pipeline.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass
from typing import Sequence

from glitcher.pipeline import Pipeline, PipelineStep
from glitcher.randomize import randomize_values
from glitcher.registry import get_effect

MIN_STEPS = 2
MAX_STEPS = 5

# channel_swap's identity order — a visible no-op, excluded when generating.
_CHANNEL_SWAP_IDENTITY = "RGB"


@dataclass(frozen=True)
class Mood:
    id: str
    label: str
    weights: dict[str, float]  # effect name -> selection weight (0 = never)
    intensity: tuple[float, float]  # passed through to randomize_values
    step_range: tuple[int, int] = (MIN_STEPS, MAX_STEPS)


MOODS: dict[str, Mood] = {
    "subtle_vhs": Mood(
        id="subtle_vhs",
        label="Subtle / VHS Retro",
        weights={
            "scanlines": 3,
            "rgb_shift": 2,
            "jpeg_decay": 2,
            "film_grain": 2,
            "crt_vignette": 1.5,
            "channel_swap": 1,
            "pixel_drift": 1,
            "chromatic_echo": 1,
            "dither": 1,
            "acid_shift": 1,
            "octave_warp": 0.5,
            "color_quantize": 0.5,
            "vhs_tape": 3,
            "interlace": 2,
            "chroma_subsample": 1.5,
            "levels": 1,
        },
        intensity=(0.05, 0.35),
    ),
    "corrupted_chaotic": Mood(
        id="corrupted_chaotic",
        label="Corrupted / Chaotic",
        weights={
            "pixel_sort": 3,
            "bit_xor": 2.5,
            "datamosh_smear": 2.5,
            "corrupted_tiles": 2,
            "block_echo": 2,
            "slice_shift": 2,
            "mosaic": 1.5,
            "kaleidoscope": 1.5,
            "decompose_paint": 1.5,
            "fm": 1,
            "wave_distort": 1,
            "color_quantize": 1,
            "chromatic_echo": 1,
            "solarize": 1,
            "jpeg_decay": 0.5,
            "rgb_shift": 0.5,
            "png_glitch": 2.5,
            "byte_shuffle": 2,
            "wavelet_smear": 2,
            "screen_decay": 2,
            "liquid_melt": 1.5,
            "acid_shift": 1.5,
            "octave_warp": 1,
            "image_lens": 1,
            "fractalize": 1,
            "grain_resynth": 2,
            "lz_corrupt": 2,
            "seam_slice": 1.5,
            "vhs_tape": 1,
            "byte_echo": 2,
            "chroma_subsample": 2,
            "interlace": 1.5,
        },
        intensity=(0.6, 1.0),
    ),
    "cyberpunk_neon": Mood(
        id="cyberpunk_neon",
        label="Cyberpunk / Neon",
        weights={
            "rgb_shift": 3,
            "color_quantize": 2.5,
            "glow": 2.5,
            "scanlines": 2,
            "chromatic_echo": 2,
            "channel_swap": 1.5,
            "solarize": 1.5,
            "kaleidoscope": 1,
            "crt_vignette": 1,
            "slice_shift": 0.5,
            "acid_shift": 2,
            "fractalize": 1.5,
            "image_lens": 1,
            "octave_warp": 1,
            "seam_slice": 1.5,
            "hue_saturation": 2,
            "neon_edges": 3,
            "gradient_map": 2.5,
            "halftone": 0.5,
            "interlace": 1,
        },
        intensity=(0.4, 0.75),
    ),
    "dreamy_analog": Mood(
        id="dreamy_analog",
        label="Dreamy / Analog",
        weights={
            "wave_distort": 3,
            "channel_swap": 2,
            "pixel_drift": 2,
            "film_grain": 2,
            "glow": 1.5,
            "chromatic_echo": 1.5,
            "pix2line": 1.5,
            "dither": 1,
            "jpeg_decay": 1,
            "crt_vignette": 1,
            "rgb_shift": 0.5,
            "octave_warp": 2,
            "liquid_melt": 1.5,
            "image_lens": 1,
            "screen_decay": 0.5,
            "vhs_tape": 1.5,
            "grain_resynth": 1,
            "sharpen_blur": 1,
            "gradient_map": 1.5,
            "halftone": 1,
            "interlace": 1,
            "neon_edges": 0.5,
        },
        intensity=(0.15, 0.5),
    ),
    "full_random": Mood(
        id="full_random",
        label="Full Random",
        weights={
            "acid_shift": 1,
            "bit_xor": 1,
            "block_echo": 1,
            "byte_shuffle": 1,
            "channel_swap": 1,
            "chromatic_echo": 1,
            "color_quantize": 1,
            "corrupted_tiles": 1,
            "crt_vignette": 1,
            "datamosh_smear": 1,
            "decompose_paint": 1,
            "dither": 1,
            "film_grain": 1,
            "fm": 1,
            "fractalize": 1,
            "glow": 1,
            "grain_resynth": 1,
            "hue_saturation": 0.5,
            "image_lens": 1,
            "jpeg_decay": 1,
            "kaleidoscope": 1,
            "levels": 0.5,
            "liquid_melt": 1,
            "lz_corrupt": 1,
            "mosaic": 1,
            "octave_warp": 1,
            "pix2line": 1,
            "pixel_drift": 1,
            "pixel_sort": 1,
            "png_glitch": 1,
            "rgb_shift": 1,
            "rotate": 0.5,
            "scanlines": 1,
            "screen_decay": 1,
            "seam_slice": 1,
            "sharpen_blur": 0.5,
            "slice_shift": 1,
            "solarize": 1,
            "vhs_tape": 1,
            "wavelet_smear": 1,
            "wave_distort": 1,
            "byte_echo": 1,
            "chroma_subsample": 1,
            "gradient_map": 1,
            "halftone": 1,
            "interlace": 1,
            "neon_edges": 1,
        },
        intensity=(0.0, 1.0),
    ),
}


def _weighted_sample_without_replacement(
    rng: random.Random, items: Sequence[tuple[str, float]], k: int
) -> list[str]:
    pool = [(name, weight) for name, weight in items if weight > 0]
    chosen: list[str] = []
    for _ in range(min(k, len(pool))):
        total = sum(weight for _, weight in pool)
        r = rng.uniform(0, total)
        upto = 0.0
        for i, (name, weight) in enumerate(pool):
            upto += weight
            if upto >= r:
                chosen.append(name)
                pool.pop(i)
                break
    return chosen


def check_intensity(intensity: tuple[float, float]) -> tuple[float, float]:
    lo, hi = intensity
    if not (0.0 <= lo <= hi <= 1.0):
        raise ValueError(f"intensity must satisfy 0 <= low <= high <= 1, got {lo}-{hi}")
    return float(lo), float(hi)


INTENSITY_SPREAD = 0.25


def intensity_window(level: float, spread: float = INTENSITY_SPREAD) -> tuple[float, float]:
    """The ``(lo, hi)`` override for a single 0..1 intensity knob: ``level`` +- ``spread``, clamped."""
    level = min(1.0, max(0.0, level))
    # rounded so the pair is short and survives a recipe round trip unchanged
    return round(max(0.0, level - spread), 4), round(min(1.0, level + spread), 4)


def generate_pipeline(
    mood_id: str,
    seed: int,
    step_count_range: tuple[int, int] | None = None,
    intensity: tuple[float, float] | None = None,
    moods: dict[str, Mood] | None = None,
) -> Pipeline:
    """Build a reproducible :class:`Pipeline` for ``mood_id`` + ``seed``.

    ``intensity`` overrides the mood's own range; ``moods`` is the lookup table
    (built-ins by default; pass :func:`glitcher.user_moods.all_moods` to include
    the user's). With neither override the result is the plain ``(mood, seed)``
    recipe, unchanged.
    """
    table = MOODS if moods is None else moods
    if mood_id not in table:
        raise ValueError(f"unknown mood '{mood_id}'")
    mood = table[mood_id]
    intensity_range = mood.intensity if intensity is None else check_intensity(intensity)

    rng = random.Random(seed)
    lo, hi = mood.step_range if step_count_range is None else step_count_range
    n = rng.randint(lo, hi)

    names = _weighted_sample_without_replacement(rng, list(mood.weights.items()), n)
    rng.shuffle(names)

    steps = []
    for name in names:
        effect = get_effect(name)()
        values = randomize_values(effect.params, rng, intensity_range)
        if name == "channel_swap" and values.get("order") == _CHANNEL_SWAP_IDENTITY:
            order_param = next(p for p in effect.params if p.name == "order")
            options = [o for o in order_param.options if o != _CHANNEL_SWAP_IDENTITY]
            values["order"] = rng.choice(options)
        steps.append(PipelineStep(effect=effect, values=values, enabled=True))

    return Pipeline(steps=steps)


def mood_fingerprint(mood: Mood) -> str:
    """Short hash of what drives generation (weights, intensity, steps; not the label)."""
    blob = json.dumps(
        [sorted(mood.weights.items()), list(mood.intensity), list(mood.step_range)]
    )
    return hashlib.sha1(blob.encode()).hexdigest()[:6]


def format_recipe(
    mood_id: str,
    seed: int,
    intensity: tuple[float, float] | None = None,
    moods: dict[str, Mood] | None = None,
) -> str:
    """Encode ``"mood_id[@hash]:seed[:lo-hi]"``.

    Floats use ``repr`` (exact round trip). Pass ``moods`` to add the content hash
    of a user mood (built-ins never carry one: their meaning is fixed by the code).
    """
    head = mood_id
    if moods is not None and mood_id in moods and mood_id not in MOODS:
        head = f"{mood_id}@{mood_fingerprint(moods[mood_id])}"
    base = f"{head}:{seed}"
    if intensity is None:
        return base
    lo, hi = intensity
    return f"{base}:{lo!r}-{hi!r}"


_NUM = r"[0-9]*\.?[0-9]+(?:[eE]-?[0-9]+)?"
_INTENSITY_RE = re.compile(rf"({_NUM})-({_NUM})")


def parse_intensity(text: str) -> tuple[float, float]:
    """Decode ``"LO-HI"`` (each 0..1, e.g. ``"0.2-0.6"``, exponent form accepted)."""
    try:
        match = _INTENSITY_RE.fullmatch(text.strip())
        if match is None:
            raise ValueError
        return check_intensity((float(match.group(1)), float(match.group(2))))
    except ValueError as exc:
        raise ValueError(
            f"intensity must look like 'LO-HI' with 0 <= LO <= HI <= 1, got {text!r}"
        ) from exc


@dataclass(frozen=True)
class Recipe:
    mood_id: str
    seed: int
    intensity: tuple[float, float] | None = None
    fingerprint: str | None = None  # the "@hash" part, if the recipe carried one


def parse_recipe_full(text: str, moods: dict[str, Mood] | None = None) -> Recipe:
    """Decode ``"mood_id[@hash]:seed[:lo-hi]"`` (the hash is optional: old recipes have none)."""
    table = MOODS if moods is None else moods
    parts = text.strip().split(":")
    if len(parts) not in (2, 3):
        raise ValueError(f"recipe must look like 'mood_id:seed[:lo-hi]', got {text!r}")
    mood_id, _, fingerprint = parts[0].partition("@")
    if mood_id not in table:
        known = ", ".join(sorted(table))
        raise ValueError(f"unknown mood '{mood_id}' (known moods: {known})")
    try:
        seed = int(parts[1])
    except ValueError as exc:
        raise ValueError(f"seed must be an integer, got {parts[1]!r}") from exc
    intensity = parse_intensity(parts[2]) if len(parts) == 3 else None
    return Recipe(mood_id, seed, intensity, fingerprint or None)


def recipe_mismatch(recipe: Recipe, moods: dict[str, Mood]) -> str | None:
    """A warning if the recipe's mood hash differs from the mood now on disk, else ``None``."""
    if recipe.fingerprint is None or recipe.mood_id not in moods:
        return None
    if mood_fingerprint(moods[recipe.mood_id]) == recipe.fingerprint:
        return None
    return (
        f"mood '{recipe.mood_id}' has changed since this recipe was made: "
        "the result will differ"
    )


def parse_recipe(text: str, moods: dict[str, Mood] | None = None) -> tuple[str, int]:
    """Decode a recipe to ``(mood_id, seed)``; :func:`parse_recipe_full` gives all the parts."""
    recipe = parse_recipe_full(text, moods)
    return recipe.mood_id, recipe.seed
