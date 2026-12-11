"""Animation: one document in, one document per frame out."""

from __future__ import annotations

import numpy as np
import pytest

import glitcher.effects  # noqa: F401 — registers the effects used below
from glitcher.animate import (
    AnimationSpec,
    animatable_params,
    frame_documents,
    has_animatable_seed,
)
from glitcher.canvas import Document, Layer
from glitcher.pipeline import Pipeline, PipelineStep
from glitcher.registry import get_effect


def _doc(effect_name: str = "film_grain") -> Document:
    effect = get_effect(effect_name)()
    source = np.full((8, 12, 4), 128, dtype=np.uint8)
    layer = Layer(source=source, pipeline=Pipeline(steps=[PipelineStep.from_effect(effect)]))
    return Document.from_layer(layer)


def test_reseed_advances_every_seed_one_step_per_frame():
    doc = _doc()
    base = doc.layers[0].pipeline.steps[0].values["seed"]
    frames = frame_documents(doc, AnimationSpec(frames=4, mode="reseed"))
    seeds = [f.layers[0].pipeline.steps[0].values["seed"] for f in frames]
    assert seeds == [base, base + 1, base + 2, base + 3]


def test_reseed_leaves_the_original_document_untouched():
    doc = _doc()
    before = dict(doc.layers[0].pipeline.steps[0].values)
    frame_documents(doc, AnimationSpec(frames=3, mode="reseed"))
    assert doc.layers[0].pipeline.steps[0].values == before


def test_frames_share_pixels_rather_than_copying_them():
    doc = _doc()
    frames = frame_documents(doc, AnimationSpec(frames=5, mode="reseed"))
    assert all(f.layers[0].source is doc.layers[0].source for f in frames)


def test_param_sweep_walks_from_start_to_end():
    doc = _doc()
    spec = AnimationSpec(
        frames=3, mode="param", layer_id=doc.layers[0].id, param="amount", start=0.0, end=1.0
    )
    values = [f.layers[0].pipeline.steps[0].values["amount"] for f in frame_documents(doc, spec)]
    assert values == pytest.approx([0.0, 0.5, 1.0])


def test_pingpong_returns_to_the_start_for_a_seamless_loop():
    doc = _doc()
    spec = AnimationSpec(
        frames=5,
        mode="param",
        pingpong=True,
        layer_id=doc.layers[0].id,
        param="amount",
        start=0.0,
        end=1.0,
    )
    values = [f.layers[0].pipeline.steps[0].values["amount"] for f in frame_documents(doc, spec)]
    assert values == pytest.approx([0.0, 0.5, 1.0, 0.5, 0.0])


def test_sweeping_an_int_param_stays_integral():
    doc = _doc("pixel_sort")
    spec = AnimationSpec(
        frames=3, mode="param", layer_id=doc.layers[0].id, param="threshold", start=0, end=100
    )
    values = [f.layers[0].pipeline.steps[0].values["threshold"] for f in frame_documents(doc, spec)]
    assert values == [0, 50, 100] and all(isinstance(v, int) for v in values)


def test_a_sweep_only_touches_the_named_layer():
    doc = _doc()
    other = Layer(source=np.zeros((8, 12, 4), dtype=np.uint8), pipeline=Pipeline(steps=[]))
    doc = Document(layers=[doc.layers[0], other], width=12, height=8)
    spec = AnimationSpec(
        frames=2, mode="param", layer_id=doc.layers[0].id, param="amount", start=0.0, end=1.0
    )
    assert all(f.layers[1].pipeline.steps == [] for f in frame_documents(doc, spec))


def test_sweeping_an_unknown_parameter_is_an_error():
    doc = _doc()
    spec = AnimationSpec(frames=2, mode="param", layer_id=doc.layers[0].id, param="nope")
    with pytest.raises(ValueError, match="no parameter"):
        frame_documents(doc, spec)


@pytest.mark.parametrize("kwargs", [{"frames": 1}, {"fps": 0}, {"mode": "wat"}])
def test_invalid_specs_are_rejected_up_front(kwargs):
    with pytest.raises(ValueError):
        AnimationSpec(**kwargs)


def test_has_animatable_seed_reports_what_reseed_can_move():
    assert has_animatable_seed(_doc())
    assert not has_animatable_seed(_doc("solarize"))


def test_animatable_params_skips_non_numeric_knobs():
    step = PipelineStep.from_effect(get_effect("solarize")())
    names = [p.name for p in animatable_params(step)]
    assert "threshold" in names and "per_channel" not in names


# ------------------------------------------------------------------ tracks

from glitcher.animate import MAX_FRAMES, AnimTrack, parse_track, wave_value  # noqa: E402


def _w(wave, n, **kw):
    return [wave_value(wave, i, n, **kw) for i in range(n)]


