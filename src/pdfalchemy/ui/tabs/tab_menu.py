"""Context menu for one or more selected document tabs."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QLabel, QMenu, QWidget, QWidgetAction

from pdfalchemy.core.merge import MAX_MERGE_SOURCES
from pdfalchemy.ui.icons import close_icon, merge_icon, print_icon

#: The header is elided beyond this width (px) so long file names don't
#: stretch the menu across the screen.
_HEADER_MAX_WIDTH = 320

MERGE_LIMIT_TOOLTIP = f"Up to {MAX_MERGE_SOURCES} documents can be merged"


def menu_title(names: list[str]) -> str:
    """``"a.pdf"`` for one tab, ``"a.pdf + 2 more"`` for three."""
    if len(names) <= 1:
        return names[0] if names else ""
    return f"{names[0]} + {len(names) - 1} more"


def print_label(count: int) -> str:
    """``"Print..."`` for one tab, ``"Print 3 documents..."`` for three."""
    return f"Print {count} documents..." if count > 1 else "Print..."


class _CheckListMenu(QMenu):
    """A menu that stays open when one of its checkable actions is toggled."""

    def _toggle_active(self) -> bool:
        action = self.activeAction()
        if action is None or not action.isCheckable() or not action.isEnabled():
            return False
        action.trigger()
        return True

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._toggle_active():
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if (
            event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
            and self._toggle_active()
        ):
            event.accept()
            return
        super().keyPressEvent(event)


class TabContextMenu(QMenu):
    """Names the tab(s) it applies to in a header, followed by the actions.

    "Print..." prints the tab(s), each as its own print job. For a single
    tab, "Merge with..." lists ``merge_candidates`` (names of the other
    documents) to check; for several, "Merge all files" merges them, if
    ``selection_mergeable`` and within :data:`MAX_MERGE_SOURCES`.
    """

    close_requested = Signal()
    print_requested = Signal()
    #: Emitted with the positions (in ``merge_candidates``) of the checked
    #: documents to merge the tab with.
    merge_with_requested = Signal(list)
    merge_all_requested = Signal()

    def __init__(
        self,
        names: list[str],
        parent: QWidget | None = None,
        merge_candidates: list[str] | None = None,
        selection_mergeable: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("tabContextMenu")
        self.setToolTipsVisible(True)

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

        self.print_action = self.addAction(print_icon(), print_label(len(names)))
        self.print_action.triggered.connect(self.print_requested)
        self.addSeparator()

        self.merge_with_menu: QMenu | None = None
        self.merge_with_actions: list[QAction] = []
        self.merge_confirm_action: QAction | None = None
        self.merge_all_action: QAction | None = None
        if len(names) == 1:
            self._add_merge_with_menu(merge_candidates or [])
        elif len(names) > 1:
            self.merge_all_action = self.addAction(merge_icon(), "Merge all files")
            if len(names) > MAX_MERGE_SOURCES:
                self.merge_all_action.setEnabled(False)
                self.merge_all_action.setToolTip(MERGE_LIMIT_TOOLTIP)
            elif not selection_mergeable:
                self.merge_all_action.setEnabled(False)
            self.merge_all_action.triggered.connect(self.merge_all_requested)
        self.addSeparator()

        self.close_action = self.addAction(close_icon(), "Close")
        self.close_action.triggered.connect(self.close_requested)

    def _add_merge_with_menu(self, candidates: list[str]) -> None:
        menu = _CheckListMenu("Merge with...", self)
        menu.setObjectName("mergeWithMenu")
        menu.setIcon(merge_icon())
        menu.setToolTipsVisible(True)
        for name in candidates:
            action = menu.addAction(name)
            action.setCheckable(True)
            action.toggled.connect(self._update_merge_confirm)
            self.merge_with_actions.append(action)
        menu.addSeparator()
        self.merge_confirm_action = menu.addAction(merge_icon(), "Merge")
        self.merge_confirm_action.triggered.connect(self._confirm_merge_with)
        menu.setEnabled(bool(candidates))
        self.addMenu(menu)
        self.merge_with_menu = menu
        self._update_merge_confirm()

    def _checked_positions(self) -> list[int]:
        return [i for i, a in enumerate(self.merge_with_actions) if a.isChecked()]

    def _update_merge_confirm(self) -> None:
        checked = len(self._checked_positions())
        too_many = checked + 1 > MAX_MERGE_SOURCES
        self.merge_confirm_action.setEnabled(checked > 0 and not too_many)
        self.merge_confirm_action.setToolTip(MERGE_LIMIT_TOOLTIP if too_many else "")

    def _confirm_merge_with(self) -> None:
        positions = self._checked_positions()
        if positions:
            self.merge_with_requested.emit(positions)
