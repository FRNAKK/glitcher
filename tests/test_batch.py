"""Batch export: writes outputs, collects per-file failures, validates args."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from glitcher import Pipeline, PipelineStep, get_effect
from ui.batch import export_batch, output_path


def _write_png(path, size=(8, 8)):
    rng = np.random.default_rng(0)
    arr = rng.integers(0, 256, size=(size[1], size[0], 3), dtype=np.uint8)
    Image.fromarray(arr, mode="RGB").save(path)
    return path


def _swap_pipeline() -> Pipeline:
    swap = get_effect("channel_swap")()
    return Pipeline(steps=[PipelineStep.from_effect(swap)])


def test_export_writes_one_output_per_source(tmp_path):
    srcs = [_write_png(tmp_path / f"in_{i}.png") for i in range(3)]
    out_dir = tmp_path / "out"

    result = export_batch(_swap_pipeline(), srcs, out_dir)

    assert result.total == 3
    assert len(result.succeeded) == 3
    assert not result.failed
    for src in srcs:
        assert output_path(src, out_dir, "_glitched", ".png").exists()


def test_progress_callback_is_invoked_per_file(tmp_path):
    srcs = [_write_png(tmp_path / f"in_{i}.png") for i in range(2)]
    seen = []
    export_batch(
        _swap_pipeline(),
        srcs,
        tmp_path / "out",
        progress=lambda i, total, name: seen.append((i, total, name)),
    )
    assert [s[0] for s in seen] == [0, 1]
    assert all(s[1] == 2 for s in seen)


def test_bad_file_is_recorded_not_raised(tmp_path):
    good = _write_png(tmp_path / "good.png")
    bad = tmp_path / "missing.png"  # never created
    result = export_batch(_swap_pipeline(), [good, bad], tmp_path / "out")

    assert len(result.succeeded) == 1
    assert len(result.failed) == 1
    assert result.failed[0][0] == bad


def test_no_sources_raises(tmp_path):
    with pytest.raises(ValueError, match="no source files"):
        export_batch(_swap_pipeline(), [], tmp_path / "out")


def test_cancel_check_stops_the_run_early(tmp_path):
    srcs = [_write_png(tmp_path / f"in_{i}.png") for i in range(5)]
    result = export_batch(
        _swap_pipeline(),
        srcs,
        tmp_path / "out",
        cancel_check=lambda: True,
    )
    assert result.total == 0


def test_cancel_check_lets_earlier_files_finish(tmp_path):
    srcs = [_write_png(tmp_path / f"in_{i}.png") for i in range(5)]
    seen = []

    def cancel_after_two():
        seen.append(1)
        return len(seen) > 2

    result = export_batch(
        _swap_pipeline(), srcs, tmp_path / "out", cancel_check=cancel_after_two
    )
    assert result.total == 2


def test_export_batch_quality_is_forwarded(tmp_path):
    srcs = [_write_png(tmp_path / "in.png")]
    low_dir, high_dir = tmp_path / "low", tmp_path / "high"
    export_batch(_swap_pipeline(), srcs, low_dir, extension=".jpg", quality=1)
    export_batch(_swap_pipeline(), srcs, high_dir, extension=".jpg", quality=100)
    low_path = output_path(srcs[0], low_dir, "_glitched", ".jpg")
    high_path = output_path(srcs[0], high_dir, "_glitched", ".jpg")
    assert low_path.stat().st_size < high_path.stat().st_size


def test_export_batch_resize_max_side_shrinks_output(tmp_path):
    srcs = [_write_png(tmp_path / "in.png", size=(64, 64))]
    out_dir = tmp_path / "out"
    export_batch(_swap_pipeline(), srcs, out_dir, resize_max_side=16)
    dest = output_path(srcs[0], out_dir, "_glitched", ".png")
    with Image.open(dest) as img:
        assert max(img.size) == 16
