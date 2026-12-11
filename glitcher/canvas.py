"""Multi-layer document: Layer/Document, blend modes, compositing.

Qt-free by design (see project constraint: ``glitcher/`` never imports Qt).
A :class:`Layer` holds its own source pixels and its own :class:`Pipeline` —
effects are applied per layer, then layers are composited bottom-to-top
(index 0 = bottom) into the final image, same array convention as the rest
of the app: ``(H, W, 4)`` uint8 RGBA.

``Layer``/``Document`` are frozen — never mutate in place, always rebuild via
:func:`dataclasses.replace` or the ``with_*``/``add_layer``/``remove_layer``/
``move_layer`` helpers below, which do that for you.

**One deliberate exception** (Stage 4 of the pro-UI-tools plan, D47): a paint
tool (brush/fill) mutates the selected layer's ``source`` array *in place*
instead of rebuilding it. Effects themselves still never mutate; only the
paint tools do, and only on the one array the artist is actively painting
on. Rebuilding a fresh ~24MP array per brush stroke would cost tens of MB a
tick — the tools instead accumulate a stroke in a scratch buffer and commit
it to ``layer.source`` once per stroke (see ``ui/tools/``), and the
resulting patch is recorded for undo as a :class:`~ui.history.PixelPatch`
rather than a full document snapshot. The one hazard this creates: any code
path that hands out a layer's ``source`` array to more than one place (a
duplicate, an undo snapshot, a worker thread) must copy it, never share it —
see :func:`duplicate_layer` below.
"""

from __future__ import annotations

import math
import uuid
import weakref
from dataclasses import dataclass, field, replace
from typing import Callable

import numpy as np
from PIL import Image

from glitcher.blend import BLEND_MODES
from glitcher.pipeline import Pipeline

RGBFn = Callable[[np.ndarray, np.ndarray], np.ndarray]


def _blend_normal(base: np.ndarray, src: np.ndarray) -> np.ndarray:
    return src



@dataclass(frozen=True, eq=False)
class Layer:
    source: np.ndarray  # (H, W, 4) uint8 RGBA — this layer's own pixels
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    name: str = "Layer"
    pipeline: Pipeline = field(default_factory=Pipeline)
    x: int = 0
    y: int = 0
    scale: float = 1.0
    rotation: float = 0.0  # degrees, counter-clockwise
    opacity: float = 1.0  # [0, 1]
    blend_mode: str = "normal"
    visible: bool = True
    # Set only for a layer created by the Text tool (Stage 4, plan 4.3):
    # text/font/size/color/alignment, so double-clicking it in the Layers
    # panel can reopen the text dialog to re-edit instead of just renaming.
    # Mirrored in glitcher/serialize.py's layer_to_dict/layer_from_dict
    # (vincolo 8) — ui/project_io.py needs no extra handling, it already
    # round-trips whatever layer_to_dict produces.
    text_spec: dict | None = None
    # Free Transform (D62): vertical scale. None = uniform, follows ``scale``
    # (so every project/preset/test from before Free Transform is unchanged).
    scale_y: float | None = None
    # Attribution of an image taken from the explorer (WP7 review): travels with the layer
    # through undo/redo and project files, unlike the path it was opened from.
    credit: str | None = None

    def __post_init__(self) -> None:
        if self.source.ndim != 3 or self.source.shape[2] != 4:
            raise ValueError(f"layer source must be (H, W, 4) RGBA, got shape {self.source.shape}")
        if self.blend_mode not in BLEND_MODES:
            raise ValueError(f"unknown blend mode '{self.blend_mode}'")


@dataclass(frozen=True, eq=False)
class Document:
    layers: list[Layer] = field(default_factory=list)
    width: int = 0
    height: int = 0

    @classmethod
    def from_layer(cls, layer: Layer) -> "Document":
        """A single-layer document sized to that layer — the "one image = one
        layer document" case (see D26)."""
        h, w = layer.source.shape[:2]
        return cls(layers=[layer], width=w, height=h)


