"""Pure zoom math for the canvas (``ui/preview.py``) — no Qt, unit-tested."""

from __future__ import annotations

MIN_ZOOM = 0.1
MAX_ZOOM = 8.0


def clamped_zoom_target(current: float, factor: float, lo: float = MIN_ZOOM, hi: float = MAX_ZOOM) -> float:
    """``current * factor`` kept in [lo, hi] — but never moving *against* the
    requested direction (a fit-to-window zoom below ``lo``, or above ``hi``
    for a tiny image, must not turn a zoom-out into a zoom-in)."""
    target = max(lo, min(hi, current * factor))
    if (factor < 1 and target > current) or (factor > 1 and target < current):
        return current
    return target


def zoom_for_rect(view_w: float, view_h: float, rect_w: float, rect_h: float,
                  lo: float = MIN_ZOOM, hi: float = MAX_ZOOM) -> float:
    """The zoom at which a ``rect_w`` x ``rect_h`` scene rectangle exactly
    fills a ``view_w`` x ``view_h`` viewport, clamped to [lo, hi]. The view is
    then centered on the rectangle's center (``zoom_to_rect``)."""
    if rect_w <= 0 or rect_h <= 0 or view_w <= 0 or view_h <= 0:
        return max(lo, min(hi, 1.0))
    return max(lo, min(hi, min(view_w / rect_w, view_h / rect_h)))


def zoom_at_progress(start: float, end: float, t: float) -> float:
    """The zoom ``t`` (0..1) of the way from ``start`` to ``end``, interpolated
    geometrically so a 10% → 100% move feels as even as 100% → 1000%. At
    ``t >= 1`` it is exactly ``end`` (no float drift on the last frame)."""
    if t >= 1.0 or start <= 0 or end <= 0:
        return end
    if t <= 0.0:
        return start
    return start * (end / start) ** t
