from __future__ import annotations

import pytest
from PIL import Image, UnidentifiedImageError

from ui.open_jobs import OpenJob, friendly_open_error, run_open_job


def test_run_open_job_returns_array_and_downscaled_caches(tmp_path):
    path = tmp_path / "a.png"
    Image.new("RGB", (400, 200), "red").save(path)
    arr, preview, thumb = run_open_job(OpenJob("new", str(path), max_side=100))
    assert arr.shape == (200, 400, 4)
    assert max(preview.shape[:2]) == 100 and max(thumb.shape[:2]) == 48


@pytest.mark.parametrize("exc, fragment", [
    (Image.DecompressionBombError("x"), "too large"),
    (MemoryError(), "memory"),
    (FileNotFoundError("x"), "moved or deleted"),
    (UnidentifiedImageError("x"), "damaged"),
    (OSError("Truncated File Read"), "truncated or damaged"),
    (ValueError("project is missing a 'layers' list"), "project is missing"),
])
def test_friendly_open_error(exc, fragment):
    assert fragment in friendly_open_error(exc, "/x/pic.png")
    assert not friendly_open_error(exc, "/x/pic.png").startswith("Traceback")


def test_read_project_leaves_the_mask_registry_alone(tmp_path):
    import numpy as np

    from glitcher import Pipeline, PipelineStep, get_effect
    from glitcher.canvas import Document, Layer
    from glitcher.mask import forget_painted_mask, get_painted_mask, register_painted_mask
    from ui.project_io import read_project, save_project

    img = tmp_path / "a.png"
    Image.new("RGBA", (8, 8), "red").save(img)
    effect = get_effect("solarize")()
    mask = {"amount": 1.0, "shape": "painted", "mask_id": "d1-mask", "rev": 1, "invert": False}
    step = PipelineStep(effect=effect, values=effect.default_values(), mask=mask)
    layer = Layer(source=np.zeros((8, 8, 4), np.uint8), pipeline=Pipeline(steps=[step]))
    register_painted_mask("d1-mask", np.full((8, 8), 255, np.uint8))
    dest = tmp_path / "p.glitchproj"
    save_project(Document.from_layer(layer), {layer.id: img}, dest)
    forget_painted_mask("d1-mask")

    *_, masks = read_project(dest)
    assert "d1-mask" in masks and get_painted_mask("d1-mask") is None


def test_errors_carry_no_absolute_path_and_a_bomb_inside_a_project_is_too_large():
    err = ValueError("could not read project: denied: '/home/u/secret/p.glitchproj'")
    assert "/home/u/secret" not in friendly_open_error(err, "/home/u/secret/p.glitchproj")
    wrapped = ValueError("could not load layer image 'a.png'")
    wrapped.__cause__ = Image.DecompressionBombError("x")
    assert "too large" in friendly_open_error(wrapped, "/p/x.glitchproj")


def test_sample_job_generates_without_a_file():
    arr, preview, thumb = run_open_job(OpenJob("sample", "Example", max_side=400))
    assert arr.shape == (1000, 1600, 4) and max(preview.shape[:2]) == 400 and max(thumb.shape[:2]) == 48
