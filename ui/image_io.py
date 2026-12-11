"""Image load/save helpers — always work with (H, W, 4) uint8 RGBA arrays."""

from __future__ import annotations

import io
import logging
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import pillow_heif
from PIL import Image, ImageCms, ImageOps

logger = logging.getLogger(__name__)

pillow_heif.register_heif_opener()  # lets Image.open() read .heic/.heif (iPhone photos)

# Qt-free list of openable extensions (the GUI's drop/open filter in
# ui/window/preview.py:IMAGE_EXTS carries the same set).
IMAGE_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff",
    ".avif", ".jp2", ".j2k", ".gif", ".ico", ".heic", ".heif",
})


MAX_EXIF_BYTES = 1_000_000  # untrusted input: a bigger EXIF block is dropped, not copied


@lru_cache(maxsize=1)
def srgb_profile_bytes() -> bytes:
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


_STRIPS = 4  # lcms releases the GIL: 4 strips make a 48 MP conversion ~3.5x faster (1.4 s -> 0.4 s)
_TRANSFORM_MODES = ("RGB", "L", "CMYK")


def _is_srgb(icc: bytes) -> bool:
    """True for sRGB itself (byte-identical to ours, or described as sRGB but not the *linear* variant)."""
    if icc == srgb_profile_bytes():
        return True
    desc = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc))).lower()
    return "srgb" in desc and "linear" not in desc


@lru_cache(maxsize=4)
def _transform(icc: bytes, mode: str):
    src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
    dst = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
    return ImageCms.buildTransform(src, dst, mode, "RGB")


