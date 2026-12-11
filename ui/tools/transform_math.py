"""Pure geometry of Free Transform (no Qt, unit-tested in tests/test_transform_math.py).

A layer's box is described in document pixels by its centre, its scales
(``sx``/``sy`` against the source size ``w0 x h0``) and a counter-clockwise
rotation in degrees — the same convention as ``glitcher/canvas.py`` (the
centre is invariant under rotation, see ``_transform_layer``).  Documents are
y-down, so a visual counter-clockwise turn maps a local offset ``(lx, ly)`` to
``(lx cos + ly sin, -lx sin + ly cos)``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

MIN_SCALE = 0.05
MAX_SCALE = 10.0
SNAP_DEGREES = 15.0


@dataclass(frozen=True)
class Box:
    cx: float
    cy: float
    sx: float
    sy: float
    rot: float
    w0: int  # source width (layer pixels)
    h0: int

    @property
    def w(self) -> float:
        return self.w0 * self.sx

    @property
    def h(self) -> float:
        return self.h0 * self.sy

    def to_doc(self, lx: float, ly: float) -> tuple[float, float]:
        c, s = math.cos(math.radians(self.rot)), math.sin(math.radians(self.rot))
        return self.cx + lx * c + ly * s, self.cy - lx * s + ly * c

    def to_local(self, px: float, py: float) -> tuple[float, float]:
        c, s = math.cos(math.radians(self.rot)), math.sin(math.radians(self.rot))
        dx, dy = px - self.cx, py - self.cy
        return dx * c - dy * s, dx * s + dy * c

    def handle_local(self, handle: tuple[int, int]) -> tuple[float, float]:
        return handle[0] * self.w / 2, handle[1] * self.h / 2

    def handle_doc(self, handle: tuple[int, int]) -> tuple[float, float]:
        return self.to_doc(*self.handle_local(handle))

    def contains(self, px: float, py: float) -> bool:
        lx, ly = self.to_local(px, py)
        return abs(lx) <= self.w / 2 and abs(ly) <= self.h / 2

    def top_left(self) -> tuple[float, float]:
        """Where ``Layer.x/y`` go for this box (unrotated top-left of the box)."""
        return self.cx - self.w / 2, self.cy - self.h / 2


CORNERS = ((-1, -1), (1, -1), (1, 1), (-1, 1))
SIDES = ((0, -1), (1, 0), (0, 1), (-1, 0))
HANDLES = CORNERS + SIDES


def box_from_layer(layer) -> Box:
    sx = layer.scale
    sy = layer.scale if layer.scale_y is None else layer.scale_y
    h0, w0 = layer.source.shape[:2]
    bw, bh = max(1, round(w0 * sx)), max(1, round(h0 * sy))  # what the renderer uses
    return Box(layer.x + bw / 2, layer.y + bh / 2, sx, sy, float(layer.rotation) % 360, w0, h0)


def layer_changes(box: Box) -> dict:
    """The ``Layer`` fields that realise ``box`` (for ``with_layer``)."""
    bw, bh = max(1, round(box.w)), max(1, round(box.h))
    return {
        "x": round(box.cx - bw / 2),
        "y": round(box.cy - bh / 2),
        "scale": box.sx,
        "scale_y": None if abs(box.sx - box.sy) < 1e-9 else box.sy,
        "rotation": box.rot % 360,
    }


def hit_handle(box: Box, px: float, py: float, screen_scale: float, radius_px: float) -> tuple[int, int] | None:
    """The handle within ``radius_px`` *screen* pixels of the point (corners win)."""
    lx, ly = box.to_local(px, py)
    for handle in HANDLES:
        hx, hy = box.handle_local(handle)
        if math.hypot(lx - hx, ly - hy) * screen_scale <= radius_px:
            return handle
    return None


def near_corner(box: Box, px: float, py: float, screen_scale: float, radius_px: float) -> bool:
    lx, ly = box.to_local(px, py)
    return any(
        math.hypot(lx - box.handle_local(c)[0], ly - box.handle_local(c)[1]) * screen_scale <= radius_px
        for c in CORNERS
    )


def resize(box: Box, handle: tuple[int, int], point: tuple[float, float],
           proportional: bool, from_center: bool) -> Box:
    """``box`` after dragging ``handle`` to document ``point``.

    Corners keep the aspect when ``proportional``; sides move one axis only;
    ``from_center`` keeps the centre fixed instead of the opposite handle."""
    hx, hy = handle
    qx, qy = box.to_local(*point)
    w, h = box.w, box.h
    new_w = w if hx == 0 else (2 * hx * qx if from_center else hx * qx + w / 2)
    new_h = h if hy == 0 else (2 * hy * qy if from_center else hy * qy + h / 2)
    if proportional and hx and hy:
        factor = max(new_w / w, new_h / h)
        new_w, new_h = w * factor, h * factor
    sx = min(MAX_SCALE, max(MIN_SCALE, box.sx * new_w / w))
    sy = min(MAX_SCALE, max(MIN_SCALE, box.sy * new_h / h))
    new_w, new_h = box.w0 * sx, box.h0 * sy
    # Centre moves half the size change toward the dragged handle.
    ox = 0.0 if (from_center or hx == 0) else hx * (new_w - w) / 2
    oy = 0.0 if (from_center or hy == 0) else hy * (new_h - h) / 2
    cx, cy = box.to_doc(ox, oy)
    return replace(box, cx=cx, cy=cy, sx=sx, sy=sy)


def pointer_angle(box: Box, point: tuple[float, float]) -> float:
    """Visual counter-clockwise angle (degrees) of ``point`` around the centre."""
    return math.degrees(math.atan2(-(point[1] - box.cy), point[0] - box.cx))


def rotate(box: Box, press: tuple[float, float], point: tuple[float, float], snap: bool) -> Box:
    """``box`` turned by the angle the pointer swept since ``press``; ``snap``
    rounds the result to 15 degree steps."""
    rot = box.rot + pointer_angle(box, point) - pointer_angle(box, press)
    if snap:
        rot = round(rot / SNAP_DEGREES) * SNAP_DEGREES
    return replace(box, rot=rot % 360)
