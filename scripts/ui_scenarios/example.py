"""E3: "Try an Example" — a generated image opens as a path-less document through the
normal open path (worker, adoption, History), from the welcome and from the File menu."""

import time

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QFileDialog, QMenu, QPushButton

import ui.window.file_io as file_io
from ui.recent_files import get_recent_files


def _button(widget, text):
    return next((b for b in widget.findChildren(QPushButton) if b.text() == text), None)


def run(h):
    w = h.w
    h.pump(0.3)
    button = _button(w._welcome, "Try an Example")
    h.check("welcome has a visible 'Try an Example' button", button is not None and button.isVisible())
    file_menu = next(m for m in w.menuBar().findChildren(QMenu) if m.title() == "&File")
    h.check("File menu has the entry", w.sample_action in file_menu.actions())
    h.shot("welcome")

    recent_before = get_recent_files()
    started = []
    real_start = file_io.OpenImageWorker.start
    file_io.OpenImageWorker.start = lambda self, *a: (started.append(self), real_start(self, *a))[1]
    try:
        t0 = time.perf_counter()
        button.click()
        call = time.perf_counter() - t0
        h.check(f"click returns at once ({call * 1000:.0f} ms): generation is on a worker",
                call < 0.05 and w._busy == 1 and len(started) == 1)
        deadline = time.time() + 20
        while (w._open_worker is not None or w._open_queue) and time.time() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.005)
    finally:
        file_io.OpenImageWorker.start = real_start
    h.pump(0.8)
    layers = w._document.layers
    h.check("one layer named Example, 1600x1000",
            [l.name for l in layers] == ["Example"] and layers[0].source.shape == (1000, 1600, 4))
    h.check("welcome gone, canvas shown", w._central_stack.currentWidget() is w._preview)
    h.check("no path on disk, nothing added to Recent",
            layers[0].id not in w._layer_paths and get_recent_files() == recent_before)
    h.check("same History entry as a file open (D1), busy released",
            w._history.labels() == ["Open Example"] and w._busy == 0)
    h.shot("opened")

    # Save Project on a path-less document writes a sidecar copy; the project reopens identical
    import numpy as np

    source = layers[0].source
    dest = h.tmp / "example.glitchproj"
    real = QFileDialog.getSaveFileName
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(dest), ""))
    try:
        w._on_save_project()
    finally:
        QFileDialog.getSaveFileName = real
    h.check("Save Project wrote the file", dest.exists() and w._project_path == dest)
    h.check("only the project is in Recent, not the example itself",
            [p.name for p in get_recent_files() if p.name == "Example"] == [])
    w._open_project_path(str(dest))
    h.wait_open()
    h.pump(0.5)
    reopened = w._document.layers
    h.check("saved project reopens: same layer count and identical pixels",
            len(reopened) == 1 and np.array_equal(reopened[0].source, source))

    # again from the menu action, with an effect applied: replaces the document, History restarts
    h.add_steps(("rgb_shift",))
    h.check("an edit made the document dirty", w._has_unsaved_document_changes())
    prompts = []
    w._confirm_discard_document = lambda verb: prompts.append(verb) or True
    w.sample_action.trigger()
    h.wait_open()
    h.pump(0.5)
    h.check("menu action asks first, then reopens it as a fresh document",
            len(prompts) == 1 and w._history.labels() == ["Open Example"] and w._busy == 0)
    h.shot("reopened")
