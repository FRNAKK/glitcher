"""Shared fixtures: a deterministic RGBA test image."""

from __future__ import annotations

import numpy as np
import pytest

import glitcher.effects  # noqa: F401 — register all effects


@pytest.fixture
def rgba_image() -> np.ndarray:
    rng = np.random.default_rng(42)
    return rng.integers(0, 256, size=(64, 96, 4), dtype=np.uint8)


@pytest.fixture
def small_rgba_image() -> np.ndarray:
    rng = np.random.default_rng(7)
    return rng.integers(0, 256, size=(16, 16, 4), dtype=np.uint8)


@pytest.fixture(scope="session")
def qapp():
    """Offscreen QGuiApplication for tests that need Qt pixmaps/icons."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])
