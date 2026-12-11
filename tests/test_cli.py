"""Headless CLI: apply one file, batch many, fail on a bad preset."""

from __future__ import annotations

import numpy as np
from PIL import Image

from glitcher import Pipeline, PipelineStep, get_effect, save_pipeline
from glitcher.canvas import Document, Layer
from glitcher.cli import main
from ui.image_io import load_image
from ui.project_io import save_project


def _write_png(path, size=(8, 8)):
    arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    arr[..., 0] = 200
    Image.fromarray(arr, mode="RGB").save(path)
    return path


def _swap_preset(path):
    swap = get_effect("channel_swap")()
    save_pipeline(Pipeline(steps=[PipelineStep.from_effect(swap)]), path)
    return path


def test_apply_writes_output(tmp_path):
    preset = _swap_preset(tmp_path / "p.json")
    src = _write_png(tmp_path / "in.png")
    dest = tmp_path / "out.png"

    assert main(["apply", str(preset), str(src), str(dest)]) == 0
    assert dest.exists()
    out = np.asarray(Image.open(dest).convert("RGBA"))
    # Default order is BGR, so the red plane lands in blue.
    assert int(out[..., 2].mean()) > 150


def test_batch_reports_success(tmp_path, capsys):
    preset = _swap_preset(tmp_path / "p.json")
    srcs = [_write_png(tmp_path / f"in_{i}.png") for i in range(2)]
    out_dir = tmp_path / "out"

    assert main(["batch", str(preset), *(str(s) for s in srcs), "-o", str(out_dir)]) == 0
    captured = capsys.readouterr()
    assert "in_0.png" in captured.err
    assert (out_dir / "in_0_glitched.png").exists()


def test_render_writes_composited_project(tmp_path):
    src_path = _write_png(tmp_path / "layer.png")
    source = load_image(src_path)
    swap = get_effect("channel_swap")()
    layer = Layer(source=source, pipeline=Pipeline(steps=[PipelineStep.from_effect(swap)]))
    document = Document.from_layer(layer)
    project = tmp_path / "proj.glitchproj"
    save_project(document, {layer.id: src_path}, project)

    dest = tmp_path / "out.png"
    assert main(["render", str(project), str(dest)]) == 0
    assert dest.exists()
    out = np.asarray(Image.open(dest).convert("RGBA"))
    assert int(out[..., 2].mean()) > 150  # red -> blue, same swap as the other CLI tests


def test_render_bad_project_exits_nonzero(tmp_path):
    bad = tmp_path / "nope.glitchproj"
    bad.write_text("{}", encoding="utf-8")
    dest = tmp_path / "out.png"

    assert main(["render", str(bad), str(dest)]) == 1
    assert not dest.exists()


def test_apply_bad_preset_exits_nonzero(tmp_path):
    src = _write_png(tmp_path / "in.png")
    dest = tmp_path / "out.png"
    bad = tmp_path / "nope.json"
    bad.write_text("{}", encoding="utf-8")

    assert main(["apply", str(bad), str(src), str(dest)]) == 1
    assert not dest.exists()
