"""export_batch: no silent overwrite, unique_output_path, boundary validation."""

from __future__ import annotations

import hashlib

import numpy as np
import pytest
from PIL import Image

from glitcher import Pipeline, PipelineStep, get_effect
from ui.batch import export_batch, unique_output_path


def _write_png(path, size=(8, 8)):
    arr = np.random.default_rng(0).integers(0, 256, size=(size[1], size[0], 3), dtype=np.uint8)
    Image.fromarray(arr, mode="RGB").save(path)
    return path


def _swap_pipeline() -> Pipeline:
    return Pipeline(steps=[PipelineStep.from_effect(get_effect("channel_swap")())])


def test_unique_output_path_picks_first_free(tmp_path):
    dest = tmp_path / "a.png"
    assert unique_output_path(dest) == dest
    dest.write_bytes(b"x")
    assert unique_output_path(dest) == tmp_path / "a_1.png"
    (tmp_path / "a_1.png").write_bytes(b"x")
    assert unique_output_path(dest) == tmp_path / "a_2.png"


def test_export_does_not_overwrite_unless_asked(tmp_path):
    src = _write_png(tmp_path / "in.png")
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    existing = out_dir / "in_glitched.png"
    existing.write_bytes(b"precious")
    digest, mtime = hashlib.sha256(b"precious").hexdigest(), existing.stat().st_mtime_ns

    result = export_batch(_swap_pipeline(), [src], out_dir)
    assert result.succeeded == [out_dir / "in_glitched_1.png"]
    assert hashlib.sha256(existing.read_bytes()).hexdigest() == digest
    assert existing.stat().st_mtime_ns == mtime

    result = export_batch(_swap_pipeline(), [src], out_dir, overwrite=True)
    assert result.succeeded == [existing]
    assert existing.read_bytes() != b"precious"


def test_same_stem_sources_do_not_clobber_each_other(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "y").mkdir()
    srcs = [_write_png(tmp_path / "x" / "a.png"), _write_png(tmp_path / "y" / "a.png")]
    result = export_batch(_swap_pipeline(), srcs, tmp_path / "out")
    assert len(set(result.succeeded)) == 2


@pytest.mark.parametrize("kwargs", [
    {"suffix": "../evil"}, {"suffix": "a/b"}, {"extension": "/../x.png"},
    {"quality": 0}, {"quality": 101}, {"resize_max_side": 0},
])
def test_export_rejects_bad_arguments(tmp_path, kwargs):
    src = _write_png(tmp_path / "in.png")
    with pytest.raises(ValueError):
        export_batch(_swap_pipeline(), [src], tmp_path / "out", **kwargs)
    assert not list(tmp_path.rglob("*evil*"))
