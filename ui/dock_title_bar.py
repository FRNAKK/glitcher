"""The title bar of a dock that is alone or floating: name, float / "Dock back", close.

Qt's own bar drew two tiny glyph buttons that ignored the theme and did not line up with the
name. This one uses the token scale (24 px hit targets, 16 px icons, 8 px gutters), repaints its
icons with the theme (``IconButton``) and makes the way back explicit: a floating panel shows a
"Dock back" button, and a double click on the bar toggles floating (Qt's own handling; dragging also
moves the dock: mouse events the bar ignores reach the ``QDockWidget``).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QHBoxLayout, QMenu, QPushButton, QWidget

from ui.elided_label import ElidedLabel
from ui.icons import IconButton, make_icon
from ui.theme import get_theme_manager
from ui.theme_tokens import HIT_MIN, ICON_SM, SPACE_SM, SPACE_XS

FLOAT_TIP = "Float panel: detach it into its own window (or double-click the title)"
DOCK_TIP = "Dock back: return the panel to the window (or double-click the title)"
CLOSE_TIP = "Close panel (bring it back from View > Panels)"


class DockTitleBar(QWidget):
    def __init__(self, dock: QDockWidget) -> None:
        super().__init__(dock)
        self._dock = dock
        self.setProperty("class", "dock-title")
        self.setObjectName("dockTitleBar")
        self.setAttribute(Qt.WA_StyledBackground, True)  # a plain QWidget ignores the QSS background
        self.setToolTip(dock.toolTip())
        self._title = ElidedLabel(dock.windowTitle())
        self._title.setProperty("class", "dock-title-text")
        self._float_button = IconButton("float", FLOAT_TIP, self, size=HIT_MIN, icon_size=ICON_SM)
        self._float_button.setProperty("class", "title-button")
        self._dock_button = QPushButton(" Dock back")
        self._dock_button.setProperty("class", "title-button-text")
        self._dock_button.setToolTip(DOCK_TIP)
        self._dock_button.setAccessibleName("Dock back")
        self._dock_button.setCursor(Qt.PointingHandCursor)
        self._close_button = IconButton("close", CLOSE_TIP, self, size=HIT_MIN, icon_size=ICON_SM)
        self._close_button.setProperty("class", "title-button")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACE_SM + SPACE_XS, SPACE_XS, SPACE_XS, SPACE_XS)
        layout.setSpacing(SPACE_XS)
        layout.addWidget(self._title, 1)
        layout.addWidget(self._dock_button)
        layout.addWidget(self._float_button)
        layout.addWidget(self._close_button)

        self._float_button.clicked.connect(self.toggle_floating)
        self._dock_button.clicked.connect(self.toggle_floating)
        self._close_button.clicked.connect(dock.close)
        dock.topLevelChanged.connect(self._sync)
        dock.windowTitleChanged.connect(self._title.setText)
        get_theme_manager().changed.connect(self._refresh_dock_icon)
        self._sync(dock.isFloating())

    # -- state

    def toggle_floating(self) -> None:
        self._dock.setFloating(not self._dock.isFloating())

    def _sync(self, floating: bool) -> None:
        self._float_button.setVisible(not floating)
        self._dock_button.setVisible(floating)
        self._refresh_dock_icon()
        dock = self._dock
        # QDockWidget[floating="true"] in the QSS reads Qt's own property; never setProperty("floating")
        # here: that is the real setFloating() and crashes a title-bar drag
        for widget in (dock, self):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def _refresh_dock_icon(self) -> None:
        palette = get_theme_manager().palette
        self._dock_button.setIcon(make_icon("dock", palette.text, ICON_SM))

    # -- mouse

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.addAction("Dock back" if self._dock.isFloating() else "Float panel", self.toggle_floating)
        menu.addAction("Close panel", self._dock.close)
        menu.exec(event.globalPos())