def test_wave_shapes_at_known_values():
    assert _w("sine", 4) == pytest.approx([0.0, 0.5, 1.0, 0.5])
    assert _w("triangle", 4) == pytest.approx([0.0, 0.5, 1.0, 0.5])
    assert _w("saw", 4) == pytest.approx([0.0, 0.25, 0.5, 0.75])
    assert _w("linear", 3) == pytest.approx([0.0, 0.5, 1.0])
    assert _w("sine", 8, cycles=2) == pytest.approx([0, 0.5, 1, 0.5, 0, 0.5, 1, 0.5])


@pytest.mark.parametrize("wave", ["sine", "triangle", "saw", "noise", "random"])
def test_waves_stay_in_unit_range_and_are_deterministic(wave):
    a = _w(wave, 50, cycles=3, seed=7)
    assert a == _w(wave, 50, cycles=3, seed=7)
    assert all(0.0 <= v <= 1.0 for v in a)


@pytest.mark.parametrize("wave", ["sine", "triangle", "saw", "noise"])
def test_periodic_waves_loop_without_a_jump(wave):
    n = 40
    # the frame after the last one is frame 0 again
    assert wave_value(wave, n, n, cycles=3, seed=1) == pytest.approx(
        wave_value(wave, 0, n, cycles=3, seed=1)
    )


def test_noise_is_smooth_and_random_is_not():
    smooth = _w("noise", 200, cycles=4, seed=3)
    assert max(abs(a - b) for a, b in zip(smooth, smooth[1:])) < 0.1
    assert _w("random", 20, seed=1) != _w("random", 20, seed=2)


def test_track_sweeps_a_sine_onto_the_param_range():
    doc = _doc()
    track = AnimTrack(0, "amount", "sine", 0.0, 1.0)
    spec = AnimationSpec(frames=4, mode="tracks", layer_id=doc.layers[0].id, tracks=(track,))
    values = [f.layers[0].pipeline.steps[0].values["amount"] for f in frame_documents(doc, spec)]
    assert values == pytest.approx([0.0, 0.5, 1.0, 0.5])


def test_tracks_combine_with_reseed():
    doc = _doc()
    base = doc.layers[0].pipeline.steps[0].values["seed"]
    track = AnimTrack(0, "amount", "saw", 0.0, 1.0)
    spec = AnimationSpec(frames=4, mode="reseed", layer_id=doc.layers[0].id, tracks=(track,))
    vals = [f.layers[0].pipeline.steps[0].values for f in frame_documents(doc, spec)]
    assert [v["seed"] for v in vals] == [base + i for i in range(4)]
    assert [v["amount"] for v in vals] == pytest.approx([0, 0.25, 0.5, 0.75])


def test_two_tracks_on_two_params():
    doc = _doc()
    t1 = AnimTrack(0, "amount", "linear", 0.0, 1.0)
    t2 = AnimTrack(0, "seed", "linear", 0, 10)
    spec = AnimationSpec(frames=3, mode="tracks", layer_id=doc.layers[0].id, tracks=(t1, t2))
    vals = [f.layers[0].pipeline.steps[0].values for f in frame_documents(doc, spec)]
    assert [v["seed"] for v in vals] == [0, 5, 10]
    assert [v["amount"] for v in vals] == pytest.approx([0, 0.5, 1])


def test_track_values_are_clamped_and_original_untouched():
    doc = _doc()
    before = dict(doc.layers[0].pipeline.steps[0].values)
    track = AnimTrack(0, "amount", "linear", -50.0, 50.0)
    spec = AnimationSpec(frames=3, mode="tracks", layer_id=doc.layers[0].id, tracks=(track,))
    vals = [f.layers[0].pipeline.steps[0].values["amount"] for f in frame_documents(doc, spec)]
    p = next(p for p in doc.layers[0].pipeline.steps[0].effect.params if p.name == "amount")
    assert all(p.min <= v <= p.max for v in vals)
    assert doc.layers[0].pipeline.steps[0].values == before


def test_frame_extremes_two_and_max():
    doc = _doc()
    track = AnimTrack(0, "amount", "sine")
    for n in (2, MAX_FRAMES):
        spec = AnimationSpec(frames=n, mode="tracks", layer_id=doc.layers[0].id, tracks=(track,))
        assert len(frame_documents(doc, spec)) == n
    with pytest.raises(ValueError, match="frames"):
        AnimationSpec(frames=1, mode="tracks", tracks=(track,))
    with pytest.raises(ValueError, match="frames"):
        AnimationSpec(frames=MAX_FRAMES + 1)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"wave": "zigzag"},
        {"cycles": 0},
        {"cycles": 1.5},
        {"cycles": 10_000},
        {"start": float("nan")},
        {"end": float("inf")},
        {"start": "a"},
        {"param": ""},
    ],
)
def test_malformed_tracks_are_rejected(kwargs):
    base = {"step_index": 0, "param": "amount"}
    with pytest.raises(ValueError):
        AnimTrack(**{**base, **kwargs})


