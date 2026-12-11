"""A card with a titled header that collapses to just that header — for
stacking inside a resizable QSplitter (see ``ui/main_window.py``'s sidebar).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSizePolicy, QToolButton, QVBoxLayout, QWidget

_NO_MAX_HEIGHT = (1 << 24) - 1  # Qt's QWIDGETSIZE_MAX; not exposed in PySide6

# Fixed rather than derived from QToolButton.sizeHint(): with the asymmetric
# `border-bottom` in #sectionHeader's QSS, Qt's style-sheet box model doesn't
# reliably fold that border into the hint, so the collapsed height came out
# a few px short and clipped the header text.
_HEADER_HEIGHT = 40


class CollapsibleSection(QWidget):
    def __init__(self, title: str, content: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        # QSS backgrounds/borders are ignored on plain QWidgets unless this
        # is set — otherwise #sectionCard's border never paints.
        self.setObjectName("sectionCard")
        self.setAttribute(Qt.WA_StyledBackground, True)

        # "&" would otherwise be eaten as a mnemonic marker ("Mix & Mask" -> "Mix _Mask").
        self._header = QToolButton(text=title.replace("&", "&&"), checkable=True, checked=True)
        self._header.setObjectName("sectionHeader")
        self._header.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._header.setArrowType(Qt.DownArrow)
        self._header.setCursor(Qt.PointingHandCursor)
        self._header.setFixedHeight(_HEADER_HEIGHT)
        self._header.toggled.connect(self._on_toggled)

        # Hiding just `content` on collapse isn't enough: this wrapper's own
        # 12px margins are reserved by its layout regardless of whether its
        # child is visible, so the wrapper itself must be hidden too — else
        # that padding fights the collapsed height cap below and the header
        # text gets clipped/overlapped.
        self._content_wrap = QWidget()
        content_layout = QVBoxLayout(self._content_wrap)
        content_layout.setContentsMargins(12, 12, 12, 12)
        content_layout.addWidget(content)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._header)
        layout.addWidget(self._content_wrap, 1)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)

    def is_expanded(self) -> bool:
        return self._header.isChecked()

    def set_expanded(self, expanded: bool) -> None:
        self._header.setChecked(expanded)

    def _on_toggled(self, expanded: bool) -> None:
        self._content_wrap.setVisible(expanded)
        self._header.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.setMaximumHeight(_NO_MAX_HEIGHT if expanded else _HEADER_HEIGHT)
        self.updateGeometry()
