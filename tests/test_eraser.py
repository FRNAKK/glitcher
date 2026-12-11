"""Eraser compositing: coverage removes alpha, never touches color."""

import numpy as np

from ui.tools.eraser import erase


def test_full_coverage_erases_to_transparent_and_keeps_rgb():
    before = np.full((2, 2, 4), 200, dtype=np.uint8)
    after = erase(before, np.full((2, 2), 255, dtype=np.uint8))
    assert (after[..., 3] == 0).all()
    assert (after[..., :3] == 200).all()


def test_partial_and_zero_coverage():
    before = np.full((1, 2, 4), 255, dtype=np.uint8)
    after = erase(before, np.array([[0, 128]], dtype=np.uint8))
    assert after[0, 0, 3] == 255
    assert 125 <= after[0, 1, 3] <= 128
    assert before[0, 1, 3] == 255  # input untouched
