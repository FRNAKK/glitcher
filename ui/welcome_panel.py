"""What the canvas area shows before anything is open: the two ways in
(open an image, open a project), the recent files, and a drop hint.

A dumb widget like ``ui/layers_panel.py``: it only emits intent; MainWindow
does the opening (and handles drops — this widget doesn't accept them, so
they reach the window).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from glitcher import __version__
from ui.app_icon import render_app_icon
from ui.explorer.detail import plain_tooltip

LOGO_SIZE = 88
MAX_SHOWN = 6
FEATURED_THUMB = QSize(104, 72)
PROJECT_SUFFIX = ".glitchproj"
MIN_WIDTH = 420
SIDE_MARGIN = 12
RECENT_MAX = 560
RECENT_PAD = 24  # the button's own padding


class WelcomePanel(QWidget):
    openImageRequested = Signal()
    openProjectRequested = Signal()
    recentRequested = Signal(str)  # path
    exploreRequested = Signal()
    sampleRequested = Signal()
    featuredRequested = Signal(str)  # explorer item key

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        logo = QLabel()
        self._logo = logo
        self._logo_dpr = 0.0
        self._apply_logo()  # again in showEvent, once the widget knows its real screen
        logo.setAlignment(Qt.AlignCenter)

        title = QLabel("Glitcher")
        title.setProperty("class", "welcome-title")
        title.setAlignment(Qt.AlignCenter)
        version = QLabel(f"v{__version__}")
        version.setProperty("class", "muted-sm")
        version.setAlignment(Qt.AlignCenter)

        open_image = QPushButton("Open Image…")
        open_image.setProperty("class", "primary")
        open_image.setCursor(Qt.PointingHandCursor)
        open_image.setToolTip("Open an image (Ctrl+O)")
        open_image.clicked.connect(self.openImageRequested.emit)
        open_project = QPushButton("Open Project…")
        open_project.setCursor(Qt.PointingHandCursor)
        open_project.clicked.connect(self.openProjectRequested.emit)
        sample = QPushButton("Try an Example")
        sample.setCursor(Qt.PointingHandCursor)
        sample.setToolTip("Open a built-in example image to try the effects")
        sample.clicked.connect(self.sampleRequested.emit)
        explore = QPushButton("Explore Images…")
        explore.setCursor(Qt.PointingHandCursor)
        explore.setToolTip("Browse free images from the web and open one (Ctrl+Shift+X)")
        explore.clicked.connect(self.exploreRequested.emit)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        buttons.addWidget(open_image)
        buttons.addWidget(open_project)
        buttons.addWidget(sample)
        buttons.addWidget(explore)
        buttons.addStretch(1)

        drop_hint = QLabel("or drop an image anywhere in this window")
        drop_hint.setProperty("class", "muted-sm")
        drop_hint.setAlignment(Qt.AlignCenter)

        self._featured_title = QLabel("FEATURED \u00b7 FREE IMAGES FROM THE WEB")
        self._featured_title.setProperty("class", "muted-sm")
        self._featured_title.setAlignment(Qt.AlignCenter)
        self._featured_title.setToolTip("Free images from online sources: click one to open it in the explorer")
        self._featured_title.hide()
        self._featured_row = QHBoxLayout()
        self._featured_row.setSpacing(6)
        self._featured_row.setAlignment(Qt.AlignCenter)

        self._recent_title = QLabel("RECENT")
        self._recent_title.setProperty("class", "muted-sm")
        self._recent: list[tuple[QPushButton, str]] = []  # (button, full text), re-elided on resize
        self._recent_box = QVBoxLayout()
        self._recent_box.setSpacing(2)

        column = QVBoxLayout()
        column.setSpacing(10)
        column.addStretch(1)
        column.addWidget(logo)
        column.addWidget(title)
        column.addWidget(version)
        column.addSpacing(14)
        column.addLayout(buttons)
        column.addWidget(drop_hint)
        column.addSpacing(14)
        column.addWidget(self._featured_title)
        column.addLayout(self._featured_row)
        column.addSpacing(14)
        column.addWidget(self._recent_title)
        column.addLayout(self._recent_box)
        column.addStretch(2)

        outer = QHBoxLayout(self)
        outer.addStretch(1)
        outer.addLayout(column)
        outer.addStretch(1)

    def set_recent(self, paths: list[Path]) -> None:
        while self._recent_box.count():
            widget = self._recent_box.takeAt(0).widget()
            if widget is not None:
                widget.hide()  # gone now, not one event-loop turn later
                widget.deleteLater()
        self._recent = []
        shown = paths[:MAX_SHOWN]
        self._recent_title.setVisible(bool(shown))
        for path in shown:
            kind = "Project" if path.suffix == PROJECT_SUFFIX else "Image"
            text = f"{path.name}  ·  {kind} in {path.parent.name or path.parent}"
            button = QPushButton(text.replace("&", "&&"))
            button.setProperty("class", "recent")
            button.setToolTip(plain_tooltip(f"{path.name}\n{path.parent}"))
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, p=str(path): self.recentRequested.emit(p))
            self._recent_box.addWidget(button)
            self._recent.append((button, text))
        self._elide_recent()

    def _apply_logo(self) -> None:
        dpr = max(1.0, self.devicePixelRatioF())
        if dpr == self._logo_dpr:
            return
        self._logo_dpr = dpr
        pixmap = QPixmap.fromImage(render_app_icon(round(LOGO_SIZE * dpr)))
        pixmap.setDevicePixelRatio(dpr)
        self._logo.setPixmap(pixmap)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        self._apply_logo()

    def set_featured(self, entries: list[tuple[str, str, QPixmap]]) -> None:
        """The "in evidenza" strip: (item key, tooltip, thumbnail) — empty hides it."""
        while self._featured_row.count():
            widget = self._featured_row.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._featured_title.setVisible(bool(entries))
        for key, tip, pixmap in entries[:MAX_SHOWN]:
            button = QPushButton()
            button.setIcon(QIcon(pixmap))
            button.setIconSize(FEATURED_THUMB)
            button.setFixedSize(FEATURED_THUMB + QSize(8, 8))
            button.setToolTip(plain_tooltip(tip))
            button.setAccessibleName(f"Explore image: {tip}")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, k=key: self.featuredRequested.emit(k))
            self._featured_row.addWidget(button)
        self._fit_featured()

    # The strip is 6 x ~112px: as the central area's minimum width it squeezed
    # both docks to ~250px on a 1280px window. Instead the panel asks for little
    # and shows only as many thumbnails as fit.
    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        return QSize(MIN_WIDTH, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._fit_featured()
        self._elide_recent()

    def _elide_recent(self) -> None:
        """Long file names are cut with "…" to the panel width (full name in the tooltip)."""
        room = min(RECENT_MAX, max(MIN_WIDTH, self.width()) - 2 * SIDE_MARGIN)
        for button, text in self._recent:
            button.ensurePolished()  # QSS font, or the metrics are those of the default font
            elided = button.fontMetrics().elidedText(text, Qt.ElideMiddle, room - RECENT_PAD)
            button.setText(elided.replace("&", "&&"))  # "&" would become an Alt shortcut
            button.setMaximumWidth(room)

    def _fit_featured(self) -> None:
        step = FEATURED_THUMB.width() + 8 + self._featured_row.spacing()
        fit = max(1, (self.width() - 2 * SIDE_MARGIN + self._featured_row.spacing()) // step)
        for i in range(self._featured_row.count()):
            widget = self._featured_row.itemAt(i).widget()
            if widget is not None:
                widget.setVisible(i < fit)
