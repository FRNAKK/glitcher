"""D2: clipboard (Paste / Paste as New Document / Copy / Copy Merged) and the Ctrl+K command palette."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from ui.command_palette import CommandPalette


def _image(w, h, color):
    image = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor(*color))
    return image


def run(h):
    w, check, key = h.w, h.check, h.key
    clip = QGuiApplication.clipboard()
    h.load("people.png")
    h.pump(1)
    doc_w, doc_h = w._document.width, w._document.height
    layers = len(w._document.layers)

    # Paste: +1 layer with the clipboard's size, pixels intact
    clip.setImage(_image(120, 80, (255, 0, 0)))
    h.pump(0.3)
    w._preview.setFocus()
    key(w._preview, Qt.Key_V, Qt.ControlModifier, settle=1)
    check("Ctrl+V adds a layer", len(w._document.layers) == layers + 1)
    top = w._document.layers[-1]
    check("pasted layer has the clipboard size", top.source.shape[:2] == (80, 120))
    check("pasted pixels are red RGBA", tuple(top.source[0, 0]) == (255, 0, 0, 255))
    check("pasted layer is selected", w._selected_layer_id == top.id)
    h.shot("pasted")

    # Copy layer round-trips
    key(w._preview, Qt.Key_C, Qt.ControlModifier, settle=0.4)
    back = clip.image()
    check("Ctrl+C puts the layer on the clipboard", (back.width(), back.height()) == (120, 80))

    # Copy Merged: document-size image, rendered through ToolOpWorker
    from ui import workers
    started = []
    real = workers.ToolOpWorker.start
    workers.ToolOpWorker.start = lambda self: (started.append(self), real(self))[1]
    try:
        key(w._preview, Qt.Key_C, Qt.ControlModifier | Qt.ShiftModifier, settle=2)
    finally:
        workers.ToolOpWorker.start = real
    merged = clip.image()
    check("Copy Merged: document-size image", (merged.width(), merged.height()) == (doc_w, doc_h))
    check("Copy Merged went through ToolOpWorker", len(started) == 1)
    check("not busy afterwards", w._busy == 0)

    # Untrusted input: no image, null image, too large
    from ui.window import clipboard as cb
    clip.setText("hello")
    h.pump(0.3)
    check("Paste disabled without an image", w._clipboard_blocker("paste") is not None)
    n = len(w._document.layers)
    w._on_paste()
    h.pump(0.5)
    check("Paste with no image adds nothing", len(w._document.layers) == n)
    try:
        cb.qimage_to_array(QImage())
        check("null image rejected", False)
    except cb.ClipboardImageError:
        check("null image rejected", True)
    old = cb.MAX_PIXELS
    cb.MAX_PIXELS = 100
    try:
        cb.qimage_to_array(_image(20, 20, (0, 0, 0)))
        check("oversized image rejected", False)
    except cb.ClipboardImageError as exc:
        check("oversized image rejected, clear message", "too large" in str(exc))
    finally:
        cb.MAX_PIXELS = old
    # padded rows (odd width, RGB32) convert to the right shape
    odd = QImage(7, 5, QImage.Format_RGB888)
    odd.fill(QColor(10, 20, 30))
    arr = cb.qimage_to_array(odd)
    check("odd-width RGB888 converts", arr.shape == (5, 7, 4) and tuple(arr[4, 6]) == (10, 20, 30, 255))

    # Paste as New Document replaces everything, including a selected step (was an IndexError)
    h.add_steps(("rgb_shift", "scanlines"))
    w._step_list.setCurrentRow(1)
    h.pump(0.3)
    clip.setImage(_image(64, 48, (0, 0, 255)))
    h.pump(0.3)
    w._on_paste_new_document()
    h.pump(1)
    check("new document from clipboard", len(w._document.layers) == 1 and (w._document.width, w._document.height) == (64, 48))
    check("old steps and selection are gone", len(w._pipeline.steps) == 0 and w._selected_index is None
          and w._step_list.count() == 0)
    check("pasted document counts as unsaved", w._has_unsaved_document_changes())
    check("history restarted", w._history.labels()[-1] == "Paste as New Document" and len(w._history.labels()) == 1)
    clip.setImage(_image(10, 10, (9, 9, 9)))
    h.pump(0.3)

    # Paste with no document at all creates one
    first = w
    w2 = h.new_window()
    clip.setImage(_image(30, 20, (0, 255, 0)))
    h.pump(0.3)
    w2._on_paste()
    h.pump(1.2)
    check("paste into empty window creates a document", w2._document is not None and len(w2._document.layers) == 1)
    h.close_window()
    first.close()  # a stray window would steal focus from the next scenarios
    first.deleteLater()
    h.pump(0.2)
    w = h.new_window()

    # Enabled state follows document/busy changes with no menu opened
    clip.setImage(_image(20, 20, (1, 2, 3)))
    h.pump(0.3)
    h.load("people.png")
    check("after a load: Paste enabled", w.paste_action.isEnabled() and w.paste_new_document_action.isEnabled())
    check("after a load: Copy enabled", w.copy_action.isEnabled() and w.copy_merged_action.isEnabled())
    w._set_busy(True)
    check("busy: copy/paste disabled", not any(a.isEnabled() for a in (w.copy_action, w.paste_action)))
    w._set_busy(False)
    check("not busy: enabled again", w.copy_action.isEnabled() and w.paste_action.isEnabled())
    w._show_explorer()
    h.pump(0.6)
    check("explorer: disabled without opening Edit", not w.paste_action.isEnabled() and not w.copy_action.isEnabled())
    w._close_explorer()
    h.pump(0.6)
    check("explorer closed: enabled again", w.paste_action.isEnabled() and w.copy_action.isEnabled())

    # Command palette
    h.load("people.png")
    w._import_layer(h.image("luna.png"))
    h.pump(1.5)
    layers = len(w._document.layers)
    palette = CommandPalette([], w)
    palette._search.setText("merge")
    names = [palette._list.itemWidget(palette._list.item(i)).layout().itemAt(0).widget().text()
             for i in range(palette._list.count())]
    check("'merge' finds Merge Down and Copy Merged", "Merge Down" in names and "Copy Merged" in names)
    check("Merge Down is first", names and names[0] == "Merge Down")
    palette._search.setText("mrg dwn")
    check("fuzzy subsequence still finds it", palette._list.count() >= 1)
    palette.close()

    w.toggle_panels_action.trigger()  # Tab mode: toolbars hidden, shortcuts still work
    h.pump(0.3)
    palette = CommandPalette([], w)
    palette._search.setText("brush")
    brush = [palette._list.item(i) for i in range(palette._list.count())]
    check("tool actions stay enabled in Tab mode",
          brush and bool(brush[0].flags() & Qt.ItemIsEnabled))
    palette.close()
    w.toggle_panels_action.trigger()
    h.pump(0.3)
    palette = CommandPalette([], w)
    palette._search.setText("open recent")
    check("palette lists the Panels menu entries", any(
        c.path.endswith("Panels") for c in __import__("ui.command_palette", fromlist=["x"]).collect_commands(w)))
    palette.close()

    def drive():
        pal = QApplication.activeModalWidget()
        pal._search.setText("merge")
        pal._search.returnPressed.emit()

    QTimer.singleShot(300, drive)
    w._open_command_palette()
    h.pump(2)
    check("Ctrl+K 'merge' Enter runs Merge Down", len(w._document.layers) == layers - 1)

    # Disabled coherence: one layer left -> Merge Down/Flatten disabled in the palette
    pal = CommandPalette([], w)
    pal._search.setText("merge down")
    item = pal._list.item(0)
    check("Merge Down disabled with one layer", not item.flags() & Qt.ItemIsEnabled)
    pal._accept_current()
    check("disabled command cannot be chosen", pal.chosen_action is None)
    pal.show()
    h.pump(0.3)
    h.shot("palette_disabled", pal)
    pal._search.setText("")
    h.shot("palette_all", pal)
    pal.close()
    h.pump(0.2)

    # Under the explorer the document menus are off, so their commands are disabled
    w._show_explorer()
    h.pump(0.8)
    pal = CommandPalette([], w)
    pal._search.setText("flip layer")
    check("document commands disabled under the explorer",
          pal._list.count() > 0 and all(not pal._list.item(i).flags() & Qt.ItemIsEnabled for i in range(pal._list.count())))
    check("paste disabled under the explorer", w._clipboard_blocker("paste") is not None)
    pal.close()
    w._close_explorer()
    h.pump(0.5)
    check("explorer closed, shortcut guard removed", not w._explorer_active() and w._shortcut_guard is None)
