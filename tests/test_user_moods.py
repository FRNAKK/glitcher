"""User moods: validation at the disk boundary, atomic save, built-ins untouched, CLI."""

from __future__ import annotations

import json
import os

import pytest

from glitcher import pipeline_to_dict
from glitcher.cli import main
from glitcher.mood import (
    MOODS,
    format_recipe,
    generate_pipeline,
    mood_fingerprint,
    parse_recipe_full,
    recipe_mismatch,
)
from glitcher.user_moods import (
    MAX_FILE_BYTES,
    UserMoodDef,
    UserMoodError,
    all_moods,
    delete_user_mood,
    list_user_moods,
    load_user_mood,
    save_user_mood,
    validate_mood_data,
)


def make(**over) -> UserMoodDef:
    base = dict(
        id="mine",
        label="Mine",
        weights={"rgb_shift": 2.0, "scanlines": 1.0, "glow": 1.0},
        intensity=(0.2, 0.6),
        step_range=(1, 3),
    )
    return UserMoodDef(**{**base, **over})


def test_save_then_load_is_equal(tmp_path):
    saved = make()
    path = save_user_mood(saved, tmp_path)
    assert path == tmp_path / "mine.json"
    loaded = load_user_mood("mine", tmp_path)
    assert (loaded.id, loaded.label, loaded.weights) == (saved.id, saved.label, saved.weights)
    assert (loaded.intensity, loaded.step_range) == (saved.intensity, saved.step_range)
    assert [m.id for m in list_user_moods(tmp_path)] == ["mine"]
    assert not list(tmp_path.glob(".mood-*"))  # no temp leftovers


def test_overwrite_false_refuses(tmp_path):
    save_user_mood(make(), tmp_path)
    with pytest.raises(UserMoodError, match="already exists"):
        save_user_mood(make(label="Other"), tmp_path, overwrite=False)
    assert load_user_mood("mine", tmp_path).label == "Mine"


def test_corrupt_and_invalid_files_are_skipped(tmp_path):
    save_user_mood(make(), tmp_path)
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "list.json").write_text("[1]", encoding="utf-8")
    (tmp_path / "bin.json").write_bytes(b"\xff\xfe\x00")
    (tmp_path / "big.json").write_text(" " * (MAX_FILE_BYTES + 1), encoding="utf-8")
    assert [m.id for m in list_user_moods(tmp_path)] == ["mine"]


def test_id_inside_file_must_match_file_name(tmp_path):
    data = {"id": "other", "label": "x", "weights": {"glow": 1}, "intensity": [0, 1], "step_range": [1, 1]}
    (tmp_path / "mine.json").write_text(json.dumps(data), encoding="utf-8")
    assert list_user_moods(tmp_path) == []
    with pytest.raises(UserMoodError, match="does not match"):
        load_user_mood("mine", tmp_path)


