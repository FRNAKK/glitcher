"""Pixel selections as masks (WP5, D63).

A selection is an ``(H, W)`` uint8 raster in *document* coordinates at full
resolution, 255 = selected, 0 = not (anti-aliased edges in between). ``None``
means "no selection" everywhere. Everything here is Qt-free and pure: inputs
are never modified.

The bridge to the rest of the engine is :func:`to_layer_mask`, which resamples
a selection into a layer's own pixel grid — the same shape a painted mask
(``glitcher/mask.py``) uses, so a selection becomes an effect mask for free.
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from glitcher.canvas import Layer, document_to_layer_point

MODES = ("replace", "add", "subtract", "intersect")
SUPERSAMPLE = 4  # anti-aliasing factor for shapes


def empty(height: int, width: int) -> np.ndarray:
    return np.zeros((height, width), dtype=np.uint8)


def full(height: int, width: int) -> np.ndarray:
    return np.full((height, width), 255, dtype=np.uint8)


def _draw_shape(height: int, width: int, bbox: tuple[float, float, float, float], draw) -> np.ndarray:
    """Rasterize with 4x supersampling, but only inside ``bbox`` (clipped to
    the raster) — a full-document supersampled canvas would cost hundreds of
    MB on a large photo."""
    out = empty(height, width)
    x0 = max(0, int(np.floor(bbox[0])) - 1)
    y0 = max(0, int(np.floor(bbox[1])) - 1)
    x1 = min(width, int(np.ceil(bbox[2])) + 1)
    y1 = min(height, int(np.ceil(bbox[3])) + 1)
    if x1 <= x0 or y1 <= y0:
        return out
    k = SUPERSAMPLE
    big = Image.new("L", ((x1 - x0) * k, (y1 - y0) * k), 0)
    draw(ImageDraw.Draw(big), lambda x, y: ((x - x0) * k - 0.5, (y - y0) * k - 0.5))
    small = big.resize((x1 - x0, y1 - y0), Image.BOX)
    out[y0:y1, x0:x1] = np.asarray(small)
    return out


def rect(height: int, width: int, x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    xa, xb, ya, yb = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)

    def coverage(n: int, lo: float, hi: float) -> np.ndarray:  # exact 1-D pixel coverage
        edges = np.arange(n, dtype=np.float32)
        return np.clip(np.minimum(edges + 1, hi) - np.maximum(edges, lo), 0.0, 1.0)

    cover = coverage(height, ya, yb)[:, None] * coverage(width, xa, xb)[None, :]
    return np.round(cover * 255).astype(np.uint8)


def ellipse(height: int, width: int, x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    xa, xb, ya, yb = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)

    def draw(d, to_big):
        (ax, ay), (bx, by) = to_big(xa, ya), to_big(xb, yb)
        d.ellipse([ax, ay, bx - 1, by - 1], fill=255)

    return _draw_shape(height, width, (xa, ya, xb, yb), draw)


def polygon(height: int, width: int, points: Sequence[tuple[float, float]]) -> np.ndarray:
    if len(points) < 3:
        return empty(height, width)
    xs, ys = [p[0] for p in points], [p[1] for p in points]

    def draw(d, to_big):
        d.polygon([to_big(x, y) for x, y in points], fill=255)

    return _draw_shape(height, width, (min(xs), min(ys), max(xs), max(ys)), draw)


def combine(current: np.ndarray | None, new: np.ndarray, mode: str) -> np.ndarray:
    """``new`` merged into ``current`` — replace | add | subtract | intersect."""
    if mode not in MODES:
        raise ValueError(f"unknown selection mode {mode!r}")
    if mode == "replace" or (current is None and mode == "add"):
        return np.array(new)
    if current is None:  # subtract / intersect with nothing selected
        return empty(*new.shape)
    if current.shape != new.shape:
        raise ValueError("selections must have the same shape")
    if mode == "add":
        return np.maximum(current, new)
    if mode == "intersect":
        return np.minimum(current, new)
    return (current.astype(np.uint16) * (255 - new.astype(np.uint16)) // 255).astype(np.uint8)  # subtract


def invert(sel: np.ndarray) -> np.ndarray:
    return 255 - sel


def feather(sel: np.ndarray, radius: float) -> np.ndarray:
    if radius <= 0:
        return np.array(sel)
    img = Image.fromarray(sel, mode="L").filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(img).copy()


def bounds(sel: np.ndarray) -> tuple[int, int, int, int] | None:
    """``(x0, y0, x1, y1)`` (exclusive end) of the non-zero pixels, or None."""
    ys, xs = np.nonzero(sel)
    if xs.size == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def is_empty(sel: np.ndarray | None) -> bool:
    return sel is None or not sel.any()


def _layer_to_document_affine(layer: Layer) -> tuple[np.ndarray, np.ndarray]:
    """``(M, t)`` with ``doc = M @ layer_point + t``. ``document_to_layer_point``
    is affine, so three probes give its matrix exactly; inverting that reuses
    the canvas's placement math instead of re-deriving it here (so any later
    change to it, e.g. non-uniform scale, is inherited)."""
    o = np.array(document_to_layer_point(layer, 0.0, 0.0))
    a = np.array(document_to_layer_point(layer, 1.0, 0.0)) - o
    b = np.array(document_to_layer_point(layer, 0.0, 1.0)) - o
    m_inv = np.array([[a[0], b[0]], [a[1], b[1]]])  # layer = m_inv @ doc + o
    m = np.linalg.inv(m_inv)
    return m, -m @ o


def to_layer_mask(
    sel: np.ndarray, layer: Layer, box: tuple[int, int, int, int] | None = None
) -> np.ndarray:
    """``sel`` resampled (nearest) onto the layer's own pixel grid: a
    ``(h, w)`` uint8 raster, 0 where the layer pixel lands outside the
    selection or outside the document. ``box`` = ``(x0, y0, x1, y1)`` in
    layer pixels computes just that region (brush strokes touch a small one).
    Vectorized over the grid — no per-pixel Python."""
    src_h, src_w = layer.source.shape[:2]
    x0, y0, x1, y1 = box if box is not None else (0, 0, src_w, src_h)
    m, t = _layer_to_document_affine(layer)
    lx = np.arange(x0, x1, dtype=np.float64) + 0.5
    ly = np.arange(y0, y1, dtype=np.float64) + 0.5
    dx = m[0, 0] * lx[None, :] + m[0, 1] * ly[:, None] + t[0]
    dy = m[1, 0] * lx[None, :] + m[1, 1] * ly[:, None] + t[1]
    xi, yi = np.floor(dx).astype(np.int64), np.floor(dy).astype(np.int64)
    sh, sw = sel.shape
    inside = (xi >= 0) & (xi < sw) & (yi >= 0) & (yi < sh)
    out = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
    out[inside] = sel[yi[inside], xi[inside]]
    return out


def apply_weight(before: np.ndarray, after: np.ndarray, weight: np.ndarray) -> np.ndarray:
    """``before`` moved toward ``after`` by ``weight`` (0-255, same H×W)."""
    w = weight.astype(np.float32)[..., None] / 255.0
    return np.clip(before.astype(np.float32) * (1 - w) + after.astype(np.float32) * w + 0.5, 0, 255).astype(np.uint8)
