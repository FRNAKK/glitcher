"""generate_pipeline: deterministic given (mood, seed), stays within mood weights."""

from __future__ import annotations

import pytest

from glitcher import pipeline_to_dict
from glitcher.mood import MOODS, format_recipe, generate_pipeline, parse_recipe


@pytest.mark.parametrize("mood_id", sorted(MOODS))
def test_same_seed_and_mood_is_deterministic(mood_id):
    a = generate_pipeline(mood_id, seed=123)
    b = generate_pipeline(mood_id, seed=123)
    assert pipeline_to_dict(a) == pipeline_to_dict(b)


def test_different_seeds_usually_differ():
    signatures = {
        tuple(step.effect.name for step in generate_pipeline("full_random", seed=s).steps)
        for s in range(20)
    }
    assert len(signatures) > 1


@pytest.mark.parametrize("mood_id", sorted(MOODS))
def test_every_step_has_nonzero_weight_in_its_mood(mood_id):
    mood = MOODS[mood_id]
    for seed in range(10):
        pipeline = generate_pipeline(mood_id, seed=seed)
        for step in pipeline.steps:
            assert mood.weights.get(step.effect.name, 0) > 0


def test_step_count_within_range():
    for seed in range(30):
        pipeline = generate_pipeline("full_random", seed=seed)
        assert 2 <= len(pipeline.steps) <= 5


def test_channel_swap_never_gets_identity_order():
    hit_channel_swap = False
    for seed in range(200):
        pipeline = generate_pipeline("cyberpunk_neon", seed=seed)
        for step in pipeline.steps:
            if step.effect.name == "channel_swap":
                hit_channel_swap = True
                assert step.values["order"] != "RGB"
    assert hit_channel_swap  # sanity: the mood does select it sometimes


def test_recipe_round_trip():
    text = format_recipe("dreamy_analog", 4242)
    assert text == "dreamy_analog:4242"
    assert parse_recipe(text) == ("dreamy_analog", 4242)


def test_parse_recipe_rejects_unknown_mood():
    with pytest.raises(ValueError, match="unknown mood"):
        parse_recipe("not_a_mood:1")


def test_parse_recipe_rejects_non_integer_seed():
    with pytest.raises(ValueError, match="integer"):
        parse_recipe("full_random:not-a-number")


def test_parse_recipe_rejects_malformed_text():
    with pytest.raises(ValueError, match="mood_id:seed"):
        parse_recipe("full_random")


def test_unknown_mood_raises():
    with pytest.raises(ValueError, match="unknown mood"):
        generate_pipeline("not_a_mood", seed=1)


# Hashes taken from the code before the user-mood/intensity work: built-in
# (mood, seed) recipes must keep producing the very same pipeline.
_GOLDEN = {
    ("corrupted_chaotic", 0): "f87bb0fd52bc", ("corrupted_chaotic", 7): "632000189c3c",
    ("corrupted_chaotic", 123): "b510e559e72d", ("cyberpunk_neon", 0): "430cfb023e40",
    ("cyberpunk_neon", 7): "27e99db11d8d", ("cyberpunk_neon", 123): "03eb21f83f00",
    ("dreamy_analog", 0): "24530fe0d74b", ("dreamy_analog", 7): "eb8f18eef378",
    ("dreamy_analog", 123): "e6fb8eec8633", ("full_random", 0): "7ed3c69fc7b6",
    ("full_random", 7): "a16de674cb77", ("full_random", 123): "04fc23591e92",
    ("subtle_vhs", 0): "0294f7399e49", ("subtle_vhs", 7): "f1ee8554163c",
    ("subtle_vhs", 123): "0ddb3bfffb07",
}


@pytest.mark.parametrize(("mood_id", "seed"), sorted(_GOLDEN))
def test_builtin_recipes_are_unchanged(mood_id, seed):
    import hashlib
    import json

    blob = json.dumps(pipeline_to_dict(generate_pipeline(mood_id, seed)), sort_keys=True)
    assert hashlib.sha1(blob.encode()).hexdigest()[:12] == _GOLDEN[(mood_id, seed)]


def test_recipe_roundtrip_with_intensity():
    from glitcher.mood import Recipe, parse_recipe_full

    text = format_recipe("subtle_vhs", 9, (0.2, 0.6))
    assert text == "subtle_vhs:9:0.2-0.6"
    assert parse_recipe_full(text) == Recipe("subtle_vhs", 9, (0.2, 0.6))
    assert parse_recipe_full("subtle_vhs:9") == Recipe("subtle_vhs", 9, None)
    assert parse_recipe(text) == ("subtle_vhs", 9)
    with pytest.raises(ValueError, match="intensity"):
        parse_recipe_full("subtle_vhs:9:0.9-0.1")


def test_every_slider_position_survives_the_recipe_round_trip():
    from glitcher.mood import intensity_window, parse_recipe_full

    for pos in range(101):
        window = intensity_window(pos / 100)
        assert parse_recipe_full(format_recipe("full_random", 1, window)).intensity == window


@pytest.mark.parametrize("pair", [(1e-05, 0.5), (0.1 + 0.2, 0.7000000000000001), (0.0, 1.0), (1 / 3, 2 / 3)])
def test_arbitrary_floats_round_trip_exactly(pair):
    from glitcher.mood import parse_recipe_full

    assert parse_recipe_full(format_recipe("full_random", 1, pair)).intensity == pair


@pytest.mark.parametrize("bad", ["nan-1", "inf-1", "-0.1-0.5", "0.5", "1e400-1", "0.2-0.6-0.9", ""])
def test_malformed_intensity_is_rejected(bad):
    from glitcher.mood import parse_intensity

    with pytest.raises(ValueError, match="intensity"):
        parse_intensity(bad)