def find_layer(doc: Document, layer_id: str) -> Layer:
    for layer in doc.layers:
        if layer.id == layer_id:
            return layer
    raise KeyError(f"no layer with id {layer_id!r}")


def with_layer(doc: Document, layer_id: str, **changes) -> Document:
    """Return a new Document with the given layer replaced by a copy that has
    ``changes`` applied (via ``dataclasses.replace``); other layers untouched."""
    new_layers = [replace(l, **changes) if l.id == layer_id else l for l in doc.layers]
    if not any(l.id == layer_id for l in doc.layers):
        raise KeyError(f"no layer with id {layer_id!r}")
    return replace(doc, layers=new_layers)


def add_layer(doc: Document, layer: Layer, index: int | None = None) -> Document:
    new_layers = list(doc.layers)
    if index is None:
        new_layers.append(layer)
    else:
        new_layers.insert(index, layer)
    if not doc.layers:
        h, w = layer.source.shape[:2]
        return replace(doc, layers=new_layers, width=w, height=h)
    return replace(doc, layers=new_layers)


def remove_layer(doc: Document, layer_id: str) -> Document:
    new_layers = [l for l in doc.layers if l.id != layer_id]
    if len(new_layers) == len(doc.layers):
        raise KeyError(f"no layer with id {layer_id!r}")
    return replace(doc, layers=new_layers)


def move_layer(doc: Document, layer_id: str, new_index: int) -> Document:
    layers = list(doc.layers)
    old_index = next((i for i, l in enumerate(layers) if l.id == layer_id), None)
    if old_index is None:
        raise KeyError(f"no layer with id {layer_id!r}")
    layer = layers.pop(old_index)
    layers.insert(max(0, min(new_index, len(layers))), layer)
    return replace(doc, layers=layers)


# Paint tools write into a layer's array in place (D47), which no other part
# of a layer's cache key can see. A revision per array (by id, dropped when
# the array is garbage-collected) makes that edit part of the key. The array
# object itself is shared with render workers (snapshot_document), so they
# read the same revision.
_PIXEL_REVISIONS: dict[int, int] = {}


def mark_pixels_changed(source: np.ndarray) -> None:
    """Call after writing into ``source`` in place, so renders that cached
    the old pixels are recomputed."""
    key = id(source)
    if key not in _PIXEL_REVISIONS:
        weakref.finalize(source, _PIXEL_REVISIONS.pop, key, None)
    _PIXEL_REVISIONS[key] = _PIXEL_REVISIONS.get(key, 0) + 1


def layer_scales(layer: Layer) -> tuple[float, float]:
    """``(scale_x, scale_y)`` of a layer — ``scale_y`` falls back to ``scale``."""
    return layer.scale, layer.scale if layer.scale_y is None else layer.scale_y


def _pipeline_cache_key(layer: Layer, doc_scale: float) -> tuple:
    """Everything that affects the *pre-rotation* pixels (scale + pipeline) —
    excludes rotation and layer.x/y, so rotating or moving never recomputes
    the pipeline (level 1 of the two-level cache)."""
    steps_key = tuple(
        (step.effect.name, step.enabled, tuple(sorted(step.values.items())), tuple(sorted(step.mask.items())))
        for step in layer.pipeline.steps
    )
    pixels_key = (id(layer.source), _PIXEL_REVISIONS.get(id(layer.source), 0))
    return (steps_key, doc_scale, *layer_scales(layer), pixels_key)


def _layer_cache_key(layer: Layer, doc_scale: float) -> tuple:
    """Everything that affects `_render_layer_pixels`'s output (level 2:
    pipeline key + rotation) — deliberately excludes layer.x/y (position), so
    a cache keyed on this stays valid while only position changes, e.g. every
    tick of a Move-tool drag."""
    return (_pipeline_cache_key(layer, doc_scale), layer.rotation)


