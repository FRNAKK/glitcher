"""Pipeline composition, ordering, and enable/disable behavior."""

from __future__ import annotations

import numpy as np

from glitcher import Pipeline, PipelineStep, get_effect


def test_empty_pipeline_is_identity(rgba_image):
    out = Pipeline().apply(rgba_image)
    assert np.array_equal(out, rgba_image)


def test_disabled_step_skipped(rgba_image):
    effect = get_effect("channel_swap")()
    step = PipelineStep(effect=effect, values=effect.default_values(), enabled=False)
    out = Pipeline(steps=[step]).apply(rgba_image)
    assert np.array_equal(out, rgba_image)


def test_pipeline_applies_in_order(rgba_image):
    # channel_swap and rgb_shift don't commute: which colour plane gets which
    # spatial shift depends on whether the swap happened first.
    swap = get_effect("channel_swap")()
    shift = get_effect("rgb_shift")()

    swap_first = Pipeline(steps=[
        PipelineStep.from_effect(swap),
        PipelineStep.from_effect(shift),
    ])
    shift_first = Pipeline(steps=[
        PipelineStep.from_effect(shift),
        PipelineStep.from_effect(swap),
    ])
    a = swap_first.apply(rgba_image)
    b = shift_first.apply(rgba_image)
    assert not np.array_equal(a, b), "step order must affect the result"
    assert a.shape == rgba_image.shape and a.dtype == np.uint8


def test_two_xor_with_same_value_is_identity(rgba_image):
    cls = get_effect("bit_xor")
    effect = cls()
    values = {**effect.default_values(), "value": 123, "red": True, "green": True, "blue": True}
    once = effect.apply(rgba_image, values)
    twice = effect.apply(once, values)
    assert np.array_equal(twice[..., :3], rgba_image[..., :3])
