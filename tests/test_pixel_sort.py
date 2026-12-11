"""Pixel sort reverse applies to runs, not the whole row.

Also cross-checks the vectorized ``_sort_runs`` against the original
per-run-loop algorithm it replaced (kept here as ``_reference_sort_runs``,
a direct port of the pre-vectorization code) — the loop version is slow
(~10s on an 8K noisy image) but obviously correct by inspection, so it's
the right correctness oracle for the fast version.
"""

from __future__ import annotations

import numpy as np
import pytest

from glitcher.effects.pixel_sort import PixelSort, _sort_runs


def _reference_luma(row: np.ndarray) -> np.ndarray:
    rgb = row[:, :3].astype(np.float32)
    return (0.299 * rgb[:, 0] + 0.587 * rgb[:, 1] + 0.114 * rgb[:, 2]).astype(np.uint8)


def _reference_sort_runs_row(row, mode, threshold, reverse=False):
    out = row.copy()
    metric = _reference_luma(out)
    mask = metric < threshold if mode == "white" else metric > threshold
    if not mask.any():
        return out
    diff = np.diff(mask.astype(np.int8), prepend=0, append=0)
    starts = np.where(diff == 1)[0]
    ends = np.where(diff == -1)[0]
    for s, e in zip(starts, ends):
        if e - s < 2:
            continue
        run = out[s:e]
        keys = (
            run[:, 0].astype(np.uint32) << 16
            | run[:, 1].astype(np.uint32) << 8
            | run[:, 2].astype(np.uint32)
        )
        order = np.argsort(keys, kind="stable")
        if reverse:
            order = order[::-1]
        out[s:e] = run[order]
    return out


def _reference_sort_runs(img, mode, threshold, reverse=False):
    out = img.copy()
    for y in range(out.shape[0]):
        out[y] = _reference_sort_runs_row(out[y], mode, threshold, reverse)
    return out


@pytest.mark.parametrize("mode", ["bright", "white"])
@pytest.mark.parametrize("threshold", [0, 60, 200, 255])
def test_vectorized_matches_reference_no_duplicate_colors(mode, threshold):
    # A row of strictly increasing R values has no exact-duplicate colors,
    # so tie-breaking never comes into play even with reverse=True — the
    # vectorized and reference implementations must match byte-for-byte.
    rng = np.random.default_rng(threshold * 7 + 1)
    h, w = 5, 97
    img = np.zeros((h, w, 4), dtype=np.uint8)
    img[..., 0] = np.tile(np.arange(w, dtype=np.uint8), (h, 1))
    img[..., 1] = rng.integers(0, 256, size=(h, w), dtype=np.uint8)
    img[..., 2] = rng.integers(0, 256, size=(h, w), dtype=np.uint8)
    img[..., 3] = 255

    for reverse in (False, True):
        expected = _reference_sort_runs(img, mode, threshold, reverse)
        actual = _sort_runs(img, mode, threshold, reverse)
        assert np.array_equal(actual, expected)


def test_vectorized_matches_reference_on_random_image_forward():
    # With reverse=False, tie-breaking is identical in both implementations
    # (stable ascending sort), so this must match exactly even with the
    # duplicate colors a random 8-bit image naturally has. "black" is
    # excluded here — see test_black_mode_selects_darker_pixels below,
    # its mask deliberately changed (it used to be identical to "bright",
    # a pre-existing bug the vectorization fixed).
    rng = np.random.default_rng(0)
    img = rng.integers(0, 256, size=(11, 83, 4), dtype=np.uint8)
    for mode in ("bright", "white"):
        expected = _reference_sort_runs(img, mode, threshold=90, reverse=False)
        actual = _sort_runs(img, mode, threshold=90, reverse=False)
        assert np.array_equal(actual, expected)


def test_black_mode_selects_darker_pixels():
    # Before this fix, "black" mode reused "bright"'s mask (metric >
    # threshold) — a no-op distinction between the two modes. "black" now
    # selects the darker side of the threshold, matching "white"'s mask.
    rng = np.random.default_rng(2)
    img = rng.integers(0, 256, size=(11, 83, 4), dtype=np.uint8)
    threshold = 90

    black = _sort_runs(img, "black", threshold, reverse=False)
    white = _sort_runs(img, "white", threshold, reverse=False)
    bright = _sort_runs(img, "bright", threshold, reverse=False)

    assert np.array_equal(black, white)
    assert not np.array_equal(black, bright)


def test_vectorized_preserves_run_multisets_with_reverse():
    # With reverse=True, duplicate-color ties may land in a different (but
    # visually identical) order within a run — so check the weaker
    # invariant: each row is a genuine permutation of its original pixels
    # (same multiset of values, nothing lost or duplicated), and unmasked
    # pixels never move.
    from collections import Counter

    rng = np.random.default_rng(1)
    img = rng.integers(0, 256, size=(9, 71, 4), dtype=np.uint8)
    threshold = 90
    out = _sort_runs(img, "bright", threshold, reverse=True)

    luma = (0.299 * img[..., 0] + 0.587 * img[..., 1] + 0.114 * img[..., 2]).astype(np.uint8)
    mask = luma > threshold
    assert np.array_equal(out[~mask], img[~mask])

    for y in range(img.shape[0]):
        original = Counter(tuple(px) for px in img[y])
        sorted_row = Counter(tuple(px) for px in out[y])
        assert original == sorted_row


def test_reverse_sorts_run_not_entire_row():
    img = np.zeros((1, 6, 4), dtype=np.uint8)
    img[..., 3] = 255
    # Dark | bright run (R = 80, 200, 40) | dark
    img[0, 1, 0] = 80
    img[0, 2, 0] = 200
    img[0, 3, 0] = 40
    img[0, 1:4, 1:3] = 80  # keep luma above threshold for the run

    values = PixelSort().default_values()
    # PixelSort.apply() flips "bright"'s threshold (255 - threshold) before
    # calling _sort_runs, so 245 here reproduces the same effective
    # threshold=10 mask this test relied on before that fix.
    values.update(mode="bright", threshold=245, direction="horizontal", reverse=True)
    out = PixelSort().apply(img, values)

    # Ends stay dark (would move if the whole row were reversed).
    assert out[0, 0, 0] == 0
    assert out[0, 5, 0] == 0
    # Run sorted descending by RGB key (dominated by R): 200, 80, 40
    assert list(out[0, 1:4, 0]) == [200, 80, 40]


def test_threshold_direction_is_consistent_across_modes():
    """Higher threshold selects more of the image, in every mode.

    Before PixelSort.apply()'s internal flip, "bright" ran the opposite
    direction from "white"/"black" — the actual bug behind CLAUDE.md's A3
    (threshold's "normal" mood/randomizer intensity tag was wrong for
    "bright" specifically).
    """
    rng = np.random.default_rng(3)
    img = rng.integers(0, 256, size=(20, 20, 4), dtype=np.uint8)
    img[..., 3] = 255

    def changed_pixel_count(mode: str, threshold: int) -> int:
        values = PixelSort().default_values()
        values.update(mode=mode, threshold=threshold, direction="horizontal", reverse=False)
        out = PixelSort().apply(img, values)
        return int(np.any(out[..., :3] != img[..., :3], axis=-1).sum())

    for mode in ("bright", "white", "black"):
        low = changed_pixel_count(mode, 20)
        high = changed_pixel_count(mode, 235)
        assert high >= low, f"{mode}: expected more affected pixels at high threshold ({low} -> {high})"