def _scaled_size(layer: Layer, doc_scale: float) -> tuple[int, int]:
    """``(w, h)`` of the layer's pixels after scaling, before rotation."""
    sx, sy = layer_scales(layer)
    h, w = layer.source.shape[:2]
    return max(1, round(w * sx * doc_scale)), max(1, round(h * sy * doc_scale))


def _render_pipeline_pixels(layer: Layer, doc_scale: float) -> np.ndarray:
    """Scale then run the pipeline (the expensive part, no rotation)."""
    src = layer.source
    new_w, new_h = _scaled_size(layer, doc_scale)
    if (new_w, new_h) != (src.shape[1], src.shape[0]):
        src = np.array(Image.fromarray(src, mode="RGBA").resize((new_w, new_h), Image.BICUBIC))
    return layer.pipeline.apply(src)


def _rotate_pixels(rendered: np.ndarray, rotation: float) -> np.ndarray:
    if rotation % 360 == 0:
        return rendered
    return np.array(
        Image.fromarray(rendered, mode="RGBA").rotate(
            rotation, resample=Image.BICUBIC, expand=True, fillcolor=(0, 0, 0, 0)
        )
    )


def _render_layer_pixels(layer: Layer, doc_scale: float, pipe_cache: dict | None = None) -> np.ndarray:
    """Scale, run the pipeline, rotate. Split out from placement math
    (`_transform_layer`) so it can be cached — see `_layer_cache_key`.
    ``pipe_cache`` (level 1) holds the pre-rotation output keyed by
    `_pipeline_cache_key`, so a rotation tick only redoes the rotate."""
    if pipe_cache is None:
        return _rotate_pixels(_render_pipeline_pixels(layer, doc_scale), layer.rotation)
    key = _pipeline_cache_key(layer, doc_scale)
    entry = pipe_cache.get(layer.id)
    if entry is not None and entry[0] == key:
        rendered = entry[1]
    else:
        rendered = _render_pipeline_pixels(layer, doc_scale)
        pipe_cache[layer.id] = (key, rendered)
    return _rotate_pixels(rendered, layer.rotation)


def _transform_layer(
    layer: Layer,
    doc_scale: float,
    cache: dict[str, tuple[tuple, np.ndarray]] | None = None,
) -> tuple[np.ndarray, int, int]:
    """Render one layer's pixels: apply its pipeline, then scale/rotate.

    Returns ``(rgba_uint8, placed_x, placed_y)`` — placed_x/y is where the
    transformed array's top-left corner lands on the (doc_scale-scaled)
    canvas, accounting for the extra size a rotation adds.

    ``cache`` (keyed by layer id, owned by the caller across multiple
    `render_document` calls) reuses the expensive part — scale+pipeline+
    rotate — across renders where only the layer's position changed, e.g.
    every tick of a Move-tool drag (see `ponytail:` note formerly on
    `ui/workers.PreviewWorker`, resolved here instead of in the worker so
    every caller of `render_document` — Save/Batch/CLI too — benefits).
    """
    key = _layer_cache_key(layer, doc_scale)
    cached = cache.get(layer.id) if cache is not None else None
    if cached is not None and cached[0] == key:
        rendered = cached[1]
    else:
        # Level 1 (pipeline output) lives in the same dict under "<id>#pipe",
        # so a rotation-only change skips the pipeline entirely.
        pipe_cache = _PipeView(cache, layer.id) if cache is not None else None
        rendered = _render_layer_pixels(layer, doc_scale, pipe_cache)
        if cache is not None:
            cache[layer.id] = (key, rendered)

    before_w, before_h = _scaled_size(layer, doc_scale)
    x = round(layer.x * doc_scale)
    y = round(layer.y * doc_scale)
    if layer.rotation % 360 != 0:
        after_h, after_w = rendered.shape[:2]
        x -= round((after_w - before_w) / 2)
        y -= round((after_h - before_h) / 2)

    return rendered, x, y


