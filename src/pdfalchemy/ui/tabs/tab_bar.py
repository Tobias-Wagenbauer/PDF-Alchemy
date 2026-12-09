"""Tab bar listing the open documents.

On top of ``QTabBar`` (which provides reordering by drag, scroll buttons and
label eliding) this adds:

* per-tab close button (left of the name), "..." and "open in new window"
  (placeholder) buttons (right of the name); tabs that don't show a
  document (e.g. a merge in progress) have no "..." button or menu,
* multi-selection: Ctrl+click toggles a tab, Shift+click selects a range,
* a context menu (right-click or the "..." button) acting on the selection,
  with Print, the merge entries ("Merge with..." / "Merge all files") and
  Close.

The current tab is always part of the selection. Tabs are tracked by their
button widget rather than by index, so the selection survives reordering,
insertion and removal.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QIcon,
    QMouseEvent,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import QHBoxLayout, QTabBar, QToolButton, QWidget

from pdfalchemy.ui.icons import ICON_SIZE, close_icon, more_icon, popout_icon
from pdfalchemy.ui.tabs.tab_menu import TabContextMenu
from pdfalchemy.ui.theme import Colors

#: Tabs never grow wider than this (px); longer file names are elided.
MAX_TAB_WIDTH = 260
_TAB_BUTTON_SIZE = 20
#: Opacity of the ``accent.muted`` tint over selected, non-current tabs.
_SELECTION_TINT_ALPHA = 0.16

POPOUT_TOOLTIP = "Open in new window (coming soon)"


class _TabButtons(QWidget):
    """A tab's buttons: "..." and pop-out on its right, close on its left.

    This widget holds the right-hand pair; :attr:`close_button` is placed
    separately on the tab's left side, away from the other buttons so it
    isn't hit by accident.
    """

    menu_clicked = Signal()
    close_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("tabButtons")
        #: Whether the tab shows a document (with the "..." menu), rather
        #: than e.g. a merge in progress.
        self.is_document = True

        self.menu_button = self._create_button(
            self, "tabMenuButton", more_icon(), "More actions"
        )
        self.menu_button.clicked.connect(self.menu_clicked)
        # Placeholder: opening a document in its own window isn't built yet.
        self.popout_button = self._create_button(
            self, "tabPopoutButton", popout_icon(), POPOUT_TOOLTIP
        )
        self.close_button = self._create_button(
            parent, "tabCloseButton", close_icon(), "Close"
        )
        self.close_button.clicked.connect(self.close_clicked)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.menu_button)
        layout.addWidget(self.popout_button)

    @staticmethod
    def _create_button(
        parent: QWidget | None, name: str, icon: QIcon, tooltip: str
    ) -> QToolButton:
        button = QToolButton(parent)
        button.setObjectName(name)
        button.setIcon(icon)
        button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        button.setFixedSize(_TAB_BUTTON_SIZE, _TAB_BUTTON_SIZE)
        button.setAutoRaise(True)
        button.setToolTip(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button


class DocumentTabBar(QTabBar):
    """Tab bar for open documents with multi-selection and a context menu."""

    #: Emitted with the (ascending) indices of the tabs the user wants to
    #: close, via a tab's close button or the context menu.
    close_requested = Signal(list)

    #: Emitted with the indices of the document tabs to merge, in the order
    #: their documents should appear in the merge view.
    merge_requested = Signal(list)

    #: Emitted with the (ascending) indices of the selected tabs to print.
    print_requested = Signal(list)

    #: Emitted with the (ascending) indices of the selected document tabs
    #: to compress.
    compress_requested = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("documentTabBar")
        self.setDocumentMode(True)
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setMovable(True)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.TextElideMode.ElideRight)

        self._selected: list[QWidget] = []
        self._anchor: QWidget | None = None
        self.currentChanged.connect(self._on_current_changed)

    # -- Selection ---------------------------------------------------------

    def selected_indices(self) -> list[int]:
        """Indices of the selected tabs, in ascending order."""
        indices = (self._index_of(buttons) for buttons in self._selected)
        return sorted(index for index in indices if index >= 0)

    def _select(self, indices: list[int], anchor: int | None = None) -> None:
        self._selected = [self._buttons_at(index) for index in indices]
        if anchor is not None:
            self._anchor = self._buttons_at(anchor)
        self.update()

    def _toggle(self, index: int) -> None:
        selected = self.selected_indices()
        if index in selected:
            if len(selected) == 1:
                return
            selected.remove(index)
            self._select(selected, anchor=index)
            if index == self.currentIndex():
                self.setCurrentIndex(min(selected, key=lambda i: abs(i - index)))
        else:
            self._select([*selected, index], anchor=index)
            self.setCurrentIndex(index)

    def _select_range(self, index: int) -> None:
        anchor = self._index_of(self._anchor) if self._anchor is not None else -1
        if anchor < 0:
            anchor = max(self.currentIndex(), 0)
        low, high = sorted((anchor, index))
        self._select(list(range(low, high + 1)))
        self.setCurrentIndex(index)

    def _on_current_changed(self, index: int) -> None:
        if index < 0:
            self._selected = []
            self._anchor = None
        elif index not in self.selected_indices():
            self._select([index], anchor=index)
        self.update()

    # -- Document tabs -------------------------------------------------------

    def is_document_tab(self, index: int) -> bool:
        """Whether tab ``index`` shows a document (and has the "..." menu)."""
        buttons = self._buttons_at(index)
        return isinstance(buttons, _TabButtons) and buttons.is_document

    def set_document_tab(self, index: int, is_document: bool) -> None:
        """Mark tab ``index`` as a document tab (with "..." menu) or not."""
        buttons = self._buttons_at(index)
        if not isinstance(buttons, _TabButtons):
            return
        buttons.is_document = is_document
        buttons.menu_button.setVisible(is_document)
        buttons.adjustSize()
        # Re-setting the text makes the bar lay out the tab's new width.
        self.setTabText(index, self.tabText(index))

    def merge_candidates(self, index: int) -> list[int]:
        """Indices of the document tabs tab ``index`` can be merged with."""
        return [
            i for i in range(self.count()) if i != index and self.is_document_tab(i)
        ]

    # -- Context menu ------------------------------------------------------

    def context_menu_for(self, index: int) -> TabContextMenu | None:
        """Build the menu for a right-click / "..." click on tab ``index``.

        A tab outside the selection becomes the only selected (and current)
        tab first; otherwise the menu applies to the whole selection. Tabs
        that don't show a document have no menu (``None``).
        """
        if index not in self.selected_indices():
            self.setCurrentIndex(index)
            self._select([index], anchor=index)
        if not self.is_document_tab(index):
            return None
        targets = list(self._selected)
        indices = self.selected_indices()
        documents = [b for b in targets if self.is_document_tab(self._index_of(b))]
        others = [self._buttons_at(i) for i in self.merge_candidates(index)]
        menu = TabContextMenu(
            [self.tabText(i) for i in indices],
            self,
            merge_candidates=[self.tabText(self._index_of(b)) for b in others],
            selection_mergeable=all(self.is_document_tab(i) for i in indices),
            document_count=len(documents),
        )
        menu.close_requested.connect(lambda: self._request_close(targets))
        menu.print_requested.connect(lambda: self._request_print(targets))
        menu.compress_requested.connect(lambda: self._request_compress(documents))
        menu.merge_with_requested.connect(
            lambda positions: self._request_merge(
                [targets[0], *(others[p] for p in positions)]
            )
        )
        menu.merge_all_requested.connect(
            lambda: self._request_merge(sorted(targets, key=self._index_of))
        )
        return menu

    def _show_context_menu(self, index: int, global_pos: QPoint) -> None:
        menu = self.context_menu_for(index)
        if menu is None:
            return
        menu.exec(global_pos)
        menu.deleteLater()

    def _request_close(self, targets: list[QWidget]) -> None:
        indices = sorted(i for i in (self._index_of(b) for b in targets) if i >= 0)
        if indices:
            self.close_requested.emit(indices)

    def _request_print(self, targets: list[QWidget]) -> None:
        indices = sorted(i for i in (self._index_of(b) for b in targets) if i >= 0)
        if indices:
            self.print_requested.emit(indices)

    def _request_compress(self, targets: list[QWidget]) -> None:
        indices = sorted(i for i in (self._index_of(b) for b in targets) if i >= 0)
        if indices:
            self.compress_requested.emit(indices)

    def _request_merge(self, targets: list[QWidget]) -> None:
        indices = [i for i in (self._index_of(b) for b in targets) if i >= 0]
        if len(indices) > 1:
            self.merge_requested.emit(indices)

    def _on_menu_button_clicked(self, buttons: _TabButtons) -> None:
        index = self._index_of(buttons)
        if index >= 0:
            button = buttons.menu_button
            self._show_context_menu(
                index, button.mapToGlobal(button.rect().bottomLeft())
            )

    # -- Helpers -----------------------------------------------------------

    def _buttons_at(self, index: int) -> QWidget:
        return self.tabButton(index, QTabBar.ButtonPosition.RightSide)

    def _index_of(self, buttons: QWidget | None) -> int:
        for index in range(self.count()):
            if self._buttons_at(index) is buttons:
                return index
        return -1

    # -- Qt overrides --------------------------------------------------------

    def tabInserted(self, index: int) -> None:
        super().tabInserted(index)
        buttons = _TabButtons(self)
        buttons.close_clicked.connect(lambda: self._request_close([buttons]))
        buttons.menu_clicked.connect(lambda: self._on_menu_button_clicked(buttons))
        self.setTabButton(index, QTabBar.ButtonPosition.LeftSide, buttons.close_button)
        self.setTabButton(index, QTabBar.ButtonPosition.RightSide, buttons)
        # The first tab becomes current before this hook runs, i.e. before it
        # had buttons to be selected by.
        if index == self.currentIndex() and index not in self.selected_indices():
            self._select([index], anchor=index)

    def tabRemoved(self, index: int) -> None:
        super().tabRemoved(index)
        self._selected = [b for b in self._selected if self._index_of(b) >= 0]
        self.update()

    def tabSizeHint(self, index: int) -> QSize:
        size = super().tabSizeHint(index)
        size.setWidth(min(size.width(), MAX_TAB_WIDTH))
        return size

    def mousePressEvent(self, event: QMouseEvent) -> None:
        index = self.tabAt(event.position().toPoint())
        if event.button() != Qt.MouseButton.LeftButton or index < 0:
            super().mousePressEvent(event)
            return

        modifiers = event.modifiers()
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            self._select_range(index)
            event.accept()
        elif modifiers & Qt.KeyboardModifier.ControlModifier:
            self._toggle(index)
            event.accept()
        else:
            # The base class makes the tab current and starts drag-to-reorder.
            super().mousePressEvent(event)
            self._select([index], anchor=index)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        index = self.tabAt(event.pos())
        global_pos = event.globalPos()
        if index < 0 and event.reason() == QContextMenuEvent.Reason.Keyboard:
            index = self.currentIndex()
            global_pos = self.mapToGlobal(self.tabRect(index).bottomLeft())
        if index < 0:
            super().contextMenuEvent(event)
            return
        event.accept()
        self._show_context_menu(index, global_pos)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        current = self.currentIndex()
        others = [index for index in self.selected_indices() if index != current]
        if not others:
            return
        # QSS can't style a custom per-tab state, so the selection tint is
        # painted over the tabs (the buttons, being child widgets, stay on top).
        tint = QColor(Colors.ACCENT_DEFAULT)
        tint.setAlphaF(_SELECTION_TINT_ALPHA)
        painter = QPainter(self)
        for index in others:
            painter.fillRect(self.tabRect(index), tint)
