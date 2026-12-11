"""Animation: turn one document into a sequence of documents, one per frame.

Two ways to make a glitch move, both deterministic and both cheap — a frame
is a new :class:`~glitcher.canvas.Document` whose layers *share* the original
pixel arrays and only differ in their pipelines' values:

* ``reseed`` — step every effect's ``seed`` parameter frame by frame, so the
  noise redraws itself: the flickering, boiling look of a glitch loop.
* ``param`` — sweep one parameter of one step from ``start`` to ``end``,
  optionally ping-ponging back for a seamless loop.
* ``tracks`` — any number of :class:`AnimTrack` modulators (linear, sine,
  triangle, saw, noise, random); tracks also stack on top of ``reseed``.

Rendering the frames is someone else's job (``ui/workers.py``): this module
stays Qt-free and pixel-free, like the rest of ``glitcher/``.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace
from typing import Any

from glitcher.base import FloatParam, IntParam
from glitcher.canvas import Document, Layer
from glitcher.pipeline import Pipeline, PipelineStep

ANIMATION_MODES = ("reseed", "param", "tracks")
WAVES = ("linear", "sine", "triangle", "saw", "noise", "random")
MAX_CYCLES = 64
SEED_PARAM = "seed"
MAX_FRAMES = 600


@dataclass(frozen=True)
class AnimTrack:
    """One modulated parameter: ``wave`` runs 0..1 and maps onto ``start``..``end``.

    ``cycles`` is the number of whole periods per loop (for ``noise``: lattice
    points per loop, at least 2), so periodic waves close the loop with no jump
    from the last frame back to the first. ``seed`` drives noise/random only.
    ``layer_id`` None means the spec's layer.
    """

    step_index: int
    param: str
    wave: str = "linear"
    start: float = 0.0
    end: float = 1.0
    cycles: int = 1
    seed: int = 0
    layer_id: str | None = None

    def __post_init__(self) -> None:
        if self.wave not in WAVES:
            raise ValueError(f"unknown wave {self.wave!r} (choose from {', '.join(WAVES)})")
        if not self.param:
            raise ValueError("a track needs a parameter name")
        for name in ("step_index", "seed"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, int):
                raise ValueError(f"track {name} must be a whole number, got {v!r}")
        if self.step_index < 0:
            raise ValueError("track step_index can't be negative (steps are 0-based here)")
        if (
            isinstance(self.cycles, bool)
            or not isinstance(self.cycles, int)
            or not 1 <= self.cycles <= MAX_CYCLES
        ):
            raise ValueError(f"cycles must be a whole number between 1 and {MAX_CYCLES}")
        for name in ("start", "end"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError(f"track {name} must be a finite number, got {v!r}")


def parse_track(
    text: str, layer_id: str | None = None, pipeline: Pipeline | None = None
) -> AnimTrack:
    """``STEP:PARAM:WAVE[:FROM:TO[:CYCLES[:SEED]]]`` (STEP is 1-based) -> AnimTrack.

    Without FROM:TO the track spans the parameter's own min..max when
    ``pipeline`` is given (0..1 otherwise)."""
    parts = text.split(":")
    if not 3 <= len(parts) <= 7 or len(parts) == 4:
        raise ValueError(
            f"bad track {text!r}: expected STEP:PARAM:WAVE[:FROM:TO[:CYCLES[:SEED]]]"
        )
    try:
        step = int(parts[0]) - 1
        explicit = (float(parts[3]), float(parts[4])) if len(parts) > 4 else None
        cycles = int(parts[5]) if len(parts) > 5 else 1
        seed = int(parts[6]) if len(parts) > 6 else 0
    except ValueError:
        raise ValueError(
            f"bad track {text!r}: STEP, CYCLES and SEED are whole numbers, FROM/TO numbers"
        ) from None
    if step < 0:
        raise ValueError(f"bad track {text!r}: steps are numbered from 1")
    start, end = explicit or (0.0, 1.0)
    if pipeline is not None:
        if step >= len(pipeline.steps):
            raise ValueError(
                f"bad track {text!r}: no step {step + 1} (the pipeline has {len(pipeline.steps)})"
            )
        effect = pipeline.steps[step].effect
        param = next((p for p in effect.params if p.name == parts[1]), None)
        if param is None:
            raise ValueError(f"bad track {text!r}: '{effect.label}' has no parameter '{parts[1]}'")
        if explicit is None and isinstance(param, (IntParam, FloatParam)):
            start, end = float(param.min), float(param.max)
    return AnimTrack(step, parts[1], parts[2], start, end, cycles, seed, layer_id)


def wave_value(
    wave: str, frame: int, total: int, *, cycles: int = 1, seed: int = 0, pingpong: bool = False
) -> float:
    """Position of ``wave`` in [0, 1] at ``frame`` of ``total``.

    ``linear`` ramps 0 -> 1 across the clip (there-and-back with ``pingpong``).
    The others are periodic over ``total`` frames, so frame ``total`` would equal
    frame 0: played in a loop there is no jump.
    """
    if wave == "linear":
        return _progress(frame, total, pingpong)
    p = cycles * frame / total
    if wave == "sine":
        return 0.5 - 0.5 * math.cos(2.0 * math.pi * p)
    if wave == "triangle":
        return 1.0 - abs(2.0 * (p - math.floor(p)) - 1.0)
    if wave == "saw":
        return p - math.floor(p)
    if wave == "random":  # sample-and-hold: an unrelated value every frame
        return random.Random(f"{seed}:{frame}").random()
    if wave == "noise":  # smooth value noise on a wrapped lattice
        knots = max(cycles, 2)
        rng = random.Random(f"noise:{seed}")
        lattice = [rng.random() for _ in range(knots)]
        q = knots * frame / total
        i = math.floor(q)
        f = q - i
        f = f * f * (3.0 - 2.0 * f)
        a, b = lattice[i % knots], lattice[(i + 1) % knots]
        return a + (b - a) * f
    raise ValueError(f"unknown wave {wave!r}")


@dataclass(frozen=True)
class AnimationSpec:
    frames: int = 24
    fps: int = 12
    mode: str = "reseed"
    pingpong: bool = False
    # "param" mode only — which knob to sweep, and between which values.
    layer_id: str | None = None
    step_index: int = 0
    param: str = ""
    start: float = 0.0
    end: float = 1.0
    # Extra modulators, combinable with "reseed" and "param" (or alone, mode "tracks").
    tracks: tuple[AnimTrack, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "tracks", tuple(self.tracks or ()))
        if not all(isinstance(t, AnimTrack) for t in self.tracks):
            raise ValueError("tracks must be AnimTrack instances")
        if self.mode not in ANIMATION_MODES:
            raise ValueError(f"unknown animation mode {self.mode!r}")
        if not 2 <= self.frames <= MAX_FRAMES:
            raise ValueError(f"frames must be between 2 and {MAX_FRAMES}, got {self.frames}")
        if not 1 <= self.fps <= 60:
            raise ValueError(f"fps must be between 1 and 60, got {self.fps}")
        if self.mode == "param" and not self.param:
            raise ValueError("param mode needs a parameter name to sweep")
        if self.mode == "tracks" and not self.tracks:
            raise ValueError("tracks mode needs at least one track")


def _progress(frame: int, total: int, pingpong: bool) -> float:
    """Position in [0, 1] at ``frame`` — a straight ramp, or there-and-back."""
    t = frame / (total - 1)
    return 1.0 - abs(2.0 * t - 1.0) if pingpong else t


def _reseeded(pipeline: Pipeline, frame: int) -> Pipeline:
    steps = []
    for step in pipeline.steps:
        values = dict(step.values)
        for p in step.effect.params:
            if p.name == SEED_PARAM and isinstance(p, IntParam):
                span = p.max - p.min + 1
                # +1 per frame is enough: neighbouring seeds produce
                # unrelated noise, which is exactly the flicker we want.
                values[p.name] = p.min + (int(values.get(p.name, p.default)) - p.min + frame) % span
        steps.append(replace_step(step, values))
    return Pipeline(steps=steps)


def replace_step(step: PipelineStep, values: dict[str, Any]) -> PipelineStep:
    """A copy of ``step`` with new values — PipelineStep is a plain (mutable)
    dataclass, so animation builds copies rather than editing the live one."""
    return PipelineStep(
        effect=step.effect,
        values=values,
        enabled=step.enabled,
        locked=step.locked,
        mask=dict(step.mask),
    )


def _swept(pipeline: Pipeline, track: AnimTrack, t: float) -> Pipeline:
    """Pipeline with ``track``'s parameter set to ``start + (end - start) * t``."""
    if not 0 <= track.step_index < len(pipeline.steps):
        raise ValueError(f"no step at index {track.step_index} to animate")
    step = pipeline.steps[track.step_index]
    param = next((p for p in step.effect.params if p.name == track.param), None)
    if param is None:
        raise ValueError(f"'{step.effect.label}' has no parameter '{track.param}'")
    if not isinstance(param, (IntParam, FloatParam)):
        raise ValueError(f"parameter '{track.param}' is not numeric, so it can't be swept")

    value = track.start + (track.end - track.start) * t
    value = max(param.min, min(param.max, value))
    if isinstance(param, IntParam):
        value = int(round(value))
    steps = list(pipeline.steps)
    steps[track.step_index] = replace_step(step, {**step.values, track.param: value})
    return Pipeline(steps=steps)