def test_malformed_specs_with_tracks():
    with pytest.raises(ValueError, match="at least one track"):
        AnimationSpec(mode="tracks")
    with pytest.raises(ValueError, match="AnimTrack"):
        AnimationSpec(mode="tracks", tracks=({"param": "x"},))
    doc = _doc()
    with pytest.raises(ValueError, match="need a layer"):
        frame_documents(doc, AnimationSpec(mode="tracks", tracks=(AnimTrack(0, "amount"),)))
    bad = AnimationSpec(
        mode="tracks", layer_id=doc.layers[0].id, tracks=(AnimTrack(5, "amount"),)
    )
    with pytest.raises(ValueError, match="no step"):
        frame_documents(doc, bad)


def test_parse_track():
    t = parse_track("2:amount:sine:0:1:3:9", "L")
    assert t == AnimTrack(1, "amount", "sine", 0.0, 1.0, 3, 9, "L")
    assert parse_track("1:amount:noise") == AnimTrack(0, "amount", "noise")
    for bad in ("amount", "1:amount", "x:amount:sine", "1:amount:sine:0", "1:a:sine:0:1:x", "1:a:wat"):
        with pytest.raises(ValueError):
            parse_track(bad)


def test_legacy_param_spec_is_unchanged_by_the_track_engine():
    doc = _doc()
    spec = AnimationSpec(
        frames=7, mode="param", pingpong=True, layer_id=doc.layers[0].id,
        param="amount", start=0.1, end=0.9,
    )
    got = [f.layers[0].pipeline.steps[0].values["amount"] for f in frame_documents(doc, spec)]
    ref = [0.1 + 0.8 * (1.0 - abs(2.0 * (i / 6) - 1.0)) for i in range(7)]
    assert got == ref  # exact: the old formula, bit for bit


def _cli_inputs(tmp_path):
    from PIL import Image

    from glitcher.serialize import save_pipeline

    Image.fromarray(np.full((16, 24, 3), 90, dtype=np.uint8)).save(tmp_path / "in.png")
    pipe = Pipeline(steps=[PipelineStep.from_effect(get_effect("film_grain")())])
    save_pipeline(pipe, tmp_path / "p.json")
    return tmp_path / "in.png", tmp_path / "p.json"


def test_cli_animate_with_repeated_tracks(tmp_path):
    from glitcher.cli import main

    img, preset = _cli_inputs(tmp_path)
    out = tmp_path / "out.gif"
    code = main(["animate", str(img), str(out), "--preset", str(preset), "--frames", "4",
                 "--track", "1:amount:sine", "--track", "1:seed:random:0:100:1:5", "--reseed"])
    assert code == 0 and out.exists()


def test_cli_animate_bad_track_is_a_clean_error(tmp_path, capsys):
    from glitcher.cli import main

    img, preset = _cli_inputs(tmp_path)
    args = ["animate", str(img), str(tmp_path / "o.gif"), "--preset", str(preset), "--frames", "3"]
    assert main(args + ["--track", "1:amount:zigzag"]) != 0
    assert "unknown wave" in capsys.readouterr().err
    assert main(args + ["--track", "nope"]) != 0
    assert "bad track" in capsys.readouterr().err
    assert main(args + ["--reseed"]) != 0
    assert main(args + ["--track", "1:amount:sine", "--param", "1:amount"]) != 0


def test_track_validates_step_index_and_seed_types():
    for kwargs in ({"step_index": 1.5}, {"step_index": "0"}, {"step_index": -1}, {"seed": 1.5}, {"seed": True}):
        with pytest.raises(ValueError):
            AnimTrack(**{"step_index": 0, "param": "amount", **kwargs})


def test_spec_with_tracks_none_means_no_tracks():
    assert AnimationSpec(tracks=None).tracks == ()


def test_parse_track_defaults_to_the_params_own_range():
    pipe = _doc("pixel_sort").layers[0].pipeline
    t = parse_track("1:threshold:sine", None, pipe)
    p = next(p for p in pipe.steps[0].effect.params if p.name == "threshold")
    assert (t.start, t.end) == (float(p.min), float(p.max))
    assert parse_track("1:threshold:sine:5:9", None, pipe).start == 5.0


def test_parse_track_step_errors_are_clear():
    pipe = _doc().layers[0].pipeline
    with pytest.raises(ValueError, match="numbered from 1"):
        parse_track("0:amount:sine", None, pipe)
    with pytest.raises(ValueError, match="no step 3"):
        parse_track("3:amount:sine", None, pipe)
    with pytest.raises(ValueError, match="no parameter"):
        parse_track("1:nope:sine", None, pipe)


def test_cli_rejects_ignored_options(tmp_path, capsys):
    from glitcher.cli import main

    img, preset = _cli_inputs(tmp_path)
    args = ["animate", str(img), str(tmp_path / "o.gif"), "--preset", str(preset), "--frames", "3"]
    assert main(args + ["--track", "1:amount:sine", "--from", "0"]) != 0
    assert "--from/--to" in capsys.readouterr().err
    assert main(args + ["--track", "1:amount:sine", "--pingpong"]) != 0
    assert "--pingpong" in capsys.readouterr().err
    assert main(args + ["--track", "1:amount:linear", "--pingpong"]) == 0
