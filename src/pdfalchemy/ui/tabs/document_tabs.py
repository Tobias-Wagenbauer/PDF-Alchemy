"""Tabbed container holding one PDF viewer per open document.

Each tab owns its own :class:`PdfViewerWidget`, so scroll position, zoom and
search are kept per document. Only the current viewer's signals are
forwarded, and switching tabs re-emits the new viewer's state so listeners
(the sidebar) can simply follow these signals.
"""

from __future__ import annotations

import os
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from pdfalchemy.ui.tabs.tab_bar import DocumentTabBar
from pdfalchemy.ui.viewer import PdfViewerWidget
from pdfalchemy.ui.viewer.empty_state import EmptyStateView


def _normalized(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


class DocumentTabWidget(QWidget):
    """Tab bar plus a stack of viewers, or an empty state when nothing is open."""

    #: Emitted with the newly current :class:`PdfViewerWidget`, or ``None``
    #: once the last tab is closed.
    current_viewer_changed = Signal(object)

    #: The current viewer's ``page_position_changed`` (``(1, 0)`` if none).
    page_position_changed = Signal(int, int)

    #: The current viewer's ``search_results_changed``.
    search_results_changed = Signal(int, int, bool)

    #: The current viewer's ``document_state_changed`` (unsaved changes or
    #: file path).
    current_document_state_changed = Signal()

    #: Emitted with the (ascending) indices of the tabs the user asked to
    #: close. The tabs are not closed until :meth:`close_tabs` is called, so
    #: the owner can ask about unsaved changes first.
    close_requested = Signal(list)

    #: Emitted when the user clicks "Open PDF..." on the empty-state card.
    open_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("documentTabs")
        # Set while tabs are added/removed in bulk, so listeners only see
        # the final current tab instead of every intermediate one.
        self._suspend_sync = False

        self._tab_bar = DocumentTabBar(self)
        self._tab_bar.currentChanged.connect(self._on_current_changed)
        self._tab_bar.close_requested.connect(self.close_requested)

        self._tab_strip = QWidget(self)
        self._tab_strip.setObjectName("documentTabStrip")
        self._tab_strip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        strip_layout = QHBoxLayout(self._tab_strip)
        strip_layout.setContentsMargins(0, 0, 0, 0)
        strip_layout.setSpacing(0)
        strip_layout.addWidget(self._tab_bar)
        strip_layout.addStretch(1)

        self._empty_state = EmptyStateView(self)
        self._empty_state.open_requested.connect(self.open_requested)
        self._stack = QStackedWidget(self)
        self._stack.addWidget(self._empty_state)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._tab_strip)
        layout.addWidget(self._stack, 1)

        self._sync_current()

    # -- Queries -----------------------------------------------------------

    @property
    def tab_bar(self) -> DocumentTabBar:
        """The tab bar listing the open documents."""
        return self._tab_bar

    def count(self) -> int:
        """Number of open documents (tabs)."""
        return self._tab_bar.count()

    def viewer_at(self, index: int) -> PdfViewerWidget | None:
        """The viewer shown by tab ``index``, or ``None`` for an invalid index."""
        if not 0 <= index < self._tab_bar.count():
            return None
        return self._tab_bar.tabData(index)

    def current_viewer(self) -> PdfViewerWidget | None:
        """The viewer of the current tab, or ``None`` if no document is open."""
        return self.viewer_at(self._tab_bar.currentIndex())

    def viewers(self) -> list[PdfViewerWidget]:
        """The viewers of all tabs, in tab order."""
        return [
            viewer
            for viewer in (self.viewer_at(i) for i in range(self._tab_bar.count()))
            if viewer is not None
        ]

    def index_of_viewer(self, viewer: PdfViewerWidget) -> int:
        """Index of the tab showing ``viewer``, or -1 if it has no tab."""
        for index in range(self._tab_bar.count()):
            if self.viewer_at(index) is viewer:
                return index
        return -1

    def set_current_viewer(self, viewer: PdfViewerWidget) -> None:
        """Make the tab showing ``viewer`` current (if it has one)."""
        index = self.index_of_viewer(viewer)
        if index >= 0:
            self._tab_bar.setCurrentIndex(index)

    def index_of_path(self, file_path: str) -> int:
        """Index of the tab showing ``file_path``, or -1 if it isn't open."""
        target = _normalized(file_path)
        for index in range(self._tab_bar.count()):
            viewer = self.viewer_at(index)
            if (
                viewer is not None
                and viewer.file_path
                and _normalized(viewer.file_path) == target
            ):
                return index
        return -1

    # -- Opening & closing ---------------------------------------------------

    def open_file(self, file_path: str) -> QPdfDocument.Error:
        """Open ``file_path`` in a new tab and make it current.

        If the file is already open, its tab is made current instead.
        Returns the load error (``None_`` on success); no tab is added on
        failure.
        """
        existing = self.index_of_path(file_path)
        if existing >= 0:
            self._tab_bar.setCurrentIndex(existing)
            return QPdfDocument.Error.None_

        viewer = PdfViewerWidget(self._stack)
        self._stack.addWidget(viewer)
        self._suspend_sync = True
        try:
            # The tab is added (and the strip shown) before loading, so the
            # viewer is laid out at its final size and the initial
            # fit-to-page uses the real viewport size.
            index = self._tab_bar.addTab(Path(file_path).name)
            self._tab_bar.setTabData(index, viewer)
            self._tab_bar.setTabToolTip(index, file_path)
            self._tab_bar.setCurrentIndex(index)
            self._tab_strip.setVisible(True)
            self._stack.setCurrentWidget(viewer)
            error = viewer.load(file_path)
            if error != QPdfDocument.Error.None_:
                self._tab_bar.removeTab(index)
                self._stack.removeWidget(viewer)
                viewer.deleteLater()
        finally:
            self._suspend_sync = False

        if error == QPdfDocument.Error.None_:
            viewer.page_position_changed.connect(
                partial(self._forward_page_position, viewer)
            )
            viewer.search_results_changed.connect(
                partial(self._forward_search_results, viewer)
            )
            viewer.document_state_changed.connect(
                partial(self._on_document_state_changed, viewer)
            )
        self._sync_current()
        if error == QPdfDocument.Error.None_:
            # Ready for keyboard page navigation right away.
            viewer.setFocus()
        return error

    def close_tabs(self, indices: list[int]) -> None:
        """Close the tabs at ``indices`` (and their documents), unsaved or not."""
        valid = {index for index in indices if 0 <= index < self._tab_bar.count()}
        if not valid:
            return
        self._suspend_sync = True
        try:
            # Highest index first, so the remaining indices stay valid.
            for index in sorted(valid, reverse=True):
                viewer = self.viewer_at(index)
                self._tab_bar.removeTab(index)
                if viewer is not None:
                    self._stack.removeWidget(viewer)
                    viewer.deleteLater()
        finally:
            self._suspend_sync = False
        self._sync_current()

    def close_current(self) -> None:
        """Close the current tab, if any."""
        index = self._tab_bar.currentIndex()
        if index >= 0:
            self.close_tabs([index])

    # -- Navigation ----------------------------------------------------------

    def next_tab(self) -> None:
        """Make the tab to the right current, wrapping around after the last."""
        self._step(1)

    def previous_tab(self) -> None:
        """Make the tab to the left current, wrapping around before the first."""
        self._step(-1)

    def _step(self, direction: int) -> None:
        count = self._tab_bar.count()
        if count > 1:
            self._tab_bar.setCurrentIndex(
                (self._tab_bar.currentIndex() + direction) % count
            )

    # -- Internal ------------------------------------------------------------

    def _on_current_changed(self, _index: int) -> None:
        if not self._suspend_sync:
            self._sync_current()

    def _sync_current(self) -> None:
        viewer = self.current_viewer()
        # Keyboard focus follows the switch if it was in the previous page
        # view (hiding it would otherwise push focus to the sidebar).
        focus = QApplication.focusWidget()
        focus_in_viewer = focus is None or self._stack.isAncestorOf(focus)
        self._tab_strip.setVisible(self._tab_bar.count() > 0)
        self._stack.setCurrentWidget(
            viewer if viewer is not None else self._empty_state
        )
        if viewer is not None and focus_in_viewer:
            viewer.setFocus()
        self.current_viewer_changed.emit(viewer)
        if viewer is None:
            self.page_position_changed.emit(1, 0)
            self.search_results_changed.emit(0, 0, False)
        else:
            self.page_position_changed.emit(*viewer.page_position())
            self.search_results_changed.emit(*viewer.search_results)

    def _forward_page_position(
        self, viewer: PdfViewerWidget, current_page: int, page_count: int
    ) -> None:
        if viewer is self.current_viewer():
            self.page_position_changed.emit(current_page, page_count)

    def _forward_search_results(
        self,
        viewer: PdfViewerWidget,
        current_match: int,
        total_matches: int,
        searching: bool,
    ) -> None:
        if viewer is self.current_viewer():
            self.search_results_changed.emit(current_match, total_matches, searching)

    def _on_document_state_changed(self, viewer: PdfViewerWidget) -> None:
        index = self.index_of_viewer(viewer)
        if index < 0:
            return
        file_path = viewer.file_path
        name = Path(file_path).name if file_path else "Untitled"
        self._tab_bar.setTabText(index, tab_title(name, viewer.is_modified))
        self._tab_bar.setTabToolTip(index, file_path or "")
        if viewer is self.current_viewer():
            self.current_document_state_changed.emit()


def tab_title(name: str, modified: bool) -> str:
    """``name``, prefixed with ``*`` when the document has unsaved changes."""
    return f"*{name}" if modified else name
