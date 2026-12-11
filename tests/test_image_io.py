"""Image load/save: EXIF orientation is applied on load."""

from __future__ import annotations

from PIL import Image

from ui.image_io import load_image


def test_load_applies_exif_orientation(tmp_path):
    # Wide red image; orientation 6 means "rotate 90 CW" → tall after load.
    src = Image.new("RGB", (20, 10), (255, 0, 0))
    src.putpixel((0, 0), (0, 255, 0))
    exif = src.getexif()
    exif[0x0112] = 6
    path = tmp_path / "rotated.jpg"
    src.save(path, format="JPEG", quality=95, exif=exif)

    arr = load_image(path)
    # Stored 20×10; orientation 6 is 90° CW → numpy (H, W) = (20, 10).
    assert arr.shape[:2] == (20, 10)


def test_save_image_jpeg_quality_is_forwarded(tmp_path):
    import numpy as np
    from ui.image_io import save_image

    arr = np.zeros((8, 8, 4), dtype=np.uint8)
    arr[..., 3] = 255
    low = tmp_path / "low.jpg"
    high = tmp_path / "high.jpg"
    save_image(arr, low, quality=1)
    save_image(arr, high, quality=100)
    assert low.stat().st_size < high.stat().st_size


def test_save_image_quality_ignored_for_png(tmp_path):
    import numpy as np
    from ui.image_io import save_image

    arr = np.zeros((8, 8, 4), dtype=np.uint8)
    arr[..., 3] = 255
    path = tmp_path / "out.png"
    save_image(arr, path, quality=1)  # must not raise — PNG has no "quality"
    assert path.exists()


# ---- C2: sRGB at open, ICC on save, EXIF opt-in ------------------------------------------

import io  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PIL import ImageCms  # noqa: E402

from ui.image_io import MAX_EXIF_BYTES, read_exif, save_image  # noqa: E402

_PROFILES = Path("/System/Library/ColorSync/Profiles")
_WIDE = [p for p in ("Display P3.icc", "AdobeRGB1998.icc") if (_PROFILES / p).exists()]


def _tagged_png(tmp_path, profile_name, color=(200, 60, 40)):
    icc = (_PROFILES / profile_name).read_bytes()
    path = tmp_path / "wide.png"
    Image.new("RGB", (8, 8), color).save(path, icc_profile=icc)
    return path, icc


