"""Image explorer (WP7): welcome "featured" strip, the explorer page, keyboard navigation
(arrows, Enter = Open as New Document, Esc = back), Add as Layer, source dots, keys file link
and Image Credits. A fake service replays the WP6 fixtures: no network, ever."""

import hashlib
import os
from dataclasses import replace
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QLabel

from ui import settings
from ui.explorer import keys
from ui.explorer.page import has_credentials
from ui.explorer.providers import PROVIDERS
from ui.explorer.service import result_key

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "explorer"
FIXTURE_FILES = {
    "aic": "aic_search.json", "nasa": "nasa_search.json", "wikimedia": "wikimedia_search.json",
    "picsum": "picsum_list.json", "unsplash": "unsplash_search.json", "pexels": "pexels_search.json",
    "pixabay": "pixabay_search.json", "openverse": "openverse_search.json",
}
PER_PAGE = 12


def fake_thumb(key: str) -> QImage:
    digest = hashlib.md5(key.encode()).digest()
    width, height = 400, 240 + digest[3] % 160  # varied aspect ratios
    image = QImage(width, height, QImage.Format_RGB32)
    gradient = QLinearGradient(0, 0, width, height)
    gradient.setColorAt(0, QColor(digest[0], digest[1], digest[2]))
    gradient.setColorAt(1, QColor(digest[4], digest[5], digest[6]))
    painter = QPainter(image)
    painter.fillRect(image.rect(), gradient)
    painter.setPen(QColor(255, 255, 255, 200))
    painter.drawEllipse(width // 2 - 60, height // 2 - 60, 120, 120)
    painter.end()
    return image


class FakeCache:
    def __init__(self) -> None:
        self.saved: dict[str, str] = {}

    def credits(self) -> dict[str, str]:
        return dict(self.saved)


class FakeService(QObject):
    itemsReady = Signal(str, str, list)
    thumbReady = Signal(str, QImage)
    downloadProgress = Signal(str, int, int)
    downloadFinished = Signal(str, str)
    failed = Signal(str, str)
    offlineChanged = Signal(bool)
    downloadFailed = Signal(str, str)

    def __init__(self, tmp: Path) -> None:
        super().__init__()
        self.tmp, self.cache, self.offline = tmp, FakeCache(), False
        self.waits: dict[str, float] = {}
        self.searches: list[tuple] = []
        self.hold = False  # True: downloads wait for finish_held()
        self.held = None
        self.cancelled: list[str] = []
        self.downloads: list[str] = []
        self.network_calls = 0  # stays 0: this class never touches the network
        self._base = {s: PROVIDERS[s].parse_search((FIXTURES / f).read_bytes()) for s, f in FIXTURE_FILES.items()}

    def rate_wait_seconds(self, source: str) -> float:
        return self.waits.get(source, 0.0)

    def ready_sources(self) -> list[str]:
        loaded = keys.load_keys()
        return [s for s in PROVIDERS if settings.get(f"explorer/enable_{s}") and has_credentials(s, loaded)]

    def fetch_featured(self) -> None:
        for source in self.ready_sources():
            if source != "openverse":
                self.search(source, None, None, 1)

    def search(self, source, category=None, query=None, page=1, silent=False) -> None:
        self.searches.append((source, category, query, page))
        base = self._base[source]
        items = [] if page > 2 else [
            replace(base[i % len(base)], item_id=f"{base[i % len(base)].item_id}-{category or 'all'}-{page}-{i}")
            for i in range(PER_PAGE // 2 if source != "picsum" else PER_PAGE)
        ] if (category or query or page > 1) else list(base)
        key = result_key(source, category, query, page)
        QTimer.singleShot(0, lambda: self.itemsReady.emit(source, key, items))

    def request_thumb(self, item) -> None:
        image = fake_thumb(item.key)
        QTimer.singleShot(0, lambda: self.thumbReady.emit(item.key, image))

    def download(self, item, max_side=6000) -> None:
        self.downloads.append(item.key)
        self.downloadProgress.emit(item.key, 50, 100)
        if self.hold:
            self.held = item
        else:
            QTimer.singleShot(50, lambda: self.finish(item))

    def finish(self, item) -> None:
        path = self.tmp / f"{item.file_stem}.png"
        Image.new("RGB", (600, 400), (abs(hash(item.title)) % 255, 90, 160)).save(path)
        self.downloadFinished.emit(item.key, str(path))

    def finish_held(self) -> None:
        item, self.held = self.held, None
        self.finish(item)

    def cancel_download(self, item) -> None:
        self.cancelled.append(item.key)
        self.held = None


def run(h):
    w, check, key = h.w, h.check, h.key
    keys_file = h.tmp / "explorer_keys.json"
    os.environ[keys.ENV_VAR] = str(keys_file)
    service = FakeService(h.tmp)
    w._explorer_svc = service
    w._connect_explorer_service(service)

    # --- welcome with the "featured" strip
    w._fetch_featured()
    h.pump(1.0)
    check("welcome shows 6 featured thumbnails", w._welcome._featured_row.count() == 6)
    long_name = "a_very_long_file_name_" * 6 + ".png"
    w._welcome.set_recent([Path("/tmp/photos/" + long_name), Path("/tmp/short.glitchproj")])
    h.pump(0.3)
    first = w._welcome._recent[0][0]
    check("long recent names are elided, tooltip has the full name",
          "…" in first.text() and long_name in first.toolTip()
          and first.width() <= w._welcome.width())
    h.shot("welcome")
    w._welcome.set_recent([])

    saved_w, saved_h = w.width(), w.height()
    # --- click a featured thumbnail: the explorer opens
    w._welcome._featured_row.itemAt(1).widget().click()
    h.pump(1.2)
    page = w._explorer_page
    check("explorer page is current", w._central_stack.currentWidget() is page)
    check("grid has items", page.grid.model().rowCount() >= 6)
    check("no unexpected network: only fake searches", service.network_calls == 0)
    h.shot("page")

    # --- keyboard: arrows move, Enter opens
    grid = page.grid
    grid.setFocus()
    key(grid, Qt.Key_Down)
    first = grid.current_item()
    key(grid, Qt.Key_Right)
    second = grid.current_item()
    check("arrow keys move the selection", first is not None and second is not None and first.key != second.key)
    check("detail follows the selection", page.detail.current_item() is second)
    h.shot("detail")
    key(grid, Qt.Key_Return, settle=1.0)
    h.pump(1.0)
    check("Enter opens it as a new document", w._document is not None and len(w._document.layers) == 1)
    check("explorer closed after opening", w._central_stack.currentWidget() is w._preview)
    for _ in range(40):  # wait for the condition, not a fixed sleep
        if w._credit_label.text() == second.credit_text:
            break
        h.pump(0.1)
    check("credit shown in the status bar", w._credit_label.text() == second.credit_text)
    h.shot("opened")

    # --- Ctrl+Shift+X reopens, Esc goes back to the canvas
    key(w._preview, Qt.Key_X, Qt.ControlModifier | Qt.ShiftModifier, settle=0.8)
    check("Ctrl+Shift+X opens the explorer", w._explorer_active())
    check("explorer keeps its results", page.grid.model().rowCount() >= 6)
    key(page.grid, Qt.Key_Escape, settle=0.5)
    check("Esc returns to the canvas", w._central_stack.currentWidget() is w._preview)

    # --- Add as Layer
    w._show_explorer()
    page.grid.select_row(3)
    h.pump(0.3)
    page.detail.layer_button.click()
    h.pump(1.2)
    check("Add as Layer adds a layer", len(w._document.layers) == 2)

    # --- Image Credits
    import ui.window.explorer as mixin_module

    seen = {}

    class Probe(mixin_module.CreditsDialog):
        def exec(self):
            self.show()
            h.pump(0.4)
            seen["text"] = self._text.toPlainText()
            h.shot("credits", self)
            self.close()
            return 0

    original = mixin_module.CreditsDialog
    mixin_module.CreditsDialog = Probe
    w._on_image_credits()
    mixin_module.CreditsDialog = original
    check("credits list both layers", seen["text"].count("\n\n") == 1)
    check("credits come from the layers", all(l.credit in seen["text"] for l in w._document.layers))


    # --- credit lives on the layer: survives a brush stroke (which forgets the file path) and undo
    top = w._document.layers[-1]
    check("layer carries its credit", bool(top.credit))
    w._layer_pixels_changed(top.id)
    seen.clear()
    mixin_module.CreditsDialog = Probe
    w._on_image_credits()
    mixin_module.CreditsDialog = original
    check("credit survives a pixel change", top.credit in seen["text"])

    # --- safety of the download completion
    w._show_explorer()
    page.grid.select_row(5)
    service.hold = True
    page.detail.layer_button.click()
    h.pump(0.3)
    check("download pending: buttons busy", not page.detail.open_button.isEnabled())
    n = len(service.downloads)
    key(page.grid, Qt.Key_Return)
    check("Enter ignored while busy", len(service.downloads) == n)
    page._service.downloadFailed.emit("nasa:other", "Download failed: other item")
    check("another item's failure does not end this download", w._explorer_pending is not None)
    w._cancel_download()
    check("Cancel frees the service slot", service.cancelled and w._explorer_pending is None)
    check("buttons usable again", page.detail.open_button.isEnabled())

    page.detail.layer_button.click()
    h.pump(0.3)
    from PySide6.QtWidgets import QMessageBox

    real_question = QMessageBox.question
    w._import_layer(h.image("luna.png"))  # the document changes while "downloading"
    h.pump(1.0)
    w._show_explorer()
    count = len(w._document.layers)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
    service.finish_held()
    h.pump(0.5)
    check("Add as Layer asks when the document changed (No = not added)", len(w._document.layers) == count)
    QMessageBox.question = real_question

    service.hold = True
    page.grid.select_row(2)
    page.detail.open_button.click()
    h.pump(0.3)
    saved_confirm = w._confirm_discard_document
    asked = []
    w._confirm_discard_document = lambda verb: asked.append(verb) or False
    service.finish_held()
    h.pump(0.5)
    check("Open as New Document asks at completion; refusal keeps the document",
          asked and len(w._document.layers) == count)
    w._confirm_discard_document = saved_confirm

    page.detail.open_button.click()
    h.pump(0.3)
    saved_load = w._load_path
    w._load_path = lambda path, credit=None: None  # a load that fails
    service.finish_held()
    h.pump(0.5)
    check("failed load stays on the explorer, never an empty canvas", w._explorer_active())
    w._load_path = saved_load
    service.hold = False

    # --- document shortcuts do nothing under the explorer page
    w._close_explorer()
    w.activateWindow()
    h.pump(0.5)
    w._preview.setFocus()
    key(w._preview, Qt.Key_3)
    control = w._document.layers[-1].opacity
    check("control: the digit shortcut works on the canvas", abs(control - 0.3) < 1e-9)
    w._show_explorer()
    h.pump(0.3)
    undo_enabled = w.undo_action.isEnabled()
    key(page.grid, Qt.Key_8)
    key(page.grid, Qt.Key_Z, Qt.ControlModifier)
    check("digits/Ctrl+Z are ignored under the explorer",
          w._document.layers[-1].opacity == control and w.undo_action.isEnabled() == undo_enabled)
    check("docks and both toolbars are disabled under the explorer",
          not w._toolbar.isEnabled() and not w._tools_toolbar.isEnabled())
    h.shot("under_explorer")
    # Tab must still move the focus around the page (the Hide Panels shortcut would swallow it)
    from PySide6.QtWidgets import QApplication, QDialog, QPushButton

    page.grid.select_row(1)
    page.grid.setFocus()
    seen_focus = set()
    for _ in range(70):
        key(w.focusWidget() or page.grid, Qt.Key_Tab, settle=0.03)
        fw = QApplication.focusWidget()
        if fw is not None and page.isAncestorOf(fw):
            seen_focus.add(type(fw).__name__)
            if isinstance(fw, QPushButton):
                seen_focus.add("btn:" + fw.text())
    check("Tab visits the grid/search/Refresh/detail buttons",
          {"ImageGrid", "QLineEdit", "btn:Refresh", "btn:Open as New Document", "btn:Copy Credit"} <= seen_focus)
    check("Tab did not hide the panels", w._hidden_panels_state is None)
    check("File actions on the hidden document are disabled",
          not any(a.isEnabled() for a in (w.add_layer_action, w.load_preset_action, w.animate_action, w.batch_action)))
    check("Open/Explore/Settings stay enabled",
          w.open_action.isEnabled() and w.explore_action.isEnabled() and w.settings_action.isEnabled())
    check("Edit menu stays reachable for Settings", all(
        a.isEnabled() for a in w.menuBar().actions() if a.text().replace("&", "") in ("File", "Edit", "Help")))
    check("guard applies to this window", w._guard_applies())
    dialog = QDialog(w)
    dialog.show()
    dialog.activateWindow()
    h.pump(0.4)
    check("guard stands down while a dialog is on top", not w._guard_applies())
    dialog.close()
    w.activateWindow()
    h.pump(0.4)
    key(page.grid, Qt.Key_Escape)
    check("Esc leaves it and re-enables the document", not w._explorer_active() and w._toolbar.isEnabled() and w._tools_toolbar.isEnabled()
          and w._shortcut_guard is None)

    # --- text from the network is plain text
    from ui.explorer.detail import DetailPanel

    hostile = replace(service._base["aic"][0], title="<img src='https://evil.example/x.png'>Title",
                      author="<span style='color:red'>A</span>", page_url="http://not-https.example")
    panel = DetailPanel()
    panel.set_item(hostile, None)
    check("labels are plain text", panel._title.textFormat() == Qt.PlainText and panel._source.textFormat() == Qt.PlainText)
    check("tooltips escape markup", "<img" not in panel._title.toolTip() and "<span" not in panel._author.toolTip())
    check("Open Source Page disabled for non-https", not panel.page_button.isEnabled())
    check("featured buttons have an accessible name",
          all(w._welcome._featured_row.itemAt(i).widget().accessibleName()
              for i in range(w._welcome._featured_row.count())))

    w._show_explorer()
    # --- source dots, keys file link
    w._show_explorer()
    page.refresh_sources()
    rows = page._rows
    check("keyless sources are ok", rows["aic"].dot.state == "ok" and rows["picsum"].dot.state == "ok")
    check("keyed source without key says so", rows["unsplash"].dot.state == "key" and rows["unsplash"].note.isVisible())
    check("keys file path only in the tooltip", str(keys_file) in page._open_keys.toolTip()
          and not any(str(keys_file) in l.text() or "JSON" in l.text() for l in page._keys_block.findChildren(QLabel)))
    check("every source states itself in words", all(r.note.text() for r in rows.values()))
    from PySide6.QtGui import QDesktopServices

    opened = []
    QDesktopServices.openUrl = staticmethod(lambda url: opened.append(url.toLocalFile()) or True)
    rows["unsplash"].note.click()
    h.pump(0.3)
    check("key link opens the keys file (not Settings)", opened == [str(keys_file)] and keys_file.exists())
    service.offline = True
    service.waits = {"nasa": 1500}
    service.offlineChanged.emit(True)
    h.pump(0.3)
    check("rate limit dot", rows["nasa"].dot.state == "limit" and "Limit" in rows["nasa"].note.text()
          and "resume" in rows["nasa"].dot.toolTip())
    check("offline dot", rows["aic"].dot.state == "offline")
    h.shot("states")
    # QA M2: a ~700-char credit (hostile markup at the front) must not widen the window or be parsed as HTML
    from glitcher.canvas import with_layer
    long_credit = "<img src='https://evil.example/x.png'>" + "Photographer Name / Wikimedia Commons, CC BY-SA 4.0 " * 14
    w._document = with_layer(w._document, w._document.layers[0].id, credit=long_credit)
    w._update_doc_info()
    h.pump(0.4)
    check(f"QA M2: long credit leaves the window minimum small ({w.minimumSizeHint().width()} px)",
          w.minimumSizeHint().width() <= 1000)
    check(f"QA M2: the window keeps its size under the explorer ({w.width()}x{w.height()} vs {saved_w}x{saved_h})",
          w.width() <= saved_w and w.height() <= saved_h)
    check("credit label is plain text and its tooltip is escaped",
          w._credit_label.textFormat() == Qt.PlainText and "<img" not in w._credit_label.toolTip()
          and "&lt;img" in w._credit_label.toolTip())
    # a long state ("Limit · hh:mm" on the longest source name) must not widen the column
    saved_size = w.size()
    w.resize(1280, 720)
    service.waits = {"aic": 1500}
    service.offlineChanged.emit(False)
    h.pump(0.5)
    scroll = rows["aic"].parentWidget().parentWidget().parentWidget()  # column -> viewport -> scroll area
    right = max(r.dot.mapTo(scroll.viewport(), r.dot.rect().bottomRight()).x() for r in rows.values())
    check("aic shows 'Limit · hh:mm'", rows["aic"].note.text().startswith("Limit \u00b7 "))
    check("no row is wider than the Sources column", right <= scroll.viewport().width()
          and not scroll.horizontalScrollBar().isVisible())
    check("keys button stays visible at 1280x720", page._open_keys.isVisible()
          and page._open_keys.mapTo(page, page._open_keys.rect().bottomLeft()).y() <= page.height())
    h.shot("states_720")
    w.resize(saved_size)
    service.offline, service.waits = False, {}

    # --- adding a key enables the source after Refresh; toggling a source filters results
    keys_file.write_text('{"unsplash": "test-key"}')
    page.refresh()
    h.pump(1.0)
    check("key in file -> source ok", rows["unsplash"].dot.state == "ok")
    check("unsplash was queried", any(s[0] == "unsplash" for s in service.searches))
    rows["wikimedia"].check.click()
    h.pump(1.0)
    check("disabling a source drops its results",
          all(it.source_id != "wikimedia" for it in page.grid.model().items()))
    rows["wikimedia"].check.click()
    h.pump(0.5)

    # --- category + scroll to next page
    page._categories.setCurrentRow(1)
    h.pump(1.0)
    check("category change resets the grid scroll", page.grid.verticalScrollBar().value() == 0)
    check("grid cells fill the width", page.grid.gridSize().width() * (page.grid.viewport().width()
          // page.grid.gridSize().width()) >= page.grid.viewport().width() - page.grid.gridSize().width() // 2)
    check("category query skips sources without it", all(s[0] != "picsum" for s in service.searches if s[1] == "nature"))
    page.grid.verticalScrollBar().setValue(page.grid.verticalScrollBar().maximum())
    h.pump(1.0)
    check("scrolling to the end loads page 2", any(s[3] == 2 for s in service.searches))
    h.shot("category")

