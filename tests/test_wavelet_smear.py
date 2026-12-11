"""Wavelet Smear: zero threshold must round-trip the image within ±1."""

from __future__ import annotations

import numpy as np

from glitcher.effects.wavelet_smear import WaveletSmear


def _rgba(rng: np.random.Generator, h: int, w: int) -> np.ndarray:
    img = rng.integers(0, 256, size=(h, w, 4), dtype=np.uint8)
    img[..., 3] = 255
    return img


def test_zero_threshold_is_near_noop() -> None:
    rng = np.random.default_rng(1)
    img = _rgba(rng, 20, 37)  # non-power-of-2 width, exercises padding/crop
    effect = WaveletSmear()
    out = effect.apply(img, {"threshold": 0.0})
    assert out.shape == img.shape
    diff = np.abs(out[..., :3].astype(int) - img[..., :3].astype(int))
    assert diff.max() <= 1
    assert np.array_equal(out[..., 3], img[..., 3])


def test_shape_dtype_and_no_mutation() -> None:
    rng = np.random.default_rng(2)
    img = _rgba(rng, 15, 25)
    original = img.copy()
    effect = WaveletSmear()
    out = effect.apply(img, effect.default_values())
    assert out.shape == img.shape
    assert out.dtype == np.uint8
    assert np.array_equal(img, original)


def test_threshold_smears_output() -> None:
    rng = np.random.default_rng(3)
    img = _rgba(rng, 20, 30)
    effect = WaveletSmear()
    out = effect.apply(img, {"threshold": 20.0})
    assert not np.array_equal(out[..., :3], img[..., :3])
