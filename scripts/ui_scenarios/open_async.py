"""D1 — opening is asynchronous: the GUI keeps answering while a file decodes,
two opens in a row keep only the last, drops queue in order, closing mid-load
leaves no thread or signal behind, and failures say what is wrong.

The "slow file" is the real loader behind a sleep (patched in the module that
starts the jobs), so the checks fail if the open ran on the GUI thread."""

import time

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QMessageBox
from PIL import Image

import ui.window.file_io as file_io
from ui.workers import running_open_workers, wait_open_workers

DELAY = 1.0


def _slow(real, delay=DELAY):
    def run(job):
        time.sleep(delay)
        return real(job)

    return run


def _pump_until(cond, timeout=20.0):
    """Pump events; returns the longest gap (s) between two processEvents calls."""
    worst, last, end = 0.0, time.perf_counter(), time.time() + timeout
    while not cond() and time.time() < end:
        QCoreApplication.processEvents()
        now = time.perf_counter()
        worst, last = max(worst, now - last), now
        time.sleep(0.005)
    return worst


def run(h):
    w = h.w
    real = file_io.run_open_job
    names = lambda: [layer.name for layer in w._document.layers]  # noqa: E731
    done = lambda: w._open_worker is None and not w._open_queue  # noqa: E731

    # --- 1. a real big photo: the GUI never stalls
    panorama = h.image("panorama.png")
    t0 = time.perf_counter()
    w._load_path(panorama)
    call_gap = time.perf_counter() - t0
    gap = max(call_gap, _pump_until(done))
    gap = max(gap, _pump_until(lambda: False, 0.0))
    h.check(f"panorama adopted ({names()})", names() == ["panorama"])
    h.check(f"open: longest GUI gap {gap * 1000:.0f} ms < 50", gap < 0.05)
    h.shot("panorama")

    # --- 2. a slow file: busy, responsive, document untouched until it lands
    file_io.run_open_job = _slow(real)
    try:
        before = w._document
        w._load_path(h.image("luna.png"))
        h.check("call returns at once and the old document stays", w._document is before)
        h.check("busy while loading (save disabled)", w._busy == 1 and not w.save_action.isEnabled())
        h.check("status says it is opening", "Opening luna.png" in w.statusBar().currentMessage())
        h.shot("loading")
        ticks = []
        from PySide6.QtCore import QTimer

        timer = QTimer(w)
        timer.timeout.connect(lambda: ticks.append(time.perf_counter()))
        timer.start(20)
        gap = _pump_until(done)
        timer.stop()
        h.check(f"timer kept firing during a {DELAY:.0f} s load ({len(ticks)} ticks)", len(ticks) > 20)
        h.check(f"slow load: longest GUI gap {gap * 1000:.0f} ms < 100", gap < 0.1)
        h.check("adopted, busy released", names() == ["luna"] and w._busy == 0 and w.save_action.isEnabled())

        # --- 3. two opens in a row: only the last one lands, one History entry
        w._load_path(h.image("people.png"))
        w._load_path(h.image("sample.png"))
        h.check("the abandoned decode stays referenced; the new one waits for it",
                len(running_open_workers()) == 1 and w._open_worker is None and len(w._open_queue) == 1)
        h.check("busy count stays 1 (not 2)", w._busy == 1)
        peak = [0]

        def settled():
            peak[0] = max(peak[0], len(running_open_workers()))
            return done()

        _pump_until(settled)
        h.check(f"never two decodes at once (peak {peak[0]})", peak[0] <= 1)
        h.pump(0.3)
        h.check("only the last file is open", names() == ["sample"])
        h.check("one History entry for it", w._history.labels() == ["Open sample.png"])
        h.check("busy 0, no decode left", w._busy == 0 and not running_open_workers())

        # --- 4. several drops queue in order
        w._import_layer(h.image("luna.png"))
        w._import_layer(h.image("people.png"))
        w._import_layer(h.image("xbox-logo-dark.png"))
        h.check("three queued imports: one running, two waiting", w._open_worker is not None and len(w._open_queue) == 2)
        _pump_until(done)
        h.pump(0.5)
        h.check(f"layers land in drop order ({names()})", names() == ["sample", "luna", "people", "xbox-logo-dark"])
        h.check("busy back to 0", w._busy == 0)

        # --- 5. a new document replaces the queue: queued imports are dropped
        w._import_layer(h.image("luna.png"))
        w._import_layer(h.image("luna.png"))
        w._load_path(h.image("people.png"))
        h.check("open-new drops the queued imports and takes over",
            w._open_job is None or w._open_job.kind == "new")
        h.check("only the new job is pending", len(w._open_queue) + (w._open_job is not None) == 1)
        _pump_until(done)
        h.pump(1.3)
        h.check(f"just the new document ({names()})", names() == ["people"] and w._busy == 0)

        # --- 6. unsaved edits made while it loads: asked again, refusal keeps them
        asked = []
        saved_confirm = w._confirm_discard_document
        w._confirm_discard_document = lambda verb: asked.append(verb) or False
        w._load_path(h.image("luna.png"))
        w._on_flip_layer(True)  # an edit during the load: the document object changes
        edited = w._document
        _pump_until(done)
        h.check("changed during load -> confirmation asked", len(asked) == 1)
        h.check("refusal keeps the edited document", w._document is edited and w._busy == 0)
        w._confirm_discard_document = saved_confirm
    finally:
        file_io.run_open_job = real

    # --- 7. failures: friendly message, nothing replaced, busy released
    shown = []
    real_critical = QMessageBox.critical
    QMessageBox.critical = staticmethod(lambda parent, title, text, *a, **k: shown.append((title, text)))
    try:
        keep = w._document
        bad = h.tmp / "broken.png"
        bad.write_bytes(b"\x89PNG\r\n\x1a\nnot really a png")
        w._load_path(str(bad))
        _pump_until(done)
        h.check(f"malformed file: clear message ({shown[-1:]})",
                shown and shown[-1][0] == "Open failed" and "broken.png" in shown[-1][1])
        h.check("document kept, busy 0", w._document is keep and w._busy == 0)

        w._load_path(str(h.tmp / "missing.png"))
        _pump_until(done)
        h.check("missing file: says moved or deleted", "moved or deleted" in shown[-1][1])

        limit = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = 100  # the synthetic 1200x800 is now > 2x the limit: a decompression bomb
        try:
            w._load_path(h.image("sample.png"))
            _pump_until(done)
        finally:
            Image.MAX_IMAGE_PIXELS = limit
        h.check("decompression bomb: friendly, not a traceback", "too large" in shown[-1][1])

        notproject = h.tmp / "x.glitchproj"
        notproject.write_text("{ not json")
        w._open_project_path(str(notproject))
        _pump_until(done)
        h.check("bad project: its own title", shown[-1][0] == "Open project failed" and w._document is keep)
    finally:
        QMessageBox.critical = real_critical

    # --- 8. a project opens through the same path
    project = h.tmp / "async.glitchproj"
    from ui.project_io import save_project

    save_project(w._document, dict(w._layer_paths), project)
    w._open_project_path(str(project))
    h.check("project: busy while loading", w._busy == 1)
    _pump_until(done)
    h.check("project adopted", w._project_path == project and w._busy == 0 and w._history.labels() == ["Open async.glitchproj"])

    # --- 9. closing during a load never blocks, never aborts, never adopts
    file_io.run_open_job = _slow(real, 2.0)  # longer than the quit wait below
    try:
        w2 = h.new_window()
        w2._load_path(h.image("people.png"))
        w2._import_layer(h.image("luna.png"))
        worker = w2._open_worker
        h.check("loading when the window closes", worker is not None and worker.isRunning())
        started = time.perf_counter()
        w2.close()
        took = time.perf_counter() - started
        h.check(f"close returns at once ({took * 1000:.0f} ms), thread left to finish",
                took < 0.5 and worker.isRunning() and not w2._open_queue and w2._busy == 0)
        wait_open_workers(100)  # the app-quit hook with a cap shorter than the decode
        h.check("a quit wait that expires keeps the QThread referenced", worker in running_open_workers())
        h.pump(3.0)  # an unreferenced running QThread would abort the process here
        h.check("thread ended and was released", not running_open_workers())
        h.check("closed window never adopted the file", w2._document is None or not w2._document.layers)
    finally:
        file_io.run_open_job = real
        h.w = w  # the harness closes the window it holds: not the one this step already closed

    # --- 10. a chosen autosave recovery is not replaced by a later open
    from PySide6.QtCore import QTimer  # noqa: F401
    from ui.project_io import save_project

    auto = h.tmp / "auto.glitchproj"
    save_project(w._document, dict(w._layer_paths), auto)
    file_io.run_open_job = _slow(real, 0.5)
    try:
        w._queue_open("autosave", str(auto))
        w._load_path(h.image("luna.png"))
        h.check("open during recovery is refused with a message",
                "Recovering" in w.statusBar().currentMessage() and w._open_job.kind == "autosave")
        w._import_layer(h.image("luna.png"))  # a layer import just queues behind
        h.check("a layer import queues behind it", len(w._open_queue) == 1)
        _pump_until(done)
        h.pump(0.3)
        h.check("recovered document adopted, then the layer", w._history.labels()[0] == "Recover Autosave"
                and names()[-1] == "luna")
    finally:
        file_io.run_open_job = real

    # --- 11. masks reach the registry only when the project is adopted
    import numpy as np
    from glitcher import PipelineStep, get_effect
    from glitcher.canvas import Document, Layer
    from glitcher.mask import forget_painted_mask, get_painted_mask, register_painted_mask
    from glitcher import Pipeline

    effect = get_effect("solarize")()
    mask = {"amount": 1.0, "shape": "painted", "mask_id": "d1-scn-mask", "rev": 1, "invert": False}
    step = PipelineStep(effect=effect, values=effect.default_values(), mask=mask)
    layer = Layer(source=np.zeros((8, 8, 4), np.uint8), pipeline=Pipeline(steps=[step]))
    register_painted_mask("d1-scn-mask", np.full((8, 8), 255, np.uint8))
    png = h.tmp / "m.png"
    Image.new("RGBA", (8, 8), "red").save(png)
    mproj = h.tmp / "mask.glitchproj"
    save_project(Document.from_layer(layer), {layer.id: png}, mproj)
    forget_painted_mask("d1-scn-mask")
    file_io.run_open_job = _slow(real, 0.5)
    try:
        w._open_project_path(str(mproj))
        w._open_project_path(str(h.tmp / "async.glitchproj"))  # supersedes it before it lands
        _pump_until(done)
        h.pump(0.8)
        h.check("a discarded project registered no mask", get_painted_mask("d1-scn-mask") is None)
        w._open_project_path(str(mproj))
        _pump_until(done)
        h.pump(0.3)
        h.check("an adopted project registers its mask", get_painted_mask("d1-scn-mask") is not None)
        forget_painted_mask("d1-scn-mask")
    finally:
        file_io.run_open_job = real