@pytest.mark.parametrize("bad", ["../evil", "a/b", "", ".hidden", "UPPER", "x" * 41, "a.b", "a\x00b"])
def test_path_traversal_ids_rejected(tmp_path, bad):
    with pytest.raises(UserMoodError, match="mood id"):
        save_user_mood(make(id=bad), tmp_path)
    with pytest.raises(UserMoodError, match="mood id"):
        load_user_mood(bad, tmp_path)
    with pytest.raises(UserMoodError, match="mood id"):
        delete_user_mood(bad, tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "over, message",
    [
        ({"weights": {"glow": 0, "rgb_shift": 0}}, "above 0"),
        ({"weights": {"glow": -1}}, "between 0 and"),
        ({"weights": {"glow": float("nan")}}, "between 0 and"),
        ({"weights": {"glow": float("inf")}}, "between 0 and"),
        ({"weights": {"glow": True}}, "between 0 and"),
        ({"weights": {"glow": "2"}}, "between 0 and"),
        ({"weights": {"nope": 1}}, "non built-in"),
        ({"weights": {"custom_abc": 1}}, "non built-in"),
        ({"weights": {}}, "non-empty"),
        ({"intensity": (0.8, 0.2)}, "low <= high"),
        ({"intensity": (-0.1, 0.5)}, "low <= high"),
        ({"intensity": (0.0, 1.5)}, "low <= high"),
        ({"step_range": (3, 1)}, "step_range"),
        ({"step_range": (0, 2)}, "step_range"),
        ({"step_range": (1, 9)}, "step_range"),
        ({"step_range": (1, 4)}, "exceeds"),  # only 3 effects have weight
        ({"label": ""}, "label"),
        ({"label": "x" * 61}, "label"),
        ({"label": "a\nb"}, "control"),
    ],
)
def test_invalid_moods_are_rejected_with_clear_message(tmp_path, over, message):
    with pytest.raises(UserMoodError, match=message):
        save_user_mood(make(**over), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_bad_types_in_file_raise_user_mood_error_not_traceback():
    for data in (None, [], "x", {"id": "a", "label": "b", "weights": [], "intensity": 1, "step_range": 1}):
        with pytest.raises(UserMoodError):
            validate_mood_data(data)
    with pytest.raises(UserMoodError, match="two integers"):
        validate_mood_data(
            {"id": "a", "label": "b", "weights": {"glow": 1}, "intensity": [0, 1], "step_range": [1.5, 1]}
        )


def test_unknown_effect_in_file_is_dropped_on_load(tmp_path):
    data = {
        "id": "old", "label": "Old", "intensity": [0, 1], "step_range": [1, 1],
        "weights": {"glow": 1, "removed_effect": 3, "custom_x": 2},
    }
    (tmp_path / "old.json").write_text(json.dumps(data), encoding="utf-8")
    assert load_user_mood("old", tmp_path).weights == {"glow": 1.0}


def test_missing_and_delete(tmp_path):
    with pytest.raises(UserMoodError, match="no such mood"):
        load_user_mood("ghost", tmp_path)
    save_user_mood(make(), tmp_path)
    delete_user_mood("mine", tmp_path)
    delete_user_mood("mine", tmp_path)  # idempotent
    assert list_user_moods(tmp_path) == []
    assert list_user_moods(tmp_path / "nope") == []


def test_all_moods_adds_user_moods_without_touching_builtins(tmp_path):
    before = dict(MOODS)
    save_user_mood(make(), tmp_path)
    moods = all_moods(tmp_path)
    assert list(moods)[: len(before)] == list(before)
    assert "user_mine" in moods and "user_mine" not in MOODS
    assert MOODS == before
    assert all(moods[k] is v for k, v in before.items())


def test_user_mood_pipeline_respects_weights_and_step_range(tmp_path):
    save_user_mood(make(), tmp_path)
    moods = all_moods(tmp_path)
    for seed in range(20):
        p = generate_pipeline("user_mine", seed, moods=moods)
        assert 1 <= len(p.steps) <= 3
        assert {s.effect.name for s in p.steps} <= {"rgb_shift", "scanlines", "glow"}
    assert pipeline_to_dict(generate_pipeline("user_mine", 5, moods=moods)) == pipeline_to_dict(
        generate_pipeline("user_mine", 5, moods=moods)
    )


def test_unknown_user_mood_without_table_is_a_clear_error():
    with pytest.raises(ValueError, match="unknown mood 'user_mine'"):
        generate_pipeline("user_mine", 1)
    with pytest.raises(ValueError, match="unknown mood"):
        parse_recipe_full("user_mine:3")


def test_recipe_with_user_mood_resolves_against_table(tmp_path):
    save_user_mood(make(), tmp_path)
    r = parse_recipe_full("user_mine:3:0.1-0.5", all_moods(tmp_path))
    assert (r.mood_id, r.seed, r.intensity, r.fingerprint) == ("user_mine", 3, (0.1, 0.5), None)


def test_recipe_carries_mood_hash_and_warns_when_mood_changed(tmp_path):
    save_user_mood(make(), tmp_path)
    moods = all_moods(tmp_path)
    text = format_recipe("user_mine", 3, (0.2, 0.6), moods)
    assert text.startswith("user_mine@") and text.endswith(":3:0.2-0.6")
    recipe = parse_recipe_full(text, moods)
    assert recipe.mood_id == "user_mine" and recipe_mismatch(recipe, moods) is None
    assert recipe_mismatch(parse_recipe_full("user_mine:3", moods), moods) is None  # old recipe
    save_user_mood(make(weights={"rgb_shift": 1.0, "scanlines": 5.0, "glow": 1.0}), tmp_path)
    assert "changed" in recipe_mismatch(recipe, all_moods(tmp_path))
    assert format_recipe("subtle_vhs", 1, None, moods) == "subtle_vhs:1"  # built-ins: no hash


def test_weight_order_in_json_does_not_change_the_pipeline(tmp_path):
    a = {"id": "a", "label": "A", "intensity": [0, 1], "step_range": [2, 2],
         "weights": {"glow": 1, "rgb_shift": 1, "scanlines": 1}}
    b = {**a, "id": "b", "weights": {"scanlines": 1, "glow": 1, "rgb_shift": 1}}
    for d in (a, b):
        (tmp_path / f"{d['id']}.json").write_text(json.dumps(d), encoding="utf-8")
    moods = all_moods(tmp_path)
    assert pipeline_to_dict(generate_pipeline("user_a", 9, moods=moods)) == pipeline_to_dict(
        generate_pipeline("user_b", 9, moods=moods)
    )
    assert mood_fingerprint(moods["user_a"]) == mood_fingerprint(moods["user_b"])


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs mkfifo")
def test_fifo_and_symlink_are_refused_without_blocking(tmp_path):
    save_user_mood(make(), tmp_path)
    os.mkfifo(tmp_path / "x.json")
    (tmp_path / "link.json").symlink_to(tmp_path / "mine.json")
    assert [m.id for m in list_user_moods(tmp_path)] == ["mine"]
    with pytest.raises(UserMoodError, match="regular file"):
        load_user_mood("x", tmp_path)
    with pytest.raises(UserMoodError):
        load_user_mood("link", tmp_path)


def test_file_count_is_capped(tmp_path, monkeypatch):
    import glitcher.user_moods as um

    monkeypatch.setattr(um, "MAX_USER_MOOD_FILES", 3)
    for i in range(6):
        save_user_mood(make(id=f"m{i}", label=f"M{i}"), tmp_path)
    assert len(list_user_moods(tmp_path)) == 3


def test_unchanged_files_are_not_reparsed(tmp_path, monkeypatch):
    import glitcher.user_moods as um

    save_user_mood(make(), tmp_path)
    list_user_moods(tmp_path)
    calls = []
    real = um._load_path
    monkeypatch.setattr(um, "_load_path", lambda p: calls.append(p) or real(p))
    list_user_moods(tmp_path)
    assert calls == []
    save_user_mood(make(label="Changed label"), tmp_path)
    assert list_user_moods(tmp_path)[0].label == "Changed label"
    assert len(calls) == 1


def test_cli_generate_with_user_mood(tmp_path, monkeypatch):
    from PIL import Image

    import glitcher.user_moods as um

    monkeypatch.setattr(um, "DEFAULT_USER_MOODS_DIR", tmp_path / "moods")
    save_user_mood(make())
    src = tmp_path / "in.png"
    Image.fromarray(__import__("numpy").full((24, 24, 3), 90, "uint8")).save(src)
    out = tmp_path / "out.png"
    assert main(["generate", str(src), str(out), "--mood", "user_mine", "--seed", "4"]) == 0
    assert out.exists()
    assert main(["generate", str(src), str(tmp_path / "x.png"), "--mood", "user_nope"]) == 2


def test_cli_intensity_flag(tmp_path, capsys):
    from PIL import Image

    import numpy as np

    src = tmp_path / "in.png"
    Image.fromarray(np.full((24, 24, 3), 90, "uint8")).save(src)
    args = ["generate", str(src), str(tmp_path / "o.png"), "--mood", "subtle_vhs", "--seed", "3"]
    assert main([*args, "--intensity", "0.1-0.2"]) == 0
    assert "subtle_vhs:3:0.1-0.2" in capsys.readouterr().err
    for bad in ("2-3", "0.5", "a-b", "0.6-0.2"):
        assert main([*args, "--intensity", bad]) == 2


def test_intensity_lowers_normal_params_on_average():
    from glitcher.base import FloatParam, IntParam

    def mean_normal(intensity):
        vals = []
        for seed in range(50):
            for step in generate_pipeline("full_random", seed, intensity=intensity).steps:
                for p in step.effect.params:
                    if isinstance(p, (IntParam, FloatParam)) and p.intensity == "normal" and p.min >= 0:
                        vals.append((step.values[p.name] - p.min) / (p.max - p.min))
        return sum(vals) / len(vals)

    assert mean_normal((0.0, 0.2)) < mean_normal((0.8, 1.0)) - 0.3
