"""First-run guided tour: a spotlight on one area of the window at a time, with a
small card that says what it is for (Back / Next / Skip).

**Keep ``TOUR_STEPS`` in sync with the UI** (CLAUDE.md, vincolo 19): each step
targets a widget by its ``objectName`` — a dock, a toolbar, the central page
stack, or a ``QMenu`` (the spotlight then goes on its entry in the menu bar).
A step whose target is missing or closed is skipped, never shown on nothing.
Renaming an ``objectName``, moving a panel or changing what an area does means
updating the step here; ``scripts/ui_scenarios/tour.py`` fails when a target
no longer resolves.

Shown once (``TOUR_DONE_KEY`` in QSettings, set when the tour starts) after the
launch splash, and again from Help ▸ Show Tutorial.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.theme import get_theme_manager
from ui.theme_tokens import SPACE_LG, SPACE_MD, SPACE_SM

TOUR_DONE_KEY = "tour/first_run_done"  # internal flag, not a Settings-dialog option

CARD_WIDTH = 340
HOLE_PAD = 6  # px of breathing room around the highlighted widget
EDGE = 12  # the card never touches the window edge closer than this


@dataclass(frozen=True)
class TourStep:
    target: str | None  # objectName of the widget to highlight; None = centered card, no spotlight
    title: str
    text: str


TOUR_STEPS: tuple[TourStep, ...] = (
    TourStep(
        None,
        "Welcome to Glitcher",
        "A quick tour of the main areas — about thirty seconds. Use the arrow keys or the "
        "buttons below; Esc skips. You can replay it any time from Help ▸ Show Tutorial.",
    ),
    TourStep(
        "centralStack",
        "Your image",
        "Start here: drop an image, open one (Ctrl+O), try the example, or explore free "
        "images online. The glitched result updates live. Scroll to zoom, hold \\ to see "
        "the original.",
    ),
    TourStep(
        "stepsDock",
        "Effects",
        "The effects on your image, applied top to bottom. + Add effect picks one from a "
        "gallery; drag to reorder, untick to switch one off, lock it so Generate leaves it alone.",
    ),
    TourStep(
        "moodDock",
        "Mood",
        "No idea where to start? Pick a style and press Generate, or Surprise me to add new "
        "effects on top of yours, picked from a few variants. Seed, intensity and moods are under More options.",
    ),
    TourStep(
        "parametersDock",
        "Parameters",
        "Tune the selected effect: drag across a value or type it. Mix & Mask limits the "
        "effect to part of the image. Tool Options, in the tab beside it, follows the tool "
        "you pick.",
    ),
    TourStep(
        "mainToolbar",
        "Commands",
        "Open, undo, Add effect and Surprise me, Compare with the original — and Export on "
        "the right when you are happy. Everything here is also in the menus, Effects included.",
    ),
    TourStep(
        "toolsToolbar",
        "Tools",
        "Move, select, paint, fill, write text. Painting happens underneath the effects, so "
        "your strokes get glitched too. Each tool has a one-key shortcut (V, M, B…).",
    ),
    TourStep(
        "layersDock",
        "Layers",
        "Stack images, paint layers and text, each with its own position, opacity, blend "
        "mode and effects. History, in the tab beside it, jumps back to any earlier state.",
    ),
    TourStep(
        "helpMenu",
        "Help",
        "Getting Started, every keyboard shortcut, and this tour again. More panels (Custom "
        "Effects, for one) are in View ▸ Panels. That's all — have fun breaking things.",
    ),
)


def resolve_target(window: QMainWindow, name: str) -> QWidget | None:
    """The widget ``name`` points at, or None when it does not exist."""
    return window.findChild(QWidget, name)


def target_rect(window: QMainWindow, widget: QWidget) -> QRect | None:
    """``widget``'s area in window coordinates, or None when it is not on screen.
    A ``QMenu`` is shown as its title in the menu bar."""
    if isinstance(widget, QMenu):
        bar = window.menuBar()
        geometry = bar.actionGeometry(widget.menuAction())
        if not bar.isVisible() or geometry.isEmpty():
            return None
        return QRect(bar.mapTo(window, geometry.topLeft()), geometry.size())
    if isinstance(widget, QDockWidget) and widget.isFloating():
        return None  # a floating panel is its own window: the overlay cannot reach it
    if not widget.isVisible() or widget.width() <= 0 or widget.height() <= 0:
        return None
    return QRect(widget.mapTo(window, QPoint(0, 0)), widget.size())


def step_available(window: QMainWindow, step: TourStep) -> bool:
    if step.target is None:
        return True
    widget = resolve_target(window, step.target)
    if widget is None:
        return False
    if isinstance(widget, QDockWidget):
        # A panel tabbed behind another is not visible but is still open: it is raised when shown.
        return widget.toggleViewAction().isChecked() and not widget.isFloating()
    return target_rect(window, widget) is not None


class _Card(QWidget):
    """The tour's small window: surface fill, accent frame and top band, drawn from
    the current palette on every paint (follows a theme switch, vincolo 7)."""

    def paintEvent(self, _event) -> None:  # noqa: N802 — Qt override
        palette = get_theme_manager().palette
        accent = QColor(palette.accent)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(palette.surface))
        painter.setPen(QPen(accent, 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.fillRect(QRect(0, 0, self.width(), 3), accent)


class TourOverlay(QWidget):
    """Covers the whole window (menu bar included), dims it except for a hole
    around the current target, and holds the card. Swallows input while open, so
    the app underneath cannot be changed mid-tour."""

    def __init__(self, window: QMainWindow, steps: tuple[TourStep, ...] = TOUR_STEPS) -> None:
        super().__init__(window)
        self.setObjectName("tourOverlay")
        self._window = window
        self._steps = steps
        self._index = 0
        self._hole: QRect | None = None
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_NoSystemBackground)

        self._card = _Card(self)
        self._card.setObjectName("tourCard")
        self._card.setFixedWidth(CARD_WIDTH)
        column = QVBoxLayout(self._card)
        column.setContentsMargins(SPACE_LG, SPACE_MD, SPACE_LG, SPACE_MD)
        column.setSpacing(SPACE_SM)
        self._title = QLabel()
        self._title.setTextFormat(Qt.PlainText)
        font = QFont(self._title.font())
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.15)
        self._title.setFont(font)
        self._text = QLabel()
        self._text.setTextFormat(Qt.PlainText)
        self._text.setWordWrap(True)
        column.addWidget(self._title)
        column.addWidget(self._text)
        row = QHBoxLayout()
        row.setSpacing(SPACE_SM)
        self._counter = QLabel()
        self._counter.setProperty("class", "muted-sm")
        self.skip_button = QPushButton("Skip")
        self.skip_button.setProperty("class", "ghost")
        self.back_button = QPushButton("Back")
        self.back_button.setProperty("class", "ghost")
        self.next_button = QPushButton("Next")
        self.next_button.setProperty("class", "primary")
        for button in (self.skip_button, self.back_button, self.next_button):
            button.setFocusPolicy(Qt.NoFocus)  # keys go to the overlay (arrows, Enter, Esc)
        self.skip_button.clicked.connect(self.finish)
        self.back_button.clicked.connect(self.back)
        self.next_button.clicked.connect(self.next)
        row.addWidget(self._counter)
        row.addStretch(1)
        row.addWidget(self.skip_button)
        row.addWidget(self.back_button)
        row.addWidget(self.next_button)
        column.addLayout(row)

        window.installEventFilter(self)
        get_theme_manager().changed.connect(self._on_theme_changed)

    # ------------------------------------------------------------- navigation

    @property
    def index(self) -> int:
        return self._index

    @property
    def steps(self) -> tuple[TourStep, ...]:
        return self._steps

    def start(self) -> None:
        self.setGeometry(self._window.rect())
        self.show()
        self.raise_()
        self.setFocus(Qt.OtherFocusReason)
        self._go(0, 1)

    def next(self) -> None:
        if not self._go(self._index + 1, 1):
            self.finish()

    def back(self) -> None:
        self._go(self._index - 1, -1)

    def finish(self) -> None:
        self._window.removeEventFilter(self)
        try:
            get_theme_manager().changed.disconnect(self._on_theme_changed)
        except (RuntimeError, TypeError):
            pass
        self.hide()
        self.setParent(None)  # gone from findChild at once, not only after the deferred delete
        self.deleteLater()

    def _go(self, index: int, direction: int) -> bool:
        """Move to the first available step from ``index`` in ``direction``;
        False when there is none (past either end)."""
        while 0 <= index < len(self._steps):
            if step_available(self._window, self._steps[index]):
                self._index = index
                self._show_step()
                return True
            index += direction
        return False

    def _on_theme_changed(self) -> None:
        self.update()
        self._card.update()

    def _has_available(self, start: int, direction: int) -> bool:
        index = start
        while 0 <= index < len(self._steps):
            if step_available(self._window, self._steps[index]):
                return True
            index += direction
        return False

    def _show_step(self) -> None:
        step = self._steps[self._index]
        if step.target is not None:
            widget = resolve_target(self._window, step.target)
            if isinstance(widget, QDockWidget):
                widget.raise_()  # bring a tabbed panel to the front
        self._title.setText(step.title)
        self._text.setText(step.text)
        shown = [i for i, s in enumerate(self._steps) if step_available(self._window, s)]
        position = shown.index(self._index) + 1 if self._index in shown else self._index + 1
        self._counter.setText(f"{position} / {len(shown)}")
        self.back_button.setEnabled(self._has_available(self._index - 1, -1))
        last = not self._has_available(self._index + 1, 1)
        self.next_button.setText("Done" if last else "Next")
        self._relayout()
        QTimer.singleShot(0, self._relayout)  # a raised tab gets its geometry on the next turn

    # ----------------------------------------------------------------- layout

    def _relayout(self) -> None:
        if not self.isVisible():
            return
        self.setGeometry(self._window.rect())
        self.raise_()
        step = self._steps[self._index]
        self._hole = None
        if step.target is not None:
            widget = resolve_target(self._window, step.target)
            rect = target_rect(self._window, widget) if widget is not None else None
            if rect is not None:
                self._hole = rect.adjusted(-HOLE_PAD, -HOLE_PAD, HOLE_PAD, HOLE_PAD).intersected(self.rect())
        self._card.adjustSize()
        self._card.move(self._card_position(self._card.size()))
        self.update()

    def _card_position(self, size) -> QPoint:
        area = self.rect().adjusted(EDGE, EDGE, -EDGE, -EDGE)
        w, h = size.width(), size.height()
        hole = self._hole
        if hole is None:
            return QPoint(area.center().x() - w // 2, area.center().y() - h // 2)

        def clamp(x: int, y: int) -> QPoint:
            x = max(area.left(), min(x, area.right() - w))
            y = max(area.top(), min(y, area.bottom() - h))
            return QPoint(x, y)

        big = hole.width() * hole.height() > 0.35 * self.width() * self.height()
        if big:  # the canvas: the card sits inside the spotlight, near its bottom
            return clamp(hole.center().x() - w // 2, hole.bottom() - h - 3 * EDGE)
        gap = EDGE
        candidates = (
            (hole.right() + gap, hole.top(), hole.right() + gap + w <= area.right()),  # right
            (hole.left() - gap - w, hole.top(), hole.left() - gap - w >= area.left()),  # left
            (hole.left(), hole.bottom() + gap, hole.bottom() + gap + h <= area.bottom()),  # below
            (hole.left(), hole.top() - gap - h, hole.top() - gap - h >= area.top()),  # above
        )
        for x, y, fits in candidates:
            if fits:
                return clamp(x, y)
        return clamp(hole.center().x() - w // 2, hole.center().y() - h // 2)

    # ----------------------------------------------------------------- events

    def paintEvent(self, _event) -> None:  # noqa: N802 — Qt override
        palette = get_theme_manager().palette
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        shade = QPainterPath()
        shade.addRect(self.rect())
        if self._hole is not None:
            hole = QPainterPath()
            hole.addRect(self._hole)
            shade = shade.subtracted(hole)
        painter.fillPath(shade, QColor(0, 0, 0, 165))
        accent = QColor(palette.accent)
        if self._hole is not None:
            painter.setPen(QPen(accent, 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self._hole.adjusted(1, 1, -1, -1))

    def event(self, event) -> bool:  # noqa: A003 — Qt override
        if event.type() == QEvent.ShortcutOverride:
            event.accept()  # the window's shortcuts (V, B, Esc…) stay quiet during the tour
            return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 — Qt override
        key = event.key()
        if key in (Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.next()
        elif key in (Qt.Key_Left, Qt.Key_Backspace):
            self.back()
        elif key == Qt.Key_Escape:
            self.finish()
        event.accept()

    def mousePressEvent(self, event) -> None:  # noqa: N802 — clicks never reach the app underneath
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.accept()

    def eventFilter(self, obj: QObject, event) -> bool:  # noqa: N802 — Qt override
        if obj is self._window and event.type() in (QEvent.Resize, QEvent.LayoutRequest):
            QTimer.singleShot(0, self._relayout)
        return False
