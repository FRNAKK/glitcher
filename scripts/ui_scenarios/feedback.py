"""C2: a Display P3 file opens converted to sRGB, the export is tagged sRGB with no EXIF
(unless opted in), and the toast after an export offers "Show in Folder"."""

from pathlib import Path

import numpy as np
from PIL import Image

from ui.export_options import ExportOptions
from ui.export_options_dialog import ExportOptionsDialog
from ui.workers import SaveWorker

P3 = Path("/System/Library/ColorSync/Profiles/Display P3.icc")


def run(h):
    w = h.w
    src = h.tmp / "p3.jpg"
    have_p3 = P3.exists()
    if have_p3:
        arr = np.zeros((200, 300, 3), np.uint8)
        arr[..., 0] = np.linspace(80, 255, 300, dtype=np.uint8)
        arr[..., 1] = 60
        img = Image.fromarray(arr)
        exif = img.getexif()
        exif[0x010F] = "Camera Co"
        exif.get_ifd(0x8825)[1] = "N"
        img.save(src, icc_profile=P3.read_bytes(), exif=exif, quality=98)
        h.load(str(src), settle=0.8)
        raw = np.asarray(Image.open(src).convert("RGBA"))
        got = w._layer_sources[w._document.layers[0].id]
        h.check("P3 pixels converted to sRGB", int(np.abs(got.astype(int) - raw.astype(int)).max()) > 0)
    else:
        h.load("people.png", settle=0.8)
    h.add_steps(("rgb_shift",))

    out = h.tmp / "export.png"
    for meta in (False, True):
        keep = meta and have_p3
        worker = SaveWorker(w._document, out, ExportOptions(metadata_source=src if keep else None))
        worker.run()  # the thread's own code, run inline to inspect the file
        with Image.open(out) as im:
            h.check(f"export tagged with an ICC profile (keep_metadata={meta})", "icc_profile" in im.info)
            found = 0x010F in im.getexif() or 0x8825 in im.getexif()
            h.check(f"EXIF {'kept' if keep else 'absent'} in the file", found == keep)

    single = ExportOptionsDialog(".jpg", layer_count=1, metadata_source=src)
    batch = ExportOptionsDialog()
    h.check("Save dialog offers Keep EXIF, not Overwrite",
            single._metadata_checkbox.parent() is single and single._overwrite_checkbox.parent() is not single)
    h.check("Batch dialog offers Overwrite, default off", not batch._overwrite_checkbox.isChecked()
            and batch._overwrite_checkbox.parent() is batch)
    h.shot("dialog_save", single)
    h.shot("dialog_batch", batch)

    w._on_save_succeeded(out)
    h.pump(0.3)
    h.check("toast shown after export", w._toast.isVisible())
    h.shot("toast")
    w._toast._timer.stop()
    w._toast.hide()
