"""Generate random values for an effect's parameters.

Used directly by the per-step "🎲" button (full-range uniform, the default
``intensity_range``), and by :mod:`glitcher.mood` to bias a whole generated
pipeline toward a mood's "how strong" range.
"""

from __future__ import annotations

import copy
import random
from typing import Any

from glitcher.base import BoolParam, EnumParam, FloatParam, IntParam, Param
from glitcher.pipeline import Pipeline, PipelineStep


def _resolve_range(p: IntParam | FloatParam, lo: float, hi: float) -> tuple[float, float]:
    if p.intensity == "none":
        return 0.0, 1.0
    if p.intensity == "inverted":
        return 1.0 - hi, 1.0 - lo
    return lo, hi


def _randomize_numeric(
    p: IntParam | FloatParam, rng: random.Random, lo: float, hi: float
) -> int | float:
    t_lo, t_hi = _resolve_range(p, lo, hi)
    t = rng.uniform(t_lo, t_hi)
    if p.min < 0 < p.max:
        # Symmetric range (e.g. rgb_shift's dx/dy): intensity scales the
        # *magnitude* away from zero, with a random sign, not a plain lerp
        # across [min, max] — otherwise "intensity" would just bias the sign.
        magnitude_max = max(abs(p.min), abs(p.max))
        value = t * magnitude_max * rng.choice((-1, 1))
        value = max(p.min, min(p.max, value))
    else:
        value = p.min + t * (p.max - p.min)
    return int(round(value)) if isinstance(p, IntParam) else value


def randomize_values(
    params: tuple[Param, ...],
    rng: random.Random | None = None,
    intensity_range: tuple[float, float] = (0.0, 1.0),
) -> dict[str, Any]:
    """Pick a random, in-bounds value for each parameter.

    ``intensity_range`` (0..1) biases numeric params toward the low or high
    end of their range — see each param's ``intensity`` direction. Enum/bool
    params are always sampled uniformly; mood doesn't bias them.
    """
    rng = rng if rng is not None else random.Random()
    lo, hi = intensity_range
    values: dict[str, Any] = {}
    for p in params:
        if isinstance(p, (IntParam, FloatParam)):
            values[p.name] = _randomize_numeric(p, rng, lo, hi)
        elif isinstance(p, EnumParam):
            values[p.name] = rng.choice(p.options)
        elif isinstance(p, BoolParam):
            values[p.name] = rng.choice([True, False])
        else:
            raise TypeError(f"unsupported param type: {type(p).__name__}")
    return values


def reroll_unlocked(pipeline: Pipeline, rng: random.Random | None = None) -> Pipeline:
    """Return a new Pipeline with fresh random values for unlocked steps.

    Locked steps keep their values (deep-copied, never shared); unlocked
    steps get freshly sampled values via :func:`randomize_values`. The input
    pipeline is left untouched.
    """
    rng = rng if rng is not None else random.Random()
    new_steps = []
    for step in pipeline.steps:
        if step.locked:
            values = copy.deepcopy(step.values)
        else:
            values = randomize_values(step.effect.params, rng)
        new_steps.append(
            PipelineStep(
                effect=step.effect,
                values=values,
                enabled=step.enabled,
                locked=step.locked,
                mask=copy.deepcopy(step.mask),
            )
        )
    return Pipeline(steps=new_steps)