@pytest.mark.skipif(not _WIDE, reason="no wide-gamut ICC profile on this system")
@pytest.mark.parametrize("name", _WIDE)
def test_wide_gamut_pixels_match_littlecms_srgb(tmp_path, name):
    path, icc = _tagged_png(tmp_path, name)
    raw = np.asarray(Image.open(path).convert("RGBA"))
    got = load_image(path)
    assert np.abs(got.astype(int) - raw.astype(int)).max() > 0  # actually converted
    ref = ImageCms.profileToProfile(
        Image.open(path).convert("RGB"), ImageCms.ImageCmsProfile(io.BytesIO(icc)),
        ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")), outputMode="RGB")
    assert np.abs(got[..., :3].astype(int) - np.asarray(ref).astype(int)).max() <= 1
    assert (got[..., 3] == 255).all()


def test_no_profile_or_srgb_is_byte_identical(tmp_path):
    arr = np.random.default_rng(0).integers(0, 256, (6, 6, 3), dtype=np.uint8)
    plain = tmp_path / "plain.png"
    Image.fromarray(arr).save(plain)
    assert (load_image(plain)[..., :3] == arr).all()
    tagged = tmp_path / "srgb.png"
    Image.fromarray(arr).save(tagged, icc_profile=ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    assert (load_image(tagged)[..., :3] == arr).all()


def test_malformed_icc_falls_back_to_raw_pixels(tmp_path):
    arr = np.full((4, 4, 3), 90, dtype=np.uint8)
    path = tmp_path / "bad.png"
    Image.fromarray(arr).save(path, icc_profile=b"not an icc profile" * 10)
    assert (load_image(path)[..., :3] == arr).all()


def test_save_tags_srgb_and_strips_exif_by_default(tmp_path):
    src = Image.new("RGB", (8, 8), (10, 20, 30))
    exif = src.getexif()
    exif[0x0112] = 6
    exif.get_ifd(0x8825)[1] = "N"  # GPS block
    exif[0x010F] = "Camera Co"
    jpg = tmp_path / "geo.jpg"
    src.save(jpg, exif=exif)
    assert read_exif(jpg) is not None
    arr = load_image(jpg)
    for ext in (".jpg", ".png", ".webp", ".tiff"):
        out = tmp_path / f"o{ext}"
        save_image(arr, out)
        with Image.open(out) as im:
            assert b"sRGB" in im.info["icc_profile"] or ImageCms.getProfileDescription(
                ImageCms.ImageCmsProfile(io.BytesIO(im.info["icc_profile"]))).lower().startswith("srgb")
            assert 0x010F not in im.getexif() and 0x8825 not in im.getexif()
    kept = tmp_path / "kept.jpg"
    save_image(arr, kept, exif=read_exif(jpg))
    with Image.open(kept) as im:
        e = im.getexif()
        assert e.get(0x010F) == "Camera Co" and 0x0112 not in e and 0x8825 in e


def test_read_exif_missing_or_garbage_is_none(tmp_path):
    assert read_exif(tmp_path / "nope.jpg") is None
    plain = tmp_path / "p.png"
    Image.new("RGB", (2, 2)).save(plain)
    assert read_exif(plain) is None
    assert MAX_EXIF_BYTES > 0


def test_exif_from_tiff_source_keeps_no_structural_tags(tmp_path):
    src = tmp_path / "src.tif"
    img = Image.new("RGB", (40, 20), (1, 2, 3))
    exif = img.getexif()
    exif[0x010F] = "Camera Co"
    img.save(src, exif=exif)
    data = read_exif(src)
    assert data is not None
    parsed = Image.Exif()
    parsed.load(data)
    assert parsed.get(0x010F) == "Camera Co"
    assert not {0x0100, 0x0101, 0x0111, 0x0115, 0x0116, 0x0117, 0x0102, 0x0103, 0x0106, 0x011C} & set(parsed)
    arr = np.zeros((30, 50, 4), np.uint8)
    arr[..., 3] = 255
    for ext in (".tif", ".jpg", ".png", ".webp"):
        out = tmp_path / f"o{ext}"
        save_image(arr, out, exif=data)
        with Image.open(out) as im:
            assert im.size == (50, 30)


def test_oversized_exif_is_dropped(tmp_path):
    src = tmp_path / "big.png"
    img = Image.new("RGB", (4, 4))
    exif = img.getexif()
    exif.get_ifd(0x8769)[0x9286] = b"x" * 100  # plus a legal-looking small value
    exif.get_ifd(0x8769)[0x927C] = b"y" * (MAX_EXIF_BYTES + 10)
    img.save(src, exif=exif)
    assert read_exif(src) is None


def test_linear_srgb_is_not_treated_as_srgb():
    from ui.image_io import _is_srgb
    assert _is_srgb(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    linear = _PROFILES / "ACESCG Linear.icc"
    if linear.exists():
        assert not _is_srgb(linear.read_bytes())


def test_cmyk_and_gray_with_profile_do_not_crash(tmp_path):
    cmyk = _PROFILES / "Generic CMYK Profile.icc"
    if not cmyk.exists():
        pytest.skip("no CMYK profile")
    path = tmp_path / "c.tif"
    Image.new("CMYK", (300, 300), (200, 10, 10, 0)).save(path, icc_profile=cmyk.read_bytes())
    got = load_image(path)
    assert got.shape == (300, 300, 4) and got[0, 0, 0] < 120  # cyan-ish: red low
    gray = _PROFILES / "Generic Gray Gamma 2.2 Profile.icc"
    if gray.exists():
        g = tmp_path / "g.png"
        Image.new("L", (10, 10), 128).save(g, icc_profile=gray.read_bytes())
        assert load_image(g).shape == (10, 10, 4)
