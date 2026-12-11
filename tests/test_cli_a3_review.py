"""A3 review fixes: source/collision protection, atomic reservation, exit codes, warnings."""

from __future__ import annotations

import numpy as np
from PIL import Image

from glitcher import Pipeline, PipelineStep, get_effect, save_pipeline
from glitcher.cli import main
from ui.batch import export_batch, reserve_output_path, unique_output_path


def _png(path, size=(8, 8), seed=0):
    arr = np.random.default_rng(seed).integers(0, 256, size=(size[1], size[0], 3), dtype=np.uint8)
    Image.fromarray(arr, mode="RGB").save(path)
    return path


def _preset(path, effect="channel_swap"):
    save_pipeline(Pipeline(steps=[PipelineStep.from_effect(get_effect(effect)())]), path)
    return path


def test_overwrite_refuses_source_in_batch(tmp_path):
    src = _png(tmp_path / "a_glitched.png")
    before = src.read_bytes()
    result = export_batch(
        Pipeline(steps=[PipelineStep.from_effect(get_effect("channel_swap")())]),
        [src], tmp_path, suffix="", overwrite=True,
    )
    assert result.failed and not result.succeeded
    assert src.read_bytes() == before


def test_apply_overwrite_refuses_source_even_via_symlink(tmp_path):
    preset, src = _preset(tmp_path / "p.json"), _png(tmp_path / "in.png")
    link = tmp_path / "link.png"
    link.symlink_to(src)
    before = src.read_bytes()
    assert main(["apply", str(preset), str(src), str(link), "--overwrite"]) == 2
    assert src.read_bytes() == before


def test_overwrite_still_uniquifies_collisions_within_a_run(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "y").mkdir()
    srcs = [_png(tmp_path / "x" / "a.png", seed=1), _png(tmp_path / "y" / "a.png", seed=2)]
    result = export_batch(
        Pipeline(steps=[PipelineStep.from_effect(get_effect("channel_swap")())]),
        srcs, tmp_path / "out", overwrite=True,
    )
    assert len(set(result.succeeded)) == 2


def test_reserve_is_atomic_and_skips_dangling_symlink(tmp_path):
    dest = tmp_path / "a.png"
    first = reserve_output_path(dest)
    second = reserve_output_path(dest)
    assert (first, second) == (dest, tmp_path / "a_1.png")
    assert dest.exists() and second.exists()

    target = tmp_path / "nowhere.txt"
    dangling = tmp_path / "d.png"
    dangling.symlink_to(target)
    assert unique_output_path(dangling) == tmp_path / "d_1.png"
    assert reserve_output_path(dangling) == tmp_path / "d_1.png"
    assert not target.exists()  # never written through the link


def test_missing_preset_and_empty_folder_exit_2(tmp_path):
    src = _png(tmp_path / "in.png")
    assert main(["apply", str(tmp_path / "no.json"), str(src), str(tmp_path / "o.png")]) == 2
    assert main(["batch", str(tmp_path / "no.json"), str(src), "-o", str(tmp_path / "o")]) == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["batch", str(_preset(tmp_path / "p.json")), str(empty), "-o", str(tmp_path / "o")]) == 2
    assert main(["render", str(tmp_path / "no.glitchproj"), str(tmp_path / "o.png")]) == 2


def test_malformed_preset_exits_1_without_traceback(tmp_path, capsys):
    src = _png(tmp_path / "in.png")
    for text in ("not json", '{"steps": [{"effect": 5}]}', "[]"):
        bad = tmp_path / "bad.json"
        bad.write_text(text, encoding="utf-8")
        assert main(["apply", str(bad), str(src), str(tmp_path / "o.png")]) == 1
    assert "Traceback" not in capsys.readouterr().err


def test_variations_rejects_preset_without_seed(tmp_path, capsys):
    preset, src = _preset(tmp_path / "p.json"), _png(tmp_path / "in.png")
    assert main(["variations", str(src), str(tmp_path / "v"), "--preset", str(preset), "--count", "3"]) == 2
    assert "identical" in capsys.readouterr().err
    assert not (tmp_path / "v").exists()


def test_quality_on_png_output_warns(tmp_path, capsys):
    preset, src = _preset(tmp_path / "p.json"), _png(tmp_path / "in.png")
    assert main(["apply", str(preset), str(src), str(tmp_path / "o.png"), "--quality", "50"]) == 0
    assert "--quality has no effect" in capsys.readouterr().err
    assert main(["apply", str(preset), str(src), str(tmp_path / "o.jpg"), "--quality", "50"]) == 0
    assert "--quality has no effect" not in capsys.readouterr().err


def test_batch_picks_up_heic_family_extensions(tmp_path):
    from ui.image_io import IMAGE_EXTENSIONS

    assert {".heic", ".heif", ".avif", ".jp2", ".ico"} <= IMAGE_EXTENSIONS
