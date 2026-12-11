"""Byte Shuffle: zero amount must be a byte-identical no-op."""

from __future__ import annotations

import numpy as np

from glitcher.effects.byte_shuffle import ByteShuffle


def _rgba(rng: np.random.Generator, h: int, w: int) -> np.ndarray:
    img = rng.integers(0, 256, size=(h, w, 4), dtype=np.uint8)
    img[..., 3] = 255
    return img


def test_zero_amount_is_noop() -> None:
    rng = np.random.default_rng(1)
    img = _rgba(rng, 20, 30)
    effect = ByteShuffle()
    out = effect.apply(img, {"chunk_size": 64, "amount": 0.0, "seed": 0})
    assert np.array_equal(out, img)


def test_shape_dtype_and_no_mutation() -> None:
    rng = np.random.default_rng(2)
    img = _rgba(rng, 15, 25)
    original = img.copy()
    effect = ByteShuffle()
    out = effect.apply(img, effect.default_values())
    assert out.shape == img.shape
    assert out.dtype == np.uint8
    assert np.array_equal(img, original)
    assert np.array_equal(out[..., 3], img[..., 3])


def test_shuffle_preserves_byte_multiset() -> None:
    # 20*30*3 = 1800, divisible by chunk_size=20 — no padding, so the crop-back
    # can't drop/introduce zero bytes and the multiset comparison is exact.
    rng = np.random.default_rng(3)
    img = _rgba(rng, 20, 30)
    effect = ByteShuffle()
    out = effect.apply(img, {"chunk_size": 20, "amount": 0.5, "seed": 0})
    assert not np.array_equal(out[..., :3], img[..., :3])
    assert sorted(out[..., :3].reshape(-1).tolist()) == sorted(img[..., :3].reshape(-1).tolist())