def _apply_in_strips(img: Image.Image, transform) -> Image.Image:
    n = max(1, min(_STRIPS, img.height // 256))
    edges = [img.height * i // n for i in range(n + 1)]

    def one(i: int) -> Image.Image:
        return ImageCms.applyTransform(img.crop((0, edges[i], img.width, edges[i + 1])), transform)

    with ThreadPoolExecutor(n) as pool:
        parts = list(pool.map(one, range(n)))
    out = Image.new("RGB", img.size)
    for i, part in enumerate(parts):
        out.paste(part, (0, edges[i]))
    return out


def _to_srgb(img: Image.Image, icc: bytes | None) -> Image.Image:
    """Convert ``img`` from its embedded profile to sRGB (P8: the one place it
    happens, at open). A missing, sRGB or malformed profile leaves the pixels
    untouched — never raises, so a hostile ICC cannot block opening a file."""
    if not icc:
        return img
    try:
        if _is_srgb(icc):
            return img
        work = img
        if work.mode == "P":
            work = work.convert("RGBA" if "transparency" in work.info else "RGB")
        alpha = work.getchannel("A") if work.mode in ("RGBA", "LA") else None
        if work.mode in ("RGBA", "LA"):
            work = work.convert("RGB" if work.mode == "RGBA" else "L")
        if work.mode not in _TRANSFORM_MODES:
            return img
        out = _apply_in_strips(work, _transform(icc, work.mode))
    except Exception as exc:  # noqa: BLE001 — ImageCms raises PyCMSError/OSError/ValueError
        logger.warning("ignoring unusable ICC profile (%s); pixels left as stored", exc)
        return img
    if alpha is not None:
        out.putalpha(alpha)
    return out


def load_image(path: str | Path) -> np.ndarray:
    opened = Image.open(path)
    icc = opened.info.get("icc_profile")
    transposed = ImageOps.exif_transpose(opened)
    img = _to_srgb(transposed if transposed is not None else opened, icc).convert("RGBA")
    return np.asarray(img, dtype=np.uint8).copy()


_EXIF_IFD, _GPS_IFD, _INTEROP_IFD = 0x8769, 0x8825, 0xA005
# Descriptive IFD0 tags only (Description, Make, Model, Software, DateTime, Artist, Copyright).
# Structural ones (width, height, strips, compression…) would overwrite the real file's.
_IFD0_KEEP = (0x010E, 0x010F, 0x0110, 0x0131, 0x0132, 0x013B, 0x8298)


def read_exif(path: str | Path) -> bytes | None:
    """The source file's descriptive EXIF as bytes, ready for ``save_image(exif=...)``,
    or ``None`` (none, oversized, unreadable). Whitelist: the Exif and GPS IFDs plus a
    few IFD0 tags — never structural TIFF tags, never Orientation (``load_image``
    already rotated the pixels)."""
    try:
        with Image.open(path) as im:
            src = im.getexif()
            out = Image.Exif()
            for tag in _IFD0_KEEP:
                if tag in src:
                    out[tag] = src[tag]
            for ifd in (_EXIF_IFD, _GPS_IFD):
                values = {k: v for k, v in src.get_ifd(ifd).items() if k != _INTEROP_IFD}
                if values:
                    out.get_ifd(ifd).update(values)
            data = out.tobytes() if len(out) or any(out.get_ifd(i) for i in (_EXIF_IFD, _GPS_IFD)) else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("could not read EXIF from %s: %s", path, exc)
        return None
    return data if data and len(data) <= MAX_EXIF_BYTES else None


def save_image(
    arr: np.ndarray, path: str | Path, *, quality: int | None = None, exif: bytes | None = None
) -> None:
    """``quality`` (1-100) only applies to JPEG/WebP; ignored (with no error)
    for lossless formats. ``None`` keeps each format's previous default.
    The pixels are sRGB (P8), so the file is tagged with an sRGB profile.
    ``exif`` is written only when given (the opt-in); otherwise no metadata."""
    if arr.ndim != 3 or arr.shape[2] != 4:
        raise ValueError(f"expected (H, W, 4) RGBA array, got shape {arr.shape}")
    out_path = Path(path)
    suffix = out_path.suffix.lower()
    img = Image.fromarray(arr, mode="RGBA")
    extra = {"icc_profile": srgb_profile_bytes()}
    if exif:
        extra["exif"] = exif
    if suffix in {".jpg", ".jpeg"}:
        img.convert("RGB").save(out_path, quality=quality if quality is not None else 95, **extra)
    elif suffix == ".webp":
        img.save(out_path, quality=quality if quality is not None else 80, **extra)
    elif suffix in {".png", ".tif", ".tiff"}:
        img.save(out_path, **extra)
    else:
        img.save(out_path)


def downscale_for_preview(arr: np.ndarray, max_side: int) -> np.ndarray:
    h, w = arr.shape[:2]
    longest = max(h, w)
    if longest <= max_side:
        return arr
    scale = max_side / float(longest)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    img = Image.fromarray(arr, mode="RGBA").resize((new_w, new_h), Image.BILINEAR)
    return np.asarray(img, dtype=np.uint8).copy()


ANIMATION_FORMATS = (".gif", ".webp", ".png")


def save_animation(
    frames: list[np.ndarray], path: str | Path, *, fps: int = 12, quality: int | None = None
) -> Path:
    """Write a sequence of RGBA frames as an animation.

    ``.gif`` and ``.webp`` become a single looping file; any other suffix
    writes a numbered image sequence (``name_0001.png``, …) next to ``path``,
    which is the honest answer for "export video" without dragging in ffmpeg
    — the frames go straight into whatever video tool the artist already uses.

    Returns the path actually written (the file, or the first frame of a
    sequence).
    """
    if not frames:
        raise ValueError("no frames to save")
    out_path = Path(path)
    suffix = out_path.suffix.lower()
    duration = max(20, round(1000 / max(1, fps)))  # ms per frame; browsers floor ~20ms
    images = [Image.fromarray(f, mode="RGBA") for f in frames]

    if suffix == ".gif":
        # GIF is 8-bit: quantize per frame so each keeps its own palette
        # (glitch frames can differ wildly in color from one to the next).
        quantized = [im.convert("RGB").quantize(colors=256, method=Image.MEDIANCUT) for im in images]
        quantized[0].save(
            out_path,
            save_all=True,
            append_images=quantized[1:],
            duration=duration,
            loop=0,
            disposal=2,
            optimize=False,
        )
    elif suffix == ".webp":
        images[0].save(
            out_path,
            save_all=True,
            append_images=images[1:],
            duration=duration,
            loop=0,
            quality=quality if quality is not None else 80,
        )
    else:
        for i, frame in enumerate(frames, start=1):
            save_image(frame, out_path.with_name(f"{out_path.stem}_{i:04d}{out_path.suffix}"), quality=quality)
        return out_path.with_name(f"{out_path.stem}_0001{out_path.suffix}")
    return out_path
