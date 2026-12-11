"""Custom effects: add/list/load/delete round-trips, plus building and
registering the dynamic effect class they produce.
"""

from __future__ import annotations

import numpy as np
import pytest

from glitcher import Pipeline, PipelineStep, get_effect
from glitcher.custom_effects import (
    add_custom_effect,
    build_effect_class,
    delete_custom_effect,
    list_custom_effects,
    load_custom_effect,
    register_all_custom_effects,
    register_custom_effect,
)
from glitcher.registry import is_registered, unregister_effect


def _sample_sub_pipeline() -> Pipeline:
    shift = get_effect("rgb_shift")()
    scan = get_effect("scanlines")()
    step_a = PipelineStep(effect=shift, values={**shift.default_values(), "r_dx": 17})
    step_b = PipelineStep(effect=scan, values=scan.default_values())
    return Pipeline(steps=[step_a, step_b])


@pytest.fixture
def _cleanup_registry():
    registered: list[str] = []
    yield registered
    for name in registered:
        unregister_effect(name)


def test_add_then_list_includes_it(tmp_path):
    definition = add_custom_effect("My Combo", "A test combo.", _sample_sub_pipeline(), base_dir=tmp_path)

    listed = list_custom_effects(base_dir=tmp_path)
    assert [d.id for d in listed] == [definition.id]


def test_no_thumbnail_given_leaves_thumb_path_none(tmp_path):
    definition = add_custom_effect("My Combo", "desc", _sample_sub_pipeline(), base_dir=tmp_path)
    assert definition.thumb_path is None
    assert list_custom_effects(base_dir=tmp_path)[0].thumb_path is None


def test_thumbnail_is_saved_and_reloaded(tmp_path):
    thumb = np.zeros((4, 4, 4), dtype=np.uint8)
    thumb[..., 3] = 255
    definition = add_custom_effect(
        "My Combo", "desc", _sample_sub_pipeline(), thumbnail=thumb, base_dir=tmp_path
    )

    assert definition.thumb_path is not None
    assert definition.thumb_path.exists()

    reloaded = load_custom_effect(definition.id, base_dir=tmp_path)
    assert reloaded.thumb_path == definition.thumb_path

    listed = list_custom_effects(base_dir=tmp_path)
    assert listed[0].thumb_path == definition.thumb_path


def test_delete_removes_the_thumbnail_too(tmp_path):
    thumb = np.zeros((4, 4, 4), dtype=np.uint8)
    thumb[..., 3] = 255
    definition = add_custom_effect(
        "My Combo", "desc", _sample_sub_pipeline(), thumbnail=thumb, base_dir=tmp_path
    )
    thumb_path = definition.thumb_path

    delete_custom_effect(definition.id, base_dir=tmp_path)

    assert not thumb_path.exists()


def test_blank_description_falls_back_to_a_default(tmp_path):
    definition = add_custom_effect("My Combo", "", _sample_sub_pipeline(), base_dir=tmp_path)
    assert definition.description


def test_load_custom_effect_preserves_sub_pipeline(tmp_path):
    definition = add_custom_effect("My Combo", "desc", _sample_sub_pipeline(), base_dir=tmp_path)

    restored = load_custom_effect(definition.id, base_dir=tmp_path)

    assert [s.effect.name for s in restored.sub_pipeline.steps] == ["rgb_shift", "scanlines"]
    assert restored.sub_pipeline.steps[0].values["r_dx"] == 17


def test_delete_custom_effect_removes_it(tmp_path):
    definition = add_custom_effect("My Combo", "desc", _sample_sub_pipeline(), base_dir=tmp_path)

    delete_custom_effect(definition.id, base_dir=tmp_path)

    assert list_custom_effects(base_dir=tmp_path) == []


