"""Context menu for one or more selected document tabs."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QLabel, QMenu, QWidget, QWidgetAction

from pdfalchemy.core.merge import MAX_MERGE_SOURCES
from pdfalchemy.ui.icons import close_icon, compress_icon, merge_icon, print_icon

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


def compress_label(count: int) -> str:
    """``"Compress..."`` for one document, ``"Compress 3 documents..."`` for three."""
    return f"Compress {count} documents..." if count > 1 else "Compress..."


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


class MergeWithMenu(_CheckListMenu):
    """ "Merge with..." submenu: the other documents to check, then "Merge".

    Used by the tab menu and the Edit menu; disabled without candidates.
    """

    #: Emitted with the positions (in the candidates) of the checked
    #: documents to merge with.
    merge_requested = Signal(list)

    def __init__(
        self, parent: QWidget | None = None, candidates: list[str] | None = None
    ) -> None:
        super().__init__("Merge with...", parent)
        self.setObjectName("mergeWithMenu")
        self.setIcon(merge_icon())
        self.setToolTipsVisible(True)
        self.candidate_actions: list[QAction] = []
        self._separator = self.addSeparator()
        self.confirm_action = self.addAction(merge_icon(), "Merge")
        self.confirm_action.triggered.connect(self._confirm)
        self.set_candidates(candidates or [])

    def set_candidates(self, names: list[str]) -> None:
        """List ``names`` (all unchecked) as the documents to merge with."""
        for action in self.candidate_actions:
            self.removeAction(action)
            action.deleteLater()
        self.candidate_actions = []
        for name in names:
            action = QAction(name, self)
            action.setCheckable(True)
            action.toggled.connect(self._update_confirm)
            self.insertAction(self._separator, action)
            self.candidate_actions.append(action)
        self.setEnabled(bool(names))
        self._update_confirm()

    def _checked_positions(self) -> list[int]:
        return [i for i, a in enumerate(self.candidate_actions) if a.isChecked()]

    def _update_confirm(self) -> None:
        checked = len(self._checked_positions())
        too_many = checked + 1 > MAX_MERGE_SOURCES
        self.confirm_action.setEnabled(checked > 0 and not too_many)
        self.confirm_action.setToolTip(MERGE_LIMIT_TOOLTIP if too_many else "")

    def _confirm(self) -> None:
        positions = self._checked_positions()
        if positions:
            self.merge_requested.emit(positions)


class TabContextMenu(QMenu):
    """Names the tab(s) it applies to in a header, followed by the actions.

    "Print..." prints the tab(s), each as its own print job, and
    "Compress..." compresses the ``document_count`` documents among them
    (default: all). For a single
    tab, "Merge with..." (a :class:`MergeWithMenu`) lists ``merge_candidates``
    (names of the other documents) to check; for several, "Merge all files"
    merges them, if ``selection_mergeable`` and within
    :data:`MAX_MERGE_SOURCES`.
    """

    close_requested = Signal()
    print_requested = Signal()
    compress_requested = Signal()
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
        document_count: int | None = None,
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
        documents = len(names) if document_count is None else document_count
        self.compress_action = self.addAction(
            compress_icon(), compress_label(documents)
        )
        self.compress_action.setEnabled(documents > 0)
        self.compress_action.triggered.connect(self.compress_requested)
        self.addSeparator()

        self.merge_with_menu: MergeWithMenu | None = None
        self.merge_with_actions: list[QAction] = []
        self.merge_confirm_action: QAction | None = None
        self.merge_all_action: QAction | None = None
        if len(names) == 1:
            menu = MergeWithMenu(self, merge_candidates)
            menu.merge_requested.connect(self.merge_with_requested)
            self.addMenu(menu)
            self.merge_with_menu = menu
            self.merge_with_actions = menu.candidate_actions
            self.merge_confirm_action = menu.confirm_action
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
