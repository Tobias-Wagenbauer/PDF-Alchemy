"""Tabbed container: one tab per open document, or per merge in progress.

A tab shows either a :class:`PdfViewerWidget` (an open document) or a
:class:`MergeView`. Both offer the same "tab content" interface: ``title``,
``file_path``, ``is_modified``, ``can_save``, ``suggested_path``, ``save()``,
``save_copy()``, ``pdf_data()`` (for printing) and the
``document_state_changed`` signal.

Each viewer keeps its own scroll position, zoom and search. Only the current
viewer's signals are forwarded, and switching tabs re-emits the new tab's
state so listeners (the sidebar) can simply follow these signals. Once a
merge is saved, its tab turns into a viewer showing the saved file.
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

from pdfalchemy.core.merge import MergeSource
from pdfalchemy.ui.merge import MergeView
from pdfalchemy.ui.tabs.tab_bar import DocumentTabBar
from pdfalchemy.ui.viewer import PdfViewerWidget
from pdfalchemy.ui.viewer.empty_state import EmptyStateView

#: What a tab can show.
TabContent = PdfViewerWidget | MergeView

MERGE_TITLE = "Merging"


def _normalized(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


class DocumentTabWidget(QWidget):
    """Tab bar plus a stack of tab contents, or an empty state when nothing is open."""

    #: Emitted with the newly current tab content (:data:`TabContent`), or
    #: ``None`` once the last tab is closed.
    current_content_changed = Signal(object)

    #: The current viewer's ``page_position_changed`` (``(1, 0)`` if none).
    page_position_changed = Signal(int, int)

    #: The current viewer's ``search_results_changed``.
    search_results_changed = Signal(int, int, bool)

    #: The current tab's ``document_state_changed`` (unsaved changes, file
    #: path, or whether it can be saved).
    current_document_state_changed = Signal()

    #: Emitted with the (ascending) indices of the tabs the user asked to
    #: close. The tabs are not closed until :meth:`close_tabs` is called, so
    #: the owner can ask about unsaved changes first.
    close_requested = Signal(list)

    #: Emitted with the indices of the document tabs the user wants to merge
    #: (see :meth:`open_merge`), so the owner can report failures.
    merge_requested = Signal(list)

    #: Emitted with the (ascending) indices of the tabs the user wants to
    #: print, each as its own print job.
    print_requested = Signal(list)

    #: Emitted with the (ascending) indices of the document tabs the user
    #: wants to compress.
    compress_requested = Signal(list)

    #: The current merge tab's ``arrangement_changed``.
    merge_arrangement_changed = Signal()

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
        self._tab_bar.merge_requested.connect(self.merge_requested)
        self._tab_bar.print_requested.connect(self.print_requested)
        self._tab_bar.compress_requested.connect(self.compress_requested)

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
        """Number of tabs."""
        return self._tab_bar.count()

    def content_at(self, index: int) -> TabContent | None:
        """What tab ``index`` shows, or ``None`` for an invalid index."""
        if not 0 <= index < self._tab_bar.count():
            return None
        return self._tab_bar.tabData(index)

    def current_content(self) -> TabContent | None:
        """What the current tab shows, or ``None`` if there are no tabs."""
        return self.content_at(self._tab_bar.currentIndex())

    def contents(self) -> list[TabContent]:
        """What all tabs show, in tab order."""
        return [
            content
            for content in (self.content_at(i) for i in range(self._tab_bar.count()))
            if content is not None
        ]

    def viewer_at(self, index: int) -> PdfViewerWidget | None:
        """The viewer shown by tab ``index``, or ``None`` if it shows none."""
        content = self.content_at(index)
        return content if isinstance(content, PdfViewerWidget) else None

    def current_viewer(self) -> PdfViewerWidget | None:
        """The viewer of the current tab, or ``None`` if it shows no document."""
        return self.viewer_at(self._tab_bar.currentIndex())

    def viewers(self) -> list[PdfViewerWidget]:
        """The viewers of all document tabs, in tab order."""
        return [c for c in self.contents() if isinstance(c, PdfViewerWidget)]

    def index_of_content(self, content: TabContent) -> int:
        """Index of the tab showing ``content``, or -1 if it has no tab."""
        for index in range(self._tab_bar.count()):
            if self.content_at(index) is content:
                return index
        return -1

    def set_current_content(self, content: TabContent) -> None:
        """Make the tab showing ``content`` current (if it has one)."""
        index = self.index_of_content(content)
        if index >= 0:
            self._tab_bar.setCurrentIndex(index)

    def index_of_path(self, file_path: str) -> int:
        """Index of the tab showing ``file_path``, or -1 if it isn't open."""
        target = _normalized(file_path)
        for index in range(self._tab_bar.count()):
            content = self.content_at(index)
            if (
                content is not None
                and content.file_path
                and _normalized(content.file_path) == target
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
            index = self._add_tab(viewer, Path(file_path).name, file_path)
            error = viewer.load(file_path)
            if error != QPdfDocument.Error.None_:
                self._tab_bar.removeTab(index)
                self._stack.removeWidget(viewer)
                viewer.deleteLater()
        finally:
            self._suspend_sync = False

        if error == QPdfDocument.Error.None_:
            self._connect_viewer(viewer)
        self._sync_current()
        if error == QPdfDocument.Error.None_:
            # Ready for keyboard page navigation right away.
            viewer.setFocus()
        return error

    def open_merge(self, indices: list[int]) -> MergeView:
        """Open a merge tab for the documents of tabs ``indices`` (in that order).

        The merge works on a snapshot of the documents, including unsaved
        edits. Raises :class:`ValueError` if a tab shows no document, and
        ``pypdf`` errors if a document can't be read for merging.
        """
        viewers = [self.viewer_at(index) for index in indices]
        if any(viewer is None or viewer.pdf is None for viewer in viewers):
            raise ValueError("Only open documents can be merged.")
        sources = [
            MergeSource.from_bytes(viewer.title, viewer.pdf.data) for viewer in viewers
        ]
        view = MergeView(
            sources,
            self._next_merge_title(),
            self._stack,
            folder=os.path.dirname(viewers[0].file_path or "") or None,
        )
        self._stack.addWidget(view)
        self._suspend_sync = True
        try:
            index = self._add_tab(
                view,
                tab_title(view.title, view.is_modified),
                "Merging " + _join_names([source.name for source in sources]),
            )
            self._tab_bar.set_document_tab(index, False)
        finally:
            self._suspend_sync = False
        view.document_state_changed.connect(
            partial(self._on_document_state_changed, view)
        )
        view.saved.connect(partial(self._on_merge_saved, view))
        view.arrangement_changed.connect(partial(self._forward_arrangement, view))
        self._sync_current()
        view.setFocus()
        return view

    def close_tabs(self, indices: list[int]) -> None:
        """Close the tabs at ``indices`` (and their documents), unsaved or not."""
        valid = {index for index in indices if 0 <= index < self._tab_bar.count()}
        if not valid:
            return
        self._suspend_sync = True
        try:
            # Highest index first, so the remaining indices stay valid.
            for index in sorted(valid, reverse=True):
                content = self.content_at(index)
                self._tab_bar.removeTab(index)
                if content is not None:
                    self._stack.removeWidget(content)
                    content.deleteLater()
        finally:
            self._suspend_sync = False
        self._sync_current()

    def close_current(self) -> None:
        """Close the current tab, if any."""
        index = self._tab_bar.currentIndex()
        if index >= 0:
            self.close_tabs([index])

    def _add_tab(self, content: TabContent, text: str, tooltip: str) -> int:
        """Append a tab showing ``content`` and make it current; returns its index."""
        index = self._tab_bar.addTab(text)
        self._tab_bar.setTabData(index, content)
        self._tab_bar.setTabToolTip(index, tooltip)
        self._tab_bar.setCurrentIndex(index)
        self._tab_strip.setVisible(True)
        self._stack.setCurrentWidget(content)
        return index

    def _connect_viewer(self, viewer: PdfViewerWidget) -> None:
        viewer.page_position_changed.connect(
            partial(self._forward_page_position, viewer)
        )
        viewer.search_results_changed.connect(
            partial(self._forward_search_results, viewer)
        )
        viewer.document_state_changed.connect(
            partial(self._on_document_state_changed, viewer)
        )

    def _next_merge_title(self) -> str:
        """The next free merge title: "Merging", "Merging 2", "Merging 3", ..."""
        taken = {c.title for c in self.contents() if isinstance(c, MergeView)}
        title, number = MERGE_TITLE, 2
        while title in taken:
            title = f"{MERGE_TITLE} {number}"
            number += 1
        return title

    def _on_merge_saved(self, view: MergeView, file_path: str) -> None:
        """Replace the saved merge with a viewer showing the saved file."""
        index = self.index_of_content(view)
        if index < 0:
            return
        viewer = PdfViewerWidget(self._stack)
        self._stack.addWidget(viewer)
        current = self._stack.currentWidget()
        # Shown before loading, so the initial fit-to-page uses the real
        # viewport size rather than that of a not yet laid out widget.
        self._stack.setCurrentWidget(viewer)
        if viewer.load(file_path) != QPdfDocument.Error.None_:
            # Keep the (saved) merge view rather than losing the tab.
            self._stack.setCurrentWidget(current)
            self._stack.removeWidget(viewer)
            viewer.deleteLater()
            return
        self._connect_viewer(viewer)
        self._suspend_sync = True
        try:
            self._tab_bar.setTabData(index, viewer)
            self._tab_bar.set_document_tab(index, True)
            self._tab_bar.setTabText(index, viewer.title)
            self._tab_bar.setTabToolTip(index, file_path)
            self._stack.removeWidget(view)
            view.deleteLater()
        finally:
            self._suspend_sync = False
        self._sync_current()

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
        content = self.current_content()
        # Keyboard focus follows the switch if it was in the previous tab
        # (hiding it would otherwise push focus to the sidebar).
        focus = QApplication.focusWidget()
        focus_in_tab = focus is None or self._stack.isAncestorOf(focus)
        self._tab_strip.setVisible(self._tab_bar.count() > 0)
        self._stack.setCurrentWidget(
            content if content is not None else self._empty_state
        )
        if content is not None and focus_in_tab:
            content.setFocus()
        self.current_content_changed.emit(content)
        if isinstance(content, PdfViewerWidget):
            self.page_position_changed.emit(*content.page_position())
            self.search_results_changed.emit(*content.search_results)
        else:
            self.page_position_changed.emit(1, 0)
            self.search_results_changed.emit(0, 0, False)

    def _forward_page_position(
        self, viewer: PdfViewerWidget, current_page: int, page_count: int
    ) -> None:
        if viewer is self.current_content():
            self.page_position_changed.emit(current_page, page_count)

    def _forward_search_results(
        self,
        viewer: PdfViewerWidget,
        current_match: int,
        total_matches: int,
        searching: bool,
    ) -> None:
        if viewer is self.current_content():
            self.search_results_changed.emit(current_match, total_matches, searching)

    def _forward_arrangement(self, view: MergeView) -> None:
        if view is self.current_content():
            self.merge_arrangement_changed.emit()

    def _on_document_state_changed(self, content: TabContent) -> None:
        index = self.index_of_content(content)
        if index < 0:
            return
        self._tab_bar.setTabText(index, tab_title(content.title, content.is_modified))
        if isinstance(content, PdfViewerWidget):
            self._tab_bar.setTabToolTip(index, content.file_path or "")
        if content is self.current_content():
            self.current_document_state_changed.emit()


def tab_title(name: str, modified: bool) -> str:
    """``name``, prefixed with ``*`` when the document has unsaved changes."""
    return f"*{name}" if modified else name


def _join_names(names: list[str]) -> str:
    """``"a, b and c"``."""
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"
