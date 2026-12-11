"""CLI A3: list-effects, describe, generate, variations, non-destructive output, exit codes."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest
from PIL import Image

from glitcher import Pipeline, PipelineStep, get_effect, save_pipeline
from glitcher.cli import main


def _write_png(path, size=(8, 8)):
    arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    arr[..., 0] = 200
    Image.fromarray(arr, mode="RGB").save(path)
    return path


def _preset(path, effect="channel_swap"):
    save_pipeline(Pipeline(steps=[PipelineStep.from_effect(get_effect(effect)())]), path)
    return path


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_apply_never_overwrites_without_flag(tmp_path):
    preset, src = _preset(tmp_path / "p.json"), _write_png(tmp_path / "in.png")
    dest = tmp_path / "out.png"
    dest.write_bytes(b"precious")

    assert main(["apply", str(preset), str(src), str(dest)]) == 0
    assert dest.read_bytes() == b"precious"
    assert (tmp_path / "out_1.png").exists()
    assert main(["apply", str(preset), str(src), str(dest), "--overwrite"]) == 0
    assert dest.read_bytes() != b"precious"


def test_apply_quality_and_max_side(tmp_path):
    preset, src = _preset(tmp_path / "p.json"), _write_png(tmp_path / "in.png", size=(32, 16))
    dest = tmp_path / "out.jpg"

    assert main(["apply", str(preset), str(src), str(dest), "--quality", "30", "--max-side", "8"]) == 0
    assert Image.open(dest).size == (8, 4)


@pytest.mark.parametrize("flags", [["--quality", "0"], ["--quality", "101"], ["--max-side", "0"]])
def test_apply_invalid_flags_exit_2(tmp_path, capsys, flags):
    preset, src = _preset(tmp_path / "p.json"), _write_png(tmp_path / "in.png")
    assert main(["apply", str(preset), str(src), str(tmp_path / "o.png"), *flags]) == 2
    err = capsys.readouterr().err
    assert "glitcher:" in err and "Traceback" not in err
    assert not (tmp_path / "o.png").exists()


def test_apply_missing_source_exits_2(tmp_path):
    preset = _preset(tmp_path / "p.json")
    assert main(["apply", str(preset), str(tmp_path / "nope.png"), str(tmp_path / "o.png")]) == 2


def test_batch_folder_collision_keeps_original(tmp_path):
    preset = _preset(tmp_path / "p.json")
    folder = tmp_path / "photos"
    folder.mkdir()
    _write_png(folder / "a.png")
    (folder / "notes.txt").write_text("not an image")
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    existing = out_dir / "a_glitched.png"
    existing.write_bytes(b"precious")
    before = (_sha(existing), existing.stat().st_mtime_ns)

    assert main(["batch", str(preset), str(folder), "-o", str(out_dir)]) == 0
    assert (_sha(existing), existing.stat().st_mtime_ns) == before
    assert (out_dir / "a_glitched_1.png").exists()


def test_batch_recursive(tmp_path):
    preset = _preset(tmp_path / "p.json")
    folder = tmp_path / "photos"
    (folder / "sub").mkdir(parents=True)
    _write_png(folder / "a.png")
    _write_png(folder / "sub" / "b.png")
    flat, deep = tmp_path / "flat", tmp_path / "deep"

    assert main(["batch", str(preset), str(folder), "-o", str(flat)]) == 0
    assert [p.name for p in flat.iterdir()] == ["a_glitched.png"]
    assert main(["batch", str(preset), str(folder), "-o", str(deep), "--recursive"]) == 0
    assert sorted(p.name for p in deep.iterdir()) == ["a_glitched.png", "b_glitched.png"]


def test_batch_partial_failure_exits_1(tmp_path):
    preset, good = _preset(tmp_path / "p.json"), _write_png(tmp_path / "good.png")
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a png")
    assert main(["batch", str(preset), str(good), str(bad), "-o", str(tmp_path / "o")]) == 1


def test_batch_traversal_suffix_exits_2(tmp_path):
    preset, src = _preset(tmp_path / "p.json"), _write_png(tmp_path / "in.png")
    out = tmp_path / "o"
    assert main(["batch", str(preset), str(src), "-o", str(out), "--suffix", "/../x"]) == 2
    assert not list(tmp_path.rglob("*x*.png"))


def test_batch_quality_out_of_range_exits_2(tmp_path):
    preset, src = _preset(tmp_path / "p.json"), _write_png(tmp_path / "in.png")
    assert main(["batch", str(preset), str(src), "-o", str(tmp_path / "o"), "--quality", "500"]) == 2


def test_list_effects_text_and_json(capsys):
    assert main(["list-effects"]) == 0
    text = capsys.readouterr().out
    assert "pixel_sort" in text and "Color & Tone:" in text

    assert main(["list-effects", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert {"name", "label", "category", "description"} <= set(rows[0])

    assert main(["list-effects", "--json", "--category", "color & tone"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows and {r["category"] for r in rows} == {"Color & Tone"}

    assert main(["list-effects", "--category", "nope"]) == 2


def test_describe_lists_every_param_with_help(capsys):
    assert main(["describe", "pixel_sort"]) == 0
    out = capsys.readouterr().out
    for p in get_effect("pixel_sort").params:
        assert p.name in out
        assert p.help in out
    assert "intensity=" in out


def test_describe_unknown_effect_exits_2(capsys):
    assert main(["describe", "no_such_effect"]) == 2
    assert "Traceback" not in capsys.readouterr().err


def test_generate_is_reproducible_and_saves_preset(tmp_path, capsys):
    src = _write_png(tmp_path / "in.png", size=(16, 16))
    a, b, preset = tmp_path / "a.png", tmp_path / "b.png", tmp_path / "gen.json"

    assert main(["generate", str(src), str(a), "--mood", "subtle_vhs", "--seed", "7",
                 "--save-preset", str(preset)]) == 0
    assert "subtle_vhs:7" in capsys.readouterr().err
    assert preset.exists()
    assert main(["generate", str(src), str(b), "--mood", "subtle_vhs", "--seed", "7"]) == 0
    assert np.array_equal(np.asarray(Image.open(a)), np.asarray(Image.open(b)))


def test_generate_unknown_mood_exits_2(tmp_path):
    src = _write_png(tmp_path / "in.png")
    assert main(["generate", str(src), str(tmp_path / "o.png"), "--mood", "nope"]) == 2


def test_variations_writes_count_files_and_never_overwrites(tmp_path):
    preset = _preset(tmp_path / "p.json", "block_echo")
    src = tmp_path / "in.png"
    rand = np.random.default_rng(1).integers(0, 256, size=(64, 64, 3), dtype=np.uint8)
    Image.fromarray(rand, mode="RGB").save(src)
    outdir = tmp_path / "vars"

    assert main(["variations", str(src), str(outdir), "--preset", str(preset), "--count", "3"]) == 0
    assert sorted(p.name for p in outdir.iterdir()) == ["in_var01.png", "in_var02.png", "in_var03.png"]
    first = np.asarray(Image.open(outdir / "in_var01.png"))
    second = np.asarray(Image.open(outdir / "in_var02.png"))
    assert not np.array_equal(first, second)  # reseeded

    assert main(["variations", str(src), str(outdir), "--preset", str(preset), "--count", "1"]) == 0
    assert (outdir / "in_var01_1.png").exists()


def test_variations_invalid_count_exits_2(tmp_path):
    preset, src = _preset(tmp_path / "p.json"), _write_png(tmp_path / "in.png")
    assert main(["variations", str(src), str(tmp_path / "v"), "--preset", str(preset), "--count", "0"]) == 2