def test_build_effect_class_flattens_and_prefixes_params(tmp_path, _cleanup_registry):
    definition = add_custom_effect("My Combo", "desc", _sample_sub_pipeline(), base_dir=tmp_path)

    cls = build_effect_class(definition)

    names = [p.name for p in cls.params]
    assert names == [
        "s0_r_dx", "s0_r_dy", "s0_g_dx", "s0_g_dy", "s0_b_dx", "s0_b_dy",
        "s1_period", "s1_strength", "s1_orientation", "s1_tint",
    ]
    # help text carried over unchanged (documentation-completeness relies on this)
    assert all(p.help for p in cls.params)
    assert cls.description == "desc"


def test_built_effect_matches_manually_chaining_sub_effects(tmp_path, rgba_image, _cleanup_registry):
    sub_pipeline = _sample_sub_pipeline()
    definition = add_custom_effect("My Combo", "desc", sub_pipeline, base_dir=tmp_path)
    cls = build_effect_class(definition)

    instance = cls()
    values = instance.default_values()
    result = instance.apply(rgba_image, values)

    expected = sub_pipeline.apply(rgba_image)
    assert np.array_equal(result, expected)
    assert result.shape == rgba_image.shape
    assert result.dtype == rgba_image.dtype
    assert result is not rgba_image


def test_register_custom_effect_is_usable_via_registry(tmp_path, _cleanup_registry):
    definition = add_custom_effect("My Combo", "desc", _sample_sub_pipeline(), base_dir=tmp_path)
    _cleanup_registry.append(definition.name)

    register_custom_effect(definition)

    assert is_registered(definition.name)
    assert get_effect(definition.name).label == "My Combo"


def test_register_custom_effect_twice_is_a_noop(tmp_path, _cleanup_registry):
    definition = add_custom_effect("My Combo", "desc", _sample_sub_pipeline(), base_dir=tmp_path)
    _cleanup_registry.append(definition.name)

    first = register_custom_effect(definition)
    second = register_custom_effect(definition)

    assert first is second


def test_register_all_custom_effects_loads_everything_on_disk(tmp_path, _cleanup_registry):
    a = add_custom_effect("Combo A", "desc", _sample_sub_pipeline(), base_dir=tmp_path)
    b = add_custom_effect("Combo B", "desc", _sample_sub_pipeline(), base_dir=tmp_path)
    _cleanup_registry.extend([a.name, b.name])

    register_all_custom_effects(base_dir=tmp_path)

    assert is_registered(a.name)
    assert is_registered(b.name)


def test_register_all_custom_effects_on_missing_dir_is_a_noop(tmp_path):
    register_all_custom_effects(base_dir=tmp_path / "does_not_exist")


def test_register_all_handles_a_custom_effect_nesting_another(tmp_path, _cleanup_registry):
    """A custom effect may contain another custom effect (the editor's menu
    lists both). Startup used to parse every definition before registering
    any, so the nested one always failed with "unknown effect" — a crash
    before the window opened."""
    inner = add_custom_effect("Inner", "inner", _sample_sub_pipeline(), base_dir=tmp_path)
    inner_cls = register_custom_effect(inner)
    outer_pipeline = Pipeline(steps=[PipelineStep(effect=inner_cls(), values=inner_cls().default_values())])
    outer = add_custom_effect("Outer", "outer", outer_pipeline, base_dir=tmp_path)
    unregister_effect(inner.name)  # a fresh process: nothing registered yet
    _cleanup_registry.extend([inner.name, outer.name])

    register_all_custom_effects(tmp_path)

    assert is_registered(inner.name) and is_registered(outer.name)


def test_a_corrupt_definition_is_skipped_not_fatal(tmp_path, _cleanup_registry):
    good = add_custom_effect("Good", "fine", _sample_sub_pipeline(), base_dir=tmp_path)
    _cleanup_registry.append(good.name)
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "stale.json").write_text(
        '{"id": "stale", "name": "custom_stale", "label": "Stale", "description": "",'
        ' "created_at": "2026-01-01T00:00:00", "pipeline": {"steps": [{"effect": "no_such_effect", "values": {}}]}}',
        encoding="utf-8",
    )

    register_all_custom_effects(tmp_path)

    assert is_registered(good.name)
    assert [d.name for d in list_custom_effects(tmp_path)] == [good.name]
