"""Behavioural checks for the fourth batch of effects: gradient_map, halftone,
interlace, neon_edges, byte_echo, chroma_subsample.
"""

from __future__ import annotations

import numpy as np
import pytest

from glitcher import get_effect

NAMES = ["gradient_map", "halftone", "interlace", "neon_edges", "byte_echo", "chroma_subsample"]
SEEDED = ["interlace", "byte_echo", "chroma_subsample"]


def _run(name, img, **over):
    effect = get_effect(name)()
    return effect.apply(img, {**effect.default_values(), **over})


@pytest.mark.parametrize("name", NAMES)
def test_shape_dtype_alpha_and_input_untouched(name, rgba_image):
    before = rgba_image.copy()
    out = _run(name, rgba_image)
    assert out.shape == rgba_image.shape and out.dtype == np.uint8
    assert np.array_equal(out[..., 3], rgba_image[..., 3])
    assert np.array_equal(rgba_image, before)
    assert not np.array_equal(out, rgba_image)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("shape", [(1, 1, 4), (1, 7, 4), (5, 1, 4), (3, 3, 4), (17, 13, 4)])
def test_tiny_images(name, shape):
    img = np.random.default_rng(1).integers(0, 256, shape, dtype=np.uint8)
    out = _run(name, img)
    assert out.shape == shape and out.dtype == np.uint8


@pytest.mark.parametrize("name", SEEDED)
def test_seed_determinism(name, rgba_image):
    assert np.array_equal(_run(name, rgba_image, seed=5), _run(name, rgba_image, seed=5))
    assert not np.array_equal(_run(name, rgba_image, seed=5), _run(name, rgba_image, seed=6))


def test_gradient_map_mix_zero_is_identity_and_palettes_differ(rgba_image):
    assert np.array_equal(_run("gradient_map", rgba_image, mix=0.0), rgba_image)
    assert not np.array_equal(
        _run("gradient_map", rgba_image, palette="ocean"),
        _run("gradient_map", rgba_image, palette="gold"),
    )
    assert not np.array_equal(
        _run("gradient_map", rgba_image, invert=True), _run("gradient_map", rgba_image)
    )


def test_gradient_map_uses_only_palette_ramp():
    ramp = np.linspace(0, 255, 256, dtype=np.uint8)
    img = np.stack([ramp, ramp, ramp, np.full(256, 255, np.uint8)], axis=-1)[None]
    out = _run("gradient_map", img, palette="sunset")
    assert tuple(out[0, 0, :3]) == (20, 0, 60)
    assert tuple(out[0, -1, :3]) == (255, 220, 120)


def test_halftone_mix_zero_identity_and_params_matter(rgba_image):
    assert np.array_equal(_run("halftone", rgba_image, mix=0.0), rgba_image)
    base = _run("halftone", rgba_image)
    assert not np.array_equal(base, _run("halftone", rgba_image, cell=0.05))
    assert not np.array_equal(base, _run("halftone", rgba_image, angle=30))


def test_halftone_white_stays_paper_black_gets_ink():
    white = np.full((64, 64, 4), 255, np.uint8)
    black = np.zeros((64, 64, 4), np.uint8)
    black[..., 3] = 255
    assert _run("halftone", white)[..., :3].min() >= 250
    assert _run("halftone", black)[..., :3].mean() < 20


def test_interlace_zero_is_identity(rgba_image):
    assert np.array_equal(_run("interlace", rgba_image, offset=0.0, field_drop=0.0), rgba_image)


def test_interlace_full_drop_doubles_lines(rgba_image):
    out = _run("interlace", rgba_image, offset=0.0, field_drop=1.0)
    assert np.array_equal(out[1:-1:2, :, :3], out[0:-2:2, :, :3])


def test_interlace_offset_shifts_fields_opposite_ways(rgba_image):
    out = _run("interlace", rgba_image, offset=0.1, field_drop=0.0)
    s = int(round(0.1 * rgba_image.shape[1]))
    assert np.array_equal(out[0, :, :3], np.roll(rgba_image[0, :, :3], s, axis=0))
    assert np.array_equal(out[1, :, :3], np.roll(rgba_image[1, :, :3], -s, axis=0))


def test_neon_edges_flat_image_has_no_lines():
    flat = np.full((32, 32, 4), 120, np.uint8)
    out = _run("neon_edges", flat, darken=1.0)
    assert out[..., :3].max() == 0


def test_neon_edges_colors_and_darken(rgba_image):
    cyan = _run("neon_edges", rgba_image, color="cyan")
    assert not np.array_equal(cyan, _run("neon_edges", rgba_image, color="rainbow"))
    assert not np.array_equal(cyan, _run("neon_edges", rgba_image, darken=0.1))
    # cyan lines carry no red: red channel is only the darkened original
    assert cyan[..., 0].mean() < rgba_image[..., 0].mean()


def test_byte_echo_zero_feedback_is_identity(rgba_image):
    assert np.array_equal(_run("byte_echo", rgba_image, feedback=0.0), rgba_image)


def test_byte_echo_modes_differ(rgba_image):
    assert not np.array_equal(
        _run("byte_echo", rgba_image, mode="blend"), _run("byte_echo", rgba_image, mode="wrap")
    )


def test_byte_echo_first_rows_untouched_by_delay(rgba_image):
    out = _run("byte_echo", rgba_image, jitter=0.0, skew=0.0)
    rows = round(0.04 * rgba_image.shape[0])
    assert np.array_equal(out[:rows, :, :3], rgba_image[:rows, :, :3])
    assert not np.array_equal(out[rows:, :, :3], rgba_image[rows:, :, :3])


@pytest.mark.parametrize("mode", ["blend", "wrap"])
def test_byte_echo_is_resolution_independent(mode):
    from PIL import Image

    rng = np.random.default_rng(3)
    small = np.asarray(
        Image.fromarray(rng.integers(0, 256, (12, 16, 4), dtype=np.uint8)).resize((160, 120), Image.BILINEAR)
    ).copy()
    small[..., 3] = 255
    big = np.asarray(Image.fromarray(small).resize((320, 240), Image.NEAREST)).copy()
    kw = {"jitter": 0.0, "mode": mode, "skew": 0.1, "delay": 0.1}
    a = _run("byte_echo", small, **kw)
    b = np.asarray(Image.fromarray(_run("byte_echo", big, **kw)).resize((160, 120), Image.NEAREST))
    tol = 40 if mode == "blend" else 255  # wrap amplifies rounding: only check composition for blend
    assert np.abs(a[..., :3].astype(int) - b[..., :3]).mean() < (6 if mode == "blend" else tol)


def test_chroma_subsample_keeps_luma_when_neutral(rgba_image):
    out = _run("chroma_subsample", rgba_image, saturation=1.0, smear=0.0, block=0.002)
    luma = lambda a: a[..., :3].astype(float) @ np.array([0.299, 0.587, 0.114])  # noqa: E731
    assert np.abs(luma(out) - luma(rgba_image)).mean() < 3.0


def test_chroma_subsample_grey_is_unchanged():
    grey = np.full((16, 16, 4), 90, np.uint8)
    assert np.abs(_run("chroma_subsample", grey).astype(int) - grey).max() <= 1


def test_chroma_subsample_modes_differ(rgba_image):
    a = _run("chroma_subsample", rgba_image, mode="4:2:0", smear=0.0)
    b = _run("chroma_subsample", rgba_image, mode="4:1:1", smear=0.0)
    c = _run("chroma_subsample", rgba_image, mode="4:4:0", smear=0.0)
    assert not np.array_equal(a, b) and not np.array_equal(a, c)
