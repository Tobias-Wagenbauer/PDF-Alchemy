"""Context menu for one or more selected document tabs."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QMenu, QWidget, QWidgetAction

from pdfalchemy.ui.icons import close_icon

#: The header is elided beyond this width (px) so long file names don't
#: stretch the menu across the screen.
_HEADER_MAX_WIDTH = 320


def menu_title(names: list[str]) -> str:
    """``"a.pdf"`` for one tab, ``"a.pdf + 2 more"`` for three."""
    if len(names) <= 1:
        return names[0] if names else ""
    return f"{names[0]} + {len(names) - 1} more"


class TabContextMenu(QMenu):
    """Names the tab(s) it applies to in a header, followed by the actions."""

    close_requested = Signal()

    def __init__(self, names: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("tabContextMenu")

        title = menu_title(names)
        header = QLabel(self)
        header.setObjectName("tabMenuHeader")
        header.ensurePolished()
        header.setText(
            header.fontMetrics().elidedText(
                title, Qt.TextElideMode.ElideMiddle, _HEADER_MAX_WIDTH
            )
        )
        if len(names) > 1:
            header.setToolTip("\n".join(names))
        header_action = QWidgetAction(self)
        header_action.setDefaultWidget(header)
        self.addAction(header_action)
        self.addSeparator()

        self.close_action = self.addAction(close_icon(), "Close")
        self.close_action.triggered.connect(self.close_requested)
