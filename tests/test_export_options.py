"""ExportOptions dataclass + layer_export_path — no Qt dependency."""

from __future__ import annotations

from pathlib import Path

from ui.export_options import ExportOptions, layer_export_path


def test_export_options_defaults_are_full_quality_no_extras():
    options = ExportOptions()
    assert options.quality is None
    assert options.resize_max_side is None
    assert options.export_layers_separately is False


def test_layer_export_path_sanitizes_layer_name():
    dest = Path("/tmp/out/glitched.png")
    path = layer_export_path(dest, 2, "My Layer! #1")
    assert path == Path("/tmp/out/glitched_layer2_My_Layer_1.png")


def test_layer_export_path_falls_back_to_index_for_empty_name():
    dest = Path("/tmp/out/glitched.jpg")
    path = layer_export_path(dest, 3, "***")
    assert path.name == "glitched_layer3_layer3.jpg"


def test_export_options_never_overwrite_nor_copy_metadata_by_default():
    options = ExportOptions()
    assert options.overwrite is False
    assert options.metadata_source is None
