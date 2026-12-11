"""Convert a numpy RGBA array to a Qt image — shared by the preview and the
per-step pipeline thumbnails.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtGui import QImage


def array_to_qimage(arr: np.ndarray) -> QImage:
    h, w = arr.shape[:2]
    contiguous = np.ascontiguousarray(arr)
    return QImage(contiguous.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()
