"""Real-network demo of ``ExplorerService`` (not part of the tests).

Downloads one full-resolution image from each keyless source into a temp folder and prints the
credit and timings:

    PYTHONPATH=. .venv/bin/python scripts/explorer_demo.py [OUTDIR] [source ...]

Uses an isolated cache and in-memory settings, so it never touches the user's QSettings.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import settings  # noqa: E402
from ui.explorer.cache import ExplorerCache  # noqa: E402
from ui.explorer.service import ExplorerService  # noqa: E402

SOURCES = ("aic", "nasa", "wikimedia", "picsum")
TIMEOUT_S = 120.0


def run_source(app: QApplication, service: ExplorerService, source: str) -> bool:
    state: dict = {"items": None, "path": None, "errors": []}
    service.itemsReady.connect(lambda s, k, items: state.update(items=items) if s == source else None)
    service.downloadFinished.connect(lambda key, path: state.update(path=path))
    service.failed.connect(lambda s, message: state["errors"].append(message))
    service.downloadFailed.connect(lambda key, message: state["errors"].append(message))

    def wait(done) -> bool:
        end = time.time() + TIMEOUT_S
        while not done() and not state["errors"] and time.time() < end:
            app.processEvents()
            time.sleep(0.01)
        return done()

    t0 = time.time()
    service.search(source)
    if not wait(lambda: state["items"] is not None) or not state["items"]:
        print(f"{source:10s} FAILED search: {state['errors'] or 'no items'}")
        return False
    t_search = time.time() - t0
    items = state["items"]
    item = next((i for i in items if i.width >= 2000), items[0])
    t1 = time.time()
    service.download(item)
    if not wait(lambda: state["path"] is not None):
        print(f"{source:10s} FAILED download of {item.key}: {state['errors']}")
        return False
    t_download = time.time() - t1
    path = Path(state["path"])
    with Image.open(path) as image:
        size = image.size
    print(f"{source:10s} OK search {t_search:5.2f}s ({len(items)} items)  download {t_download:5.2f}s"
          f"  {size[0]}x{size[1]}  {path.stat().st_size / 1e6:.2f} MB")
    print(f"           {path}")
    print(f"           credit: {item.credit_text}  [{item.license_name}]")
    return True


def main() -> int:
    args = sys.argv[1:]
    out = Path(args.pop(0)) if args and ("/" in args[0] or args[0].startswith(".")) else Path(tempfile.mkdtemp(prefix="explorer_demo_"))
    sources = tuple(args) or SOURCES
    values = {s.key: s.default for s in settings.SETTINGS if s.kind != "action"}
    values["explorer/min_width"] = 0
    app = QApplication([])
    service = ExplorerService(get_setting=values.__getitem__, cache=ExplorerCache(out))
    print(f"output folder: {out}")
    results = [run_source(app, service, s) for s in sources]
    credits = service.cache.credits()
    print(f"credits.json entries: {len(credits)}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
