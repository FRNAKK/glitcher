"""The built-in "Example" image: procedural, deterministic, no asset on disk.

Made to be glitched: saturated gradients, hard-edged shapes, fine detail and
smooth areas side by side. Qt-free; returns RGBA uint8 like ``load_image``.
"""

from __future__ import annotations

import numpy as np

# 1600x1000 (the plan said 2400x1600): ~150 ms and 6 MB instead of ~350 ms and 15 MB, still
# larger than the preview cap so the preview/full-resolution paths both get exercised.
SAMPLE_SIZE = (1600, 1000)  # width, height
SAMPLE_NAME = "Example"


def _hsv(h: np.ndarray, s: float, v: float) -> np.ndarray:
    """Hue array (0..1) at fixed saturation/value -> (..., 3) float RGB."""
    k = (h[..., None] * 6 + np.array([0.0, 4.0, 2.0])) % 6
    return v - v * s * np.clip(np.minimum(k, 4 - k), 0, 1)


def make_sample_image(width: int = SAMPLE_SIZE[0], height: int = SAMPLE_SIZE[1]) -> np.ndarray:
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    u, v = xx / width, yy / height
    img = _hsv(((u * 0.8 + v * 0.25 + 0.55) % 1.0), 0.85, 0.95)  # saturated diagonal rainbow

    # smooth zone: a dark vignette-like soft blob, lower left
    soft = np.clip(1 - np.hypot(u - 0.2, (v - 0.72) * 1.4) / 0.28, 0, 1) ** 1.5
    img = img * (1 - soft[..., None] * 0.85) + soft[..., None] * np.array([0.12, 0.10, 0.28])

    # hard-edged shapes: sun disc, ring, rectangle
    disc = np.hypot(u - 0.72, (v - 0.32) * height / width) < 0.17
    img[disc] = (1.0, 0.86, 0.1)
    ring = np.abs(np.hypot(u - 0.72, (v - 0.32) * height / width) - 0.23) < 0.012
    img[ring] = (0.05, 0.05, 0.1)
    img[int(height * 0.58):int(height * 0.9), int(width * 0.46):int(width * 0.78)] = (0.96, 0.96, 0.92)

    # fine detail inside that rectangle: a line grid and a checker
    box = (slice(int(height * 0.58), int(height * 0.9)), slice(int(width * 0.46), int(width * 0.78)))
    gy, gx = yy[box], xx[box]
    lines = ((gx % 6 < 1) | (gy % 6 < 1)) & (gx < width * 0.62)
    checker = (((gx // 4) + (gy // 4)) % 2 == 0) & (gx >= width * 0.62)
    cell = img[box]
    cell[lines] = (0.1, 0.1, 0.15)
    cell[checker] = (0.9, 0.1, 0.4)
    img[box] = cell

    # black-and-white bars (hard vertical edges) across the top left
    bars = (xx < width * 0.4) & (yy < height * 0.14) & (((xx // 18) % 2) == 0)
    img[bars] = (0.04, 0.04, 0.06)

    # a band of fine seeded noise: texture the sorters and shifters can bite on
    rng = np.random.default_rng(7)
    band = slice(int(height * 0.9), height)
    img[band] = np.clip(img[band] * 0.5 + rng.random((height - band.start, width, 1), dtype=np.float32) * 0.5, 0, 1)

    out = np.empty((height, width, 4), np.uint8)
    out[..., :3] = np.rint(np.clip(img, 0, 1) * 255)
    out[..., 3] = 255
    return out
