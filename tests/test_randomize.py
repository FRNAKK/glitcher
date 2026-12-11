"""randomize_values: every generated value stays in bounds / in options."""

from __future__ import annotations

import copy
import random

from glitcher.base import BoolParam, EnumParam, FloatParam, IntParam
from glitcher.pipeline import Pipeline, PipelineStep
from glitcher.randomize import randomize_values, reroll_unlocked
from glitcher.registry import get_effect


def test_int_param_stays_in_range():
    p = IntParam(name="n", label="N", min=3, max=7, default=5)
    rng = random.Random(0)
    for _ in range(50):
        assert 3 <= randomize_values((p,), rng)["n"] <= 7


def test_float_param_stays_in_range():
    p = FloatParam(name="f", label="F", min=0.1, max=0.9, default=0.5)
    rng = random.Random(0)
    for _ in range(50):
        assert 0.1 <= randomize_values((p,), rng)["f"] <= 0.9


def test_enum_param_picks_a_declared_option():
    p = EnumParam(name="mode", label="Mode", options=("a", "b", "c"), default="a")
    rng = random.Random(0)
    for _ in range(20):
        assert randomize_values((p,), rng)["mode"] in p.options


def test_bool_param_is_a_bool():
    p = BoolParam(name="flag", label="Flag", default=False)
    rng = random.Random(0)
    assert isinstance(randomize_values((p,), rng)["flag"], bool)


def test_covers_every_param_by_name():
    params = (
        IntParam(name="n", label="N", min=0, max=1, default=0),
        FloatParam(name="f", label="F", min=0.0, max=1.0, default=0.0),
    )
    values = randomize_values(params, random.Random(1))
    assert set(values) == {"n", "f"}


def test_high_intensity_biases_normal_param_high():
    p = FloatParam(name="f", label="F", min=0.0, max=100.0, default=0.0)
    rng = random.Random(0)
    values = [randomize_values((p,), rng, (0.9, 1.0))["f"] for _ in range(30)]
    assert all(v >= 85 for v in values)


def test_high_intensity_biases_inverted_param_low():
    p = FloatParam(
        name="f", label="F", min=0.0, max=100.0, default=0.0, intensity="inverted"
    )
    rng = random.Random(0)
    values = [randomize_values((p,), rng, (0.9, 1.0))["f"] for _ in range(30)]
    assert all(v <= 15 for v in values)


def test_none_intensity_ignores_intensity_range():
    p = IntParam(name="seed", label="Seed", min=0, max=9999, default=0, intensity="none")
    rng = random.Random(0)
    values = [randomize_values((p,), rng, (0.9, 1.0))["seed"] for _ in range(50)]
    assert min(values) < 1000  # a "none" param stays full-range even at high intensity


def test_symmetric_param_magnitude_tracks_intensity():
    p = IntParam(name="dx", label="Dx", min=-100, max=100, default=0)
    rng = random.Random(0)
    low = [abs(randomize_values((p,), rng, (0.0, 0.1))["dx"]) for _ in range(30)]
    high = [abs(randomize_values((p,), rng, (0.9, 1.0))["dx"]) for _ in range(30)]
    assert max(low) <= 15
    assert min(high) >= 85


def test_symmetric_param_stays_in_bounds():
    p = IntParam(name="dx", label="Dx", min=-100, max=100, default=0)
    rng = random.Random(0)
    for _ in range(50):
        assert -100 <= randomize_values((p,), rng)["dx"] <= 100


def _step(effect_name: str, *, locked: bool) -> PipelineStep:
    effect = get_effect(effect_name)()
    return PipelineStep(
        effect=effect, values=effect.default_values(), enabled=True, locked=locked
    )


def test_locked_step_values_unchanged_by_reroll():
    locked = _step("rgb_shift", locked=True)
    pipeline = Pipeline(steps=[locked])
    result = reroll_unlocked(pipeline, random.Random(0))
    assert result.steps[0].values == locked.values


def test_unlocked_step_values_get_resampled():
    unlocked = _step("rgb_shift", locked=False)
    pipeline = Pipeline(steps=[unlocked])
    result = reroll_unlocked(pipeline, random.Random(0))
    assert result.steps[0].values != unlocked.values
    assert result.steps[0].values is not unlocked.values


def test_reroll_leaves_input_pipeline_untouched():
    steps = [
        _step("rgb_shift", locked=True),
        _step("scanlines", locked=False),
    ]
    pipeline = Pipeline(steps=steps)
    before = copy.deepcopy(pipeline)

    reroll_unlocked(pipeline, random.Random(0))

    assert pipeline.steps[0].values == before.steps[0].values
    assert pipeline.steps[1].values == before.steps[1].values
    assert [s.locked for s in pipeline.steps] == [s.locked for s in before.steps]
    assert [s.enabled for s in pipeline.steps] == [s.enabled for s in before.steps]


def test_reroll_returns_new_pipeline_step_instances():
    steps = [_step("rgb_shift", locked=True), _step("scanlines", locked=False)]
    pipeline = Pipeline(steps=steps)
    result = reroll_unlocked(pipeline, random.Random(0))
    for original, new in zip(pipeline.steps, result.steps):
        assert new is not original
    assert result is not pipeline


def test_reroll_preserves_locked_and_enabled_flags():
    steps = [_step("rgb_shift", locked=True), _step("scanlines", locked=False)]
    pipeline = Pipeline(steps=steps)
    result = reroll_unlocked(pipeline, random.Random(0))
    assert [s.locked for s in result.steps] == [True, False]
    assert [s.enabled for s in result.steps] == [True, True]
