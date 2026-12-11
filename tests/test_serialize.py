"""Pipeline serialization: round-trips, defaults, and validation."""

from __future__ import annotations

import json

import pytest

from glitcher import (
    Pipeline,
    PipelineStep,
    get_effect,
    load_pipeline,
    pipeline_from_dict,
    pipeline_to_dict,
    pipeline_to_text,
    save_pipeline,
)
from glitcher.serialize import SCHEMA_VERSION


def _sample_pipeline() -> Pipeline:
    shift = get_effect("rgb_shift")()
    swap = get_effect("channel_swap")()
    step_a = PipelineStep(effect=shift, values={**shift.default_values(), "r_dx": 17})
    step_b = PipelineStep(effect=swap, values=swap.default_values(), enabled=False)
    return Pipeline(steps=[step_a, step_b])


def test_round_trip_preserves_effects_values_and_enabled():
    original = _sample_pipeline()
    restored = pipeline_from_dict(pipeline_to_dict(original))

    assert [s.effect.name for s in restored.steps] == ["rgb_shift", "channel_swap"]
    assert restored.steps[0].values["r_dx"] == 17
    assert restored.steps[1].enabled is False


def test_pipeline_to_text_lists_every_step_with_disabled_marker():
    text = pipeline_to_text(_sample_pipeline())
    lines = text.strip().splitlines()
    assert lines[0] == "Glitcher recipe (2 effect(s))"
    assert lines[1].startswith("1. RGB Shift — ")
    assert "r_dx=17" in lines[1]
    assert "[disabled]" not in lines[1]
    assert lines[2].startswith("2. Channel Swap — ")
    assert lines[2].endswith("[disabled]")


def test_pipeline_to_text_empty_pipeline():
    assert pipeline_to_text(Pipeline()) == "Glitcher recipe (no effects)\n"


def test_to_dict_has_version_and_is_json_serializable():
    data = pipeline_to_dict(_sample_pipeline())
    assert data["version"] == SCHEMA_VERSION
    json.dumps(data)  # must not raise


def test_save_and_load_round_trip(tmp_path):
    path = tmp_path / "preset.json"
    save_pipeline(_sample_pipeline(), path)
    restored = load_pipeline(path)
    assert restored.steps[0].values["r_dx"] == 17
    assert restored.steps[1].enabled is False


def test_unknown_param_dropped_and_missing_filled_with_default():
    shift = get_effect("rgb_shift")()
    data = {
        "version": 1,
        "steps": [
            {"effect": "rgb_shift", "values": {"r_dx": 5, "bogus": 999}},
        ],
    }
    restored = pipeline_from_dict(data)
    values = restored.steps[0].values
    assert values["r_dx"] == 5
    assert "bogus" not in values
    # A param not provided keeps its default.
    assert values["b_dx"] == shift.default_values()["b_dx"]
    assert restored.steps[0].enabled is True  # default when omitted


def test_unknown_effect_raises():
    with pytest.raises(ValueError, match="unknown effect"):
        pipeline_from_dict({"steps": [{"effect": "no_such_effect"}]})


def test_future_version_raises():
    with pytest.raises(ValueError, match="unsupported preset version"):
        pipeline_from_dict({"version": SCHEMA_VERSION + 1, "steps": []})


@pytest.mark.parametrize(
    "bad",
    [
        [],                       # not an object
        {"version": 1},          # missing steps
        {"steps": "nope"},        # steps not a list
        {"steps": [42]},          # step not an object
        {"steps": [{}]},          # step missing effect
    ],
)
def test_malformed_documents_raise(bad):
    with pytest.raises(ValueError):
        pipeline_from_dict(bad)


def test_load_invalid_json_raises(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        load_pipeline(path)
