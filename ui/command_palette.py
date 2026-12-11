"""Ctrl+K command palette — fuzzy-find an effect to add or any menu/toolbar command.

Commands are read from the window's real ``QAction``s (menus, then toolbars), so
name, shortcut and enabled state can never drift from the menus. A command is
enabled only if its action and every menu/toolbar above it are (the explorer
disables whole menus). The chosen command runs after the palette has closed.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QSize, QTimer, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

MAX_ROWS = 250
ROW_HEIGHT = 30  # px; the row widget's own sizeHint is read before QSS applies and comes out too small


@dataclass(frozen=True)
class Command:
    name: str
    path: str  # "Layer", "View ▸ Interface Size", "Toolbar"
    shortcut: str
    enabled: bool
    action: QAction


def _clean(text: str) -> str:
    return text.replace("&", "").rstrip("….").strip()


def fuzzy_score(query: str, text: str) -> int | None:
    """None if ``query`` does not match; higher is better. Each space-separated
    token must be a substring (word-start preferred) or, failing that, a subsequence."""
    haystack = text.lower()
    total = 0
    for token in query.lower().split():
        at = haystack.find(token)
        if at >= 0:
            word_start = at == 0 or not haystack[at - 1].isalnum()
            total += 200 - min(at, 100) + (50 if word_start else 0)
            continue
        pos, gaps = -1, 0
        for ch in token:
            nxt = haystack.find(ch, pos + 1)
            if nxt < 0:
                return None
            gaps += nxt - pos - 1 if pos >= 0 else 0
            pos = nxt
        total += max(1, 60 - gaps)
    return total


def collect_commands(window) -> list[Command]:
    """Every distinct action of the menu bar and the toolbars, in that order."""
    seen: set[int] = set()
    out: list[Command] = []

    def add(action: QAction, path: str, enabled_above: bool) -> None:
        if action.isSeparator() or action.menu() is not None or id(action) in seen:
            return
        name = _clean(action.text())
        if not name:
            return
        seen.add(id(action))
        out.append(Command(name, path, action.shortcut().toString(QKeySequence.NativeText),
                           enabled_above and action.isEnabled(), action))

    def walk(menu, trail: list[str], enabled: bool) -> None:
        menu.aboutToShow.emit()  # lazily-filled menus (Open Recent, Panels) populate themselves
        for action in menu.actions():
            sub = action.menu()
            if sub is not None:
                walk(sub, [*trail, _clean(action.text())], enabled and action.isEnabled())
            else:
                add(action, " ▸ ".join(trail), enabled)

    for top in window.menuBar().actions():
        if top.menu() is not None:
            walk(top.menu(), [_clean(top.text())], top.isEnabled())
    for bar in window.findChildren(QToolBar):
        for action in bar.actions():
            add(action, "Toolbar", bar.isEnabled())
    return out


class CommandPalette(QDialog):
    def __init__(self, effects: list[type], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Command Palette")
        self.setModal(True)
        self.resize(460, 380)
        self.selected: type | None = None  # an effect class to add
        self.chosen_action: QAction | None = None  # a command, run after close
        self._effects = list(effects)
        refresh = getattr(parent, "_refresh_clipboard_actions", None)
        if refresh is not None:
            refresh()  # lazily-maintained enabled states must be current
        self._commands = collect_commands(parent) if parent is not None and hasattr(parent, "menuBar") else []
        add_effect = getattr(parent, "add_effect_action", None)
        self._effects_enabled = add_effect.isEnabled() if add_effect is not None else True

        layout = QVBoxLayout(self)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search commands and effects…")
        self._list = QListWidget()
        self._list.setAccessibleName("Commands")
        layout.addWidget(self._search)
        layout.addWidget(self._list)

        self._search.textChanged.connect(self._on_filter)
        self._search.returnPressed.connect(self._accept_current)
        self._list.itemDoubleClicked.connect(lambda _item: self._accept_current())

        self._on_filter("")
        self._search.setFocus()

    # ------------------------------------------------------------ entries

    def _entries(self) -> list[tuple[str, str, str, bool, object]]:
        rows = [(c.name, c.path, c.shortcut, c.enabled, c.action) for c in self._commands]
        rows += [(cls.label, "Add Effect", "", self._effects_enabled, cls) for cls in self._effects]
        return rows

    def _on_filter(self, text: str) -> None:
        self._list.clear()
        ranked = []
        for order, (name, path, shortcut, enabled, target) in enumerate(self._entries()):
            score = fuzzy_score(text, f"{name} {path}") if text.strip() else 0
            if score is not None:
                ranked.append((-int(enabled), -score, order, name, path, shortcut, enabled, target))
        ranked.sort(key=lambda r: r[:3])
        for *_key, name, path, shortcut, enabled, target in ranked[:MAX_ROWS]:
            self._add_row(name, path, shortcut, enabled, target)
        for row in range(self._list.count()):
            if self._list.item(row).flags() & Qt.ItemIsEnabled:
                self._list.setCurrentRow(row)
                break

    def _add_row(self, name: str, path: str, shortcut: str, enabled: bool, target: object) -> None:
        item = QListWidgetItem()
        item.setData(Qt.UserRole, target)
        if not enabled:
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(6, 2, 6, 2)
        label = QLabel(name)
        label.setTextFormat(Qt.PlainText)
        if not enabled:
            label.setProperty("class", "muted")
        box.addWidget(label)
        box.addSpacing(6)
        for text in (path, None, shortcut):
            if text is None:
                box.addStretch(1)
            elif text:
                small = QLabel(text)
                small.setTextFormat(Qt.PlainText)
                small.setProperty("class", "muted")
                box.addWidget(small)
        row.setAttribute(Qt.WA_TranslucentBackground)
        item.setSizeHint(QSize(0, ROW_HEIGHT))
        self._list.addItem(item)
        self._list.setItemWidget(item, row)

    # ------------------------------------------------------------- accept

    def _accept_current(self) -> None:
        item = self._list.currentItem()
        if item is None or not item.flags() & Qt.ItemIsEnabled:
            return
        target = item.data(Qt.UserRole)
        if isinstance(target, QAction):
            self.chosen_action = target
        else:
            self.selected = target
        self.accept()

    def done(self, result: int) -> None:
        super().done(result)
        action = self.chosen_action
        if result == QDialog.Accepted and action is not None:
            QTimer.singleShot(0, action.trigger)  # after the palette's own event loop is gone

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        key = event.key()
        if key in (Qt.Key_Down, Qt.Key_Up):
            count = self._list.count()
            delta = 1 if key == Qt.Key_Down else -1
            row = self._list.currentRow()
            for _ in range(count):  # skip disabled rows
                row = (row + delta) % count
                if self._list.item(row).flags() & Qt.ItemIsEnabled:
                    self._list.setCurrentRow(row)
                    break
            return
        super().keyPressEvent(event)
