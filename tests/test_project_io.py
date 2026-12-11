"""Tests for ui/project_io.py — .glitchproj save/open round-trip.

No Qt needed: ui/image_io.py and ui/project_io.py are both plain
PIL/numpy/json, same as the rest of the ui/ modules this project already
unit-tests without a QApplication (see ui/batch.py's tests).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from glitcher import Pipeline, PipelineStep
from glitcher.canvas import Document, Layer, add_layer
from glitcher.registry import get_effect
from ui.project_io import load_project, save_project


def _write_png(path: Path, rgba: np.ndarray) -> None:
    Image.fromarray(rgba, mode="RGBA").save(path)


def test_save_and_load_project_round_trips_layers(tmp_path, rgba_image):
    img_a = tmp_path / "a.png"
    img_b = tmp_path / "b.png"
    _write_png(img_a, rgba_image)
    _write_png(img_b, rgba_image)

    solarize = get_effect("solarize")()
    pipeline = Pipeline(steps=[PipelineStep.from_effect(solarize)])
    layer_a = Layer(source=rgba_image, name="base", pipeline=pipeline)
    layer_b = Layer(source=rgba_image, name="top", x=5, y=-3, opacity=0.6, blend_mode="screen")
    document = add_layer(Document.from_layer(layer_a), layer_b)

    dest = tmp_path / "project.glitchproj"
    save_project(document, {layer_a.id: img_a, layer_b.id: img_b}, dest)

    loaded_doc, loaded_paths, missing_masks = load_project(dest)

    assert [l.name for l in loaded_doc.layers] == ["base", "top"]
    assert loaded_paths[layer_a.id] == img_a
    assert loaded_paths[layer_b.id] == img_b
    got_b = loaded_doc.layers[1]
    assert (got_b.x, got_b.y, got_b.opacity, got_b.blend_mode) == (5, -3, 0.6, "screen")
    assert [s.effect.name for s in loaded_doc.layers[0].pipeline.steps] == ["solarize"]
    assert np.array_equal(loaded_doc.layers[0].source, rgba_image)
    assert missing_masks == []


def test_save_project_writes_a_sidecar_png_for_a_layer_with_no_known_path(tmp_path, small_rgba_image):
    """A layer with no source file (e.g. from Merge Down/Flatten, D40) used to
    make the whole project unsavable (Stage 0.1) — it must now round-trip via
    a sidecar PNG next to the project file."""
    layer = Layer(source=small_rgba_image, name="merged")
    document = Document.from_layer(layer)
    dest = tmp_path / "project.glitchproj"

    resolved_paths = save_project(document, {}, dest)

    assets_dir = tmp_path / "project.glitchproj.assets"
    sidecar = assets_dir / f"{layer.id}.png"
    assert sidecar.exists()
    assert resolved_paths[layer.id] == sidecar

    loaded_doc, loaded_paths, missing_masks = load_project(dest)
    assert loaded_paths[layer.id] == sidecar
    assert np.array_equal(loaded_doc.layers[0].source, small_rgba_image)


def test_load_project_resolves_relative_sidecar_paths_against_project_dir(tmp_path, small_rgba_image):
    layer = Layer(source=small_rgba_image)
    document = Document.from_layer(layer)
    dest = tmp_path / "sub" / "project.glitchproj"
    dest.parent.mkdir()

    save_project(document, {}, dest)

    # Moving the whole project+assets pair elsewhere must still load.
    moved_dir = tmp_path / "moved"
    dest.parent.rename(moved_dir)
    moved_dest = moved_dir / "project.glitchproj"

    loaded_doc, loaded_paths, missing_masks = load_project(moved_dest)
    assert np.array_equal(loaded_doc.layers[0].source, small_rgba_image)
    assert loaded_paths[layer.id] == moved_dir / "project.glitchproj.assets" / f"{layer.id}.png"


def test_load_project_rejects_missing_layer_path(tmp_path):
    dest = tmp_path / "project.glitchproj"
    dest.write_text(json.dumps({"version": 1, "width": 4, "height": 4, "layers": [{"id": "x"}]}))
    with pytest.raises(ValueError):
        load_project(dest)


def test_load_project_rejects_unreadable_image_path(tmp_path):
    dest = tmp_path / "project.glitchproj"
    dest.write_text(
        json.dumps(
            {
                "version": 1,
                "width": 4,
                "height": 4,
                "layers": [{"id": "x", "path": str(tmp_path / "missing.png")}],
            }
        )
    )
    with pytest.raises(ValueError):
        load_project(dest)


def test_load_project_rejects_bad_json(tmp_path):
    dest = tmp_path / "project.glitchproj"
    dest.write_text("not json")
    with pytest.raises(ValueError):
        load_project(dest)


@pytest.mark.parametrize("content", ["[1, 2, 3]", '{"layers": "nope"}'])
def test_load_project_rejects_a_non_object_or_bad_layers(tmp_path, content):
    dest = tmp_path / "project.glitchproj"
    dest.write_text(content)
    with pytest.raises(ValueError):
        load_project(dest)


def test_load_project_turns_malformed_layer_fields_into_value_error(tmp_path, small_rgba_image):
    """Autosave recovery and Open Project only catch ValueError — a
    malformed layer must not escape as a KeyError/TypeError crash."""
    import json

    from PIL import Image

    img_path = tmp_path / "layer.png"
    Image.fromarray(small_rgba_image).save(img_path)
    dest = tmp_path / "project.glitchproj"
    dest.write_text(json.dumps({"width": 4, "height": 4, "layers": [{"id": "a", "path": str(img_path), "opacity": [1]}]}))
    with pytest.raises(ValueError):
        load_project(dest)


def test_painted_mask_raster_round_trips_as_a_sidecar_png(tmp_path, small_rgba_image):
    from glitcher.mask import forget_painted_mask, get_painted_mask, register_painted_mask

    effect = get_effect("solarize")()
    mask = {"amount": 1.0, "shape": "painted", "mask_id": "proj-mask-1", "rev": 3, "invert": False}
    step = PipelineStep(effect=effect, values=effect.default_values(), mask=mask)
    layer = Layer(source=small_rgba_image, pipeline=Pipeline(steps=[step]))
    document = Document.from_layer(layer)

    h, w = small_rgba_image.shape[:2]
    raster = np.zeros((h, w), dtype=np.uint8)
    raster[:, w // 2 :] = 255
    register_painted_mask("proj-mask-1", raster)
    try:
        dest = tmp_path / "project.glitchproj"
        save_project(document, {layer.id: tmp_path / "unused.png"}, dest)  # path irrelevant, only mask matters here
    finally:
        forget_painted_mask("proj-mask-1")

    assert get_painted_mask("proj-mask-1") is None  # confirms the registry was really cleared
    sidecar = tmp_path / "project.glitchproj.assets" / "mask_proj-mask-1.png"
    assert sidecar.exists()

    # Loading doesn't need the original layer image to exist for the mask
    # check to matter, but load_project still needs a valid layer path.
    img_a = tmp_path / "a.png"
    _write_png(img_a, small_rgba_image)
    save_project(document, {layer.id: img_a}, dest)
    loaded_doc, _, missing_masks = load_project(dest)
    assert missing_masks == []
    restored = get_painted_mask("proj-mask-1")
    assert restored is not None
    assert restored.shape == (h, w)
    assert restored[0, 0] == 0 and restored[0, w - 1] == 255
    forget_painted_mask("proj-mask-1")


def test_load_project_reports_a_painted_mask_with_no_sidecar_as_missing(tmp_path, small_rgba_image):
    from glitcher.mask import forget_painted_mask

    effect = get_effect("solarize")()
    mask = {"amount": 1.0, "shape": "painted", "mask_id": "never-saved", "rev": 1, "invert": False}
    step = PipelineStep(effect=effect, values=effect.default_values(), mask=mask)
    layer = Layer(source=small_rgba_image, pipeline=Pipeline(steps=[step]))
    document = Document.from_layer(layer)

    img_a = tmp_path / "a.png"
    _write_png(img_a, small_rgba_image)
    dest = tmp_path / "project.glitchproj"
    # register_painted_mask was never called — save_project must skip it
    # silently (nothing to save) rather than raise.
    save_project(document, {layer.id: img_a}, dest)

    forget_painted_mask("never-saved")  # in case an earlier test left it registered
    loaded_doc, _, missing_masks = load_project(dest)
    assert missing_masks == ["never-saved"]
    # The mask degrades to no-op — the pipeline must still apply without error.
    loaded_doc.layers[0].pipeline.apply(small_rgba_image)


def test_a_relative_source_path_is_stored_absolute(tmp_path, monkeypatch, small_rgba_image):
    """A project saved outside the working directory must still find its
    layers: a relative path in the JSON means "next to the project file"
    (that's the sidecar convention), so source paths are resolved on save.
    """
    image_path = tmp_path / "source.png"
    _write_png(image_path, small_rgba_image)
    monkeypatch.chdir(tmp_path)

    document = Document.from_layer(Layer(source=small_rgba_image, name="Relative"))
    project_dir = tmp_path / "elsewhere"
    project_dir.mkdir()
    dest = project_dir / "p.glitchproj"

    # a relative path, as any non-file-dialog entry point could produce
    resolved = save_project(document, {document.layers[0].id: Path("source.png")}, dest)

    assert resolved[document.layers[0].id].is_absolute()
    stored = json.loads(dest.read_text())["layers"][0]["path"]
    assert Path(stored).is_absolute()
    reloaded, _paths, _missing = load_project(dest)
    assert np.array_equal(reloaded.layers[0].source, document.layers[0].source)


def test_layer_credit_survives_project_and_undo_snapshots(tmp_path, small_rgba_image):
    from glitcher.serialize import document_from_dict, document_to_dict

    layer = Layer(source=small_rgba_image, name="photo", credit="Photo by A on B")
    document = Document.from_layer(layer)
    restored = document_from_dict(document_to_dict(document), {layer.id: small_rgba_image})
    assert restored.layers[0].credit == "Photo by A on B"

    dest = tmp_path / "p.glitchproj"
    save_project(document, {}, dest)
    assert load_project(dest)[0].layers[0].credit == "Photo by A on B"
    assert Document.from_layer(Layer(source=small_rgba_image)).layers[0].credit is None