def _spec_tracks(spec: AnimationSpec) -> tuple[AnimTrack, ...]:
    """Every track the spec runs: the legacy single sweep first, then ``tracks``."""
    legacy: tuple[AnimTrack, ...] = ()
    if spec.mode == "param":
        legacy = (
            AnimTrack(spec.step_index, spec.param, "linear", spec.start, spec.end,
                      layer_id=spec.layer_id),
        )
    return legacy + spec.tracks


def animatable_params(step: PipelineStep) -> list[IntParam | FloatParam]:
    """The numeric parameters of a step — what a sweep can be applied to."""
    return [p for p in step.effect.params if isinstance(p, (IntParam, FloatParam))]


def has_animatable_seed(doc: Document) -> bool:
    """Whether ``reseed`` would actually move anything in this document."""
    return any(
        p.name == SEED_PARAM
        for layer in doc.layers
        for step in layer.pipeline.steps
        if step.enabled
        for p in step.effect.params
    )


def _animated_layer(layer: Layer, spec: AnimationSpec, frame: int) -> Layer:
    pipeline = layer.pipeline
    if spec.mode == "reseed":
        pipeline = _reseeded(pipeline, frame)
    for track in _spec_tracks(spec):
        target = track.layer_id if track.layer_id is not None else spec.layer_id
        if target is not None and layer.id != target:
            continue
        t = wave_value(track.wave, frame, spec.frames, cycles=track.cycles,
                       seed=track.seed, pingpong=spec.pingpong)
        pipeline = _swept(pipeline, track, t)
    return layer if pipeline is layer.pipeline else replace(layer, pipeline=pipeline)


def frame_documents(doc: Document, spec: AnimationSpec) -> list[Document]:
    """One :class:`Document` per frame — pixels shared, pipelines varied."""
    if not doc.layers:
        raise ValueError("nothing to animate: the document has no layers")
    if spec.layer_id is None and any(
        t.layer_id is None for t in _spec_tracks(spec)
    ):
        raise ValueError(
            "tracks need a layer to act on: set the spec's layer_id or give each track its own"
        )

    return [
        replace(doc, layers=[_animated_layer(l, spec, i) for l in doc.layers])
        for i in range(spec.frames)
    ]