class _PipeView:
    """Level-1 slot of a layer inside the shared render-cache dict."""

    def __init__(self, cache: dict, layer_id: str) -> None:
        self._cache, self._slot = cache, f"{layer_id}#pipe"

    def get(self, _layer_id):
        return self._cache.get(self._slot)

    def __setitem__(self, _layer_id, value) -> None:
        self._cache[self._slot] = value


def _composite_over(base_rgb, base_a, src_rgb, src_a, blend_fn: RGBFn):
    """W3C 'source-over' compositing with a blend mode applied to color.

    All arrays are float32 in [0, 1]; alpha channels are (H, W, 1).
    """
    mixed_src = (1.0 - base_a) * src_rgb + base_a * blend_fn(base_rgb, src_rgb)
    out_a = src_a + base_a * (1.0 - src_a)
    out_premult = src_a * mixed_src + (1.0 - src_a) * base_a * base_rgb
    out_rgb = np.divide(out_premult, out_a, out=np.zeros_like(out_premult), where=out_a > 1e-6)
    return out_rgb, out_a


def render_document(
    doc: Document,
    scale: float = 1.0,
    progress: Callable[[int, int], None] | None = None,
    layer_cache: dict[str, tuple[tuple, np.ndarray]] | None = None,
) -> np.ndarray:
    """Composite every visible layer bottom-to-top into one (H, W, 4) uint8
    RGBA image at ``scale`` (1.0 = full resolution).

    ``progress(index, total)`` (1-based, over *all* layers including hidden
    ones) fires after each layer is composited — a full-res render of a
    document with several layers can take long enough to want feedback (see
    SaveWorker, HANDOFF.md Phase 5).

    ``layer_cache``, if given, is read and updated in place — pass the same
    dict across repeated calls (e.g. one owned by the GUI across every live
    preview render) to skip re-transforming layers whose pipeline/scale/
    rotation haven't changed since the last call. A one-off render (Save,
    CLI) gains nothing from it and can just omit it.
    """
    canvas_w = max(1, round(doc.width * scale))
    canvas_h = max(1, round(doc.height * scale))
    total = len(doc.layers)

    base_rgb = np.zeros((canvas_h, canvas_w, 3), dtype=np.float32)
    base_a = np.zeros((canvas_h, canvas_w, 1), dtype=np.float32)

    for i, layer in enumerate(doc.layers, start=1):
        if progress is not None:
            progress(i, total)
        if not layer.visible or layer.opacity <= 0.0:
            continue
        rendered, x, y = _transform_layer(layer, scale, cache=layer_cache)
        # Clip the placed layer to the canvas bounds before compositing —
        # a layer can be dragged partially (or fully) off-canvas.
        src_x0, src_y0 = max(0, -x), max(0, -y)
        dst_x0, dst_y0 = max(0, x), max(0, y)
        w = min(rendered.shape[1] - src_x0, canvas_w - dst_x0)
        h = min(rendered.shape[0] - src_y0, canvas_h - dst_y0)
        if w <= 0 or h <= 0:
            continue

        region = rendered[src_y0 : src_y0 + h, src_x0 : src_x0 + w].astype(np.float32) / 255.0
        src_rgb, src_a = region[..., :3], region[..., 3:4] * layer.opacity

        base_slice = np.s_[dst_y0 : dst_y0 + h, dst_x0 : dst_x0 + w]
        out_rgb, out_a = _composite_over(
            base_rgb[base_slice], base_a[base_slice], src_rgb, src_a, BLEND_MODES[layer.blend_mode]
        )
        base_rgb[base_slice], base_a[base_slice] = out_rgb, out_a

    out = np.concatenate([base_rgb, base_a], axis=2)
    return np.clip(out * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _layer_placement(layer: Layer, doc_scale: float) -> tuple[int, int, int, int]:
    """``(x, y, w, h)`` of a layer's transformed bounding box — size math
    only, no pixel work (no pipeline, no resize/rotate), so it's cheap
    enough to call on every mouse move during a drag."""
    w, h = _scaled_size(layer, doc_scale)
    x = round(layer.x * doc_scale)
    y = round(layer.y * doc_scale)
    if layer.rotation % 360 != 0:
        rad = math.radians(layer.rotation)
        new_w = round(abs(w * math.cos(rad)) + abs(h * math.sin(rad)))
        new_h = round(abs(w * math.sin(rad)) + abs(h * math.cos(rad)))
        x -= round((new_w - w) / 2)
        y -= round((new_h - h) / 2)
        w, h = new_w, new_h
    return x, y, w, h


def with_canvas_size(doc: Document, width: int, height: int) -> Document:
    """Return a new Document with the canvas resized to ``(width, height)``.

    Layers keep their x/y/scale as-is — a layer that ends up outside the new
    bounds is simply clipped by :func:`render_document`, not removed; drag it
    (or resize again) to bring it back into view.
    """
    return replace(doc, width=max(1, width), height=max(1, height))


def document_bounds(doc: Document) -> tuple[int, int, int, int]:
    """Union bounding box ``(x0, y0, x1, y1)`` of every layer's transformed
    placement, at document scale 1.0 — used by "Fit Canvas to Layers".
    Includes hidden layers (canvas size is structural, not render-time).
    Falls back to the current canvas size if there are no layers.
    """
    if not doc.layers:
        return 0, 0, doc.width, doc.height
    x0 = y0 = x1 = y1 = None
    for layer in doc.layers:
        lx, ly, w, h = _layer_placement(layer, 1.0)
        x0 = lx if x0 is None else min(x0, lx)
        y0 = ly if y0 is None else min(y0, ly)
        x1 = lx + w if x1 is None else max(x1, lx + w)
        y1 = ly + h if y1 is None else max(y1, ly + h)
    return x0, y0, x1, y1


def document_to_layer_point(layer: Layer, x: float, y: float) -> tuple[float, float]:
    """Inverse of the placement math in ``_transform_layer``/``_layer_placement``:
    a point in *document* space (full resolution — the caller divides a
    scene-space click by the current preview scale first, see plan 4.1.5)
    to a point in the layer's own pixel space, at its native (unscaled)
    resolution.

    Used by the paint tools (Stage 4) to know which layer pixel a canvas
    click corresponds to — reuses ``_layer_placement`` (rather than
    re-deriving the rotated bounding box) so the forward and inverse math
    can never drift apart. Tested via round-trip against the forward
    placement for scaled and rotated layers (tests/test_canvas.py):
    exact but for the sub-pixel error `_layer_placement`'s own ``round()``
    calls introduce.
    """
    after_x, after_y, after_w, after_h = _layer_placement(layer, 1.0)
    sx, sy = layer_scales(layer)
    before_w, before_h = _scaled_size(layer, 1.0)

    rel_after_x = (x - after_x) - after_w / 2
    rel_after_y = (y - after_y) - after_h / 2

    if layer.rotation % 360 != 0:
        # Inverse of the rotation PIL's Image.rotate(angle, expand=True)
        # applies — empirically confirmed (not just derived) to be
        # equivalent to R(-angle) forward, so R(+angle) inverts it, using
        # the ordinary (not PIL's y-down-flipped) CCW rotation matrix.
        rad = math.radians(layer.rotation)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        rel_before_x = rel_after_x * cos_a - rel_after_y * sin_a
        rel_before_y = rel_after_x * sin_a + rel_after_y * cos_a
    else:
        rel_before_x, rel_before_y = rel_after_x, rel_after_y

    before_x = rel_before_x + before_w / 2
    before_y = rel_before_y + before_h / 2
    return before_x / sx, before_y / sy


def layer_at(doc: Document, x: int, y: int) -> Layer | None:
    """Hit-test the topmost visible layer whose transformed bounding box
    contains document point ``(x, y)`` (bounding-box test, not per-pixel
    alpha — good enough for click-to-select in v1)."""
    for layer in reversed(doc.layers):
        if not layer.visible:
            continue
        lx, ly, w, h = _layer_placement(layer, 1.0)
        if lx <= x < lx + w and ly <= y < ly + h:
            return layer
    return None


def duplicate_layer(doc: Document, layer_id: str, offset: int = 20) -> tuple[Document, Layer]:
    """Insert a copy of a layer right above it — new id, own copy of the
    pixels — and nudged by ``offset`` so it isn't hidden exactly behind the
    original.

    Stage 4 of the pro-UI-tools plan made this a real pixel copy instead of
    sharing the array: a paint tool mutates ``layer.source`` in place (the
    one deliberate exception to this module's immutability rule, see the
    module docstring), so painting on a duplicate would otherwise paint the
    original too.
    """
    layer = find_layer(doc, layer_id)
    index = doc.layers.index(layer)
    copy = replace(
        layer,
        id=uuid.uuid4().hex,
        name=f"{layer.name} copy",
        source=np.array(layer.source),
        x=layer.x + offset,
        y=layer.y + offset,
        pipeline=Pipeline(steps=list(layer.pipeline.steps)),
    )
    return add_layer(doc, copy, index=index + 1), copy


def flip_layer(doc: Document, layer_id: str, horizontal: bool) -> tuple[Document, Layer]:
    """Mirror a layer's pixels horizontally or vertically.

    Returns a layer with a *new id*, not a mutated one: undo/redo restores a
    layer's pixels by id from the session's source table (see
    ``MainWindow._layer_sources``), so rewriting pixels under an existing id
    would make the flip un-undoable.
    """
    layer = find_layer(doc, layer_id)
    index = doc.layers.index(layer)
    flipped = np.ascontiguousarray(np.flip(layer.source, axis=1 if horizontal else 0))
    new_layer = replace(layer, id=uuid.uuid4().hex, source=flipped)
    layers = list(doc.layers)
    layers[index] = new_layer
    return replace(doc, layers=layers), new_layer


def _baked_layer(doc: Document, layers: list[Layer], name: str) -> Layer:
    """Render ``layers`` (in order) at canvas size into one flat layer.

    The result is anchored at (0, 0) with no scale/rotation/effects left to
    apply — the pixels *are* the composite. Anything outside the canvas is
    cropped, which is what "bake it down" means here (use Image ▸ Fit Canvas
    to Layers first to keep it all).
    """
    staged = Document(layers=layers, width=doc.width, height=doc.height)
    # Attribution must survive baking: distinct credits are kept, in stack order, without duplicates.
    credits = list(dict.fromkeys(l.credit for l in layers if l.credit))
    return Layer(source=render_document(staged, scale=1.0), name=name, credit="\n".join(credits) or None)


def merge_down(doc: Document, layer_id: str) -> tuple[Document, Layer]:
    """Flatten a layer into the one below it, keeping the lower layer's name
    and stack position. Hidden layers contribute nothing, as when rendering."""
    layer = find_layer(doc, layer_id)
    index = doc.layers.index(layer)
    if index == 0:
        raise ValueError("the bottom layer has nothing to merge down into")
    below = doc.layers[index - 1]
    merged = _baked_layer(doc, [below, layer], below.name)
    layers = [l for l in doc.layers if l.id not in (layer.id, below.id)]
    layers.insert(index - 1, merged)
    return replace(doc, layers=layers), merged


def flatten(doc: Document) -> tuple[Document, Layer]:
    """Collapse the whole document into a single layer holding the composite."""
    if not doc.layers:
        raise ValueError("nothing to flatten")
    merged = _baked_layer(doc, list(doc.layers), "Flattened")
    return replace(doc, layers=[merged]), merged
