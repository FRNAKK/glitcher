"""Eraser tool (E) — the Brush with the opposite compositing: its coverage
lowers the layer's alpha instead of laying color on top. Same size/hardness/
opacity options, same one-patch-per-stroke undo; its own instance, so its
settings don't follow the Brush's (as in Photoshop)."""

from __future__ import annotations

import numpy as np

from ui.tools.base import ToolContext
from ui.tools.brush import BrushTool

# The wet stroke is previewed in neutral grey: the real result (transparency)
# only shows once the stroke is committed and the canvas re-renders.
PREVIEW_COLOR = (128, 128, 128)


def erase(before: np.ndarray, coverage: np.ndarray) -> np.ndarray:
    """``before`` with its alpha scaled down by ``coverage`` (0-255)."""
    after = np.array(before)
    remaining = 1.0 - coverage.astype(np.float32) / 255.0
    after[..., 3] = np.clip(before[..., 3].astype(np.float32) * remaining + 0.5, 0, 255).astype(np.uint8)
    return after


class EraserTool(BrushTool):
    name = "eraser"
    label = "Eraser"
    icon = "eraser"
    shortcut = "E"
    hint = 'Eraser: drag to erase to transparency · " [ " / " ] " to resize · Alt+click samples'

    def _stroke_color(self, ctx: ToolContext) -> tuple[int, int, int]:
        return PREVIEW_COLOR

    def _apply_stroke(self, before: np.ndarray, coverage: np.ndarray, ctx: ToolContext) -> np.ndarray:
        return erase(before, coverage)
