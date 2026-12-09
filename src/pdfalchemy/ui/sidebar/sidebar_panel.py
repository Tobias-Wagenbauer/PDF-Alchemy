"""Right-hand sidebar panel.

Composes the sidebar sections into one column: page position and search for
a document tab (with the file details at the bottom), or the merge sections
for a merge tab.
New sections (e.g. page thumbnails, document outline) are added as their own
widgets in this package, without restructuring `MainWindow`'s layout — see
docs/ARCHITECTURE.md and docs/FEATURES.md.
"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QKeySequence, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pdfalchemy.paths import APP_ICON_PATH
from pdfalchemy.ui.sidebar.details_section import DetailRow, FileDetailsSection
from pdfalchemy.ui.sidebar.merge_sections import (
    DetailedMergeSection,
    MergeDocumentsSection,
    QuickMergeSection,
)
from pdfalchemy.ui.sidebar.page_nav_section import PageNavSection
from pdfalchemy.ui.sidebar.search_section import SearchSection

#: Fixed-ish default width; the panel remains user-resizable via the
#: QSplitter it's placed in (see ui/main_window.py).
DEFAULT_WIDTH = 240
MINIMUM_WIDTH = 180

_SECTION_SPACING = 20
#: The file details shrink (and scroll) to no less than this when the
#: window is too short to show them whole.
_DETAILS_MINIMUM_HEIGHT = 60


class _FitScrollArea(QScrollArea):
    """A scroll area as tall as its content when there's room, scrolling when not."""

    def __init__(self, widget: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.setWidgetResizable(True)
        self.setWidget(widget)
        self.viewport().setAutoFillBackground(False)
        widget.installEventFilter(self)

    def sizeHint(self) -> QSize:
        content = self.widget()
        height = -1
        # Wrapped text needs more height at the actual (narrow) width.
        if content.hasHeightForWidth() and self.width() > 0:
            height = content.heightForWidth(self.width() - 2 * self.frameWidth())
        if height < 0:
            height = content.sizeHint().height()
        return QSize(super().sizeHint().width(), height + 2 * self.frameWidth())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, min(self.sizeHint().height(), _DETAILS_MINIMUM_HEIGHT))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.updateGeometry()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # The content's height changes when a group is expanded or collapsed.
        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return super().eventFilter(watched, event)


class SidebarPanel(QWidget):
    """Displays document-level status info to the right of the PDF viewer."""

    #: Emitted when the user commits an edit to the current-page field
    #: (Enter pressed or focus lost) with the requested 1-based page number,
    #: already clamped to the valid page range.
    page_jump_requested = Signal(int)

    #: Emitted on every keystroke in the search field with its current text.
    search_query_changed = Signal(str)

    #: Emitted to request jumping to the next/previous search match.
    search_next_requested = Signal()
    search_prev_requested = Signal()

    #: Emitted with the merge's new column order (source indices, ``None``
    #: for the merged document) after the user moved a document.
    merge_documents_rearranged = Signal(list)

    #: Emitted with a merge source index and whether to show its column.
    merge_document_visibility_changed = Signal(int, bool)

    #: Emitted with the merge source indices whose pages to append, in order.
    merge_append_requested = Signal(list)

    #: Emitted with the merge source indices whose pages to interleave, in order.
    merge_interleave_requested = Signal(list)

    #: Emitted when the user clicks "Save merged document...".
    merge_save_requested = Signal()

    #: Emitted with the keys of the expanded file details groups after the
    #: user expanded or collapsed one.
    details_groups_changed = Signal(list)

    #: Emitted with the document's path when the user clicks its folder.
    reveal_file_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebarPanel")
        self.setMinimumWidth(MINIMUM_WIDTH)
        self.resize(DEFAULT_WIDTH, self.height())
        self._merge_mode = False
        self._has_details = False

        self._page_nav = PageNavSection(self)
        self._page_nav.page_jump_requested.connect(self.page_jump_requested)

        self._search = SearchSection(self)
        self._search.query_changed.connect(self.search_query_changed)
        self._search.next_requested.connect(self.search_next_requested)
        self._search.prev_requested.connect(self.search_prev_requested)

        # The document sections and the merge sections are swapped as a
        # whole, depending on what the current tab shows.
        self._document_sections = QWidget(self)
        document_layout = QVBoxLayout(self._document_sections)
        document_layout.setContentsMargins(0, 0, 0, 0)
        document_layout.setSpacing(4)
        document_layout.addWidget(self._page_nav)
        document_layout.addSpacing(_SECTION_SPACING)
        document_layout.addWidget(self._search)

        self._merge_sections = QWidget(self)
        self._merge_sections.setObjectName("mergeSidebarSections")
        self._merge_documents = MergeDocumentsSection(self._merge_sections)
        self._merge_documents.rows_changed.connect(self.merge_documents_rearranged)
        self._merge_documents.visibility_changed.connect(
            self.merge_document_visibility_changed
        )
        merge_layout = QVBoxLayout(self._merge_sections)
        merge_layout.setContentsMargins(0, 0, 0, 0)
        merge_layout.setSpacing(4)
        merge_layout.addWidget(self._merge_documents)
        merge_layout.addSpacing(_SECTION_SPACING)
        self._quick_merge = QuickMergeSection(self._merge_sections)
        self._quick_merge.append_requested.connect(self.merge_append_requested)
        self._quick_merge.interleave_requested.connect(self.merge_interleave_requested)
        merge_layout.addWidget(self._quick_merge)
        merge_layout.addSpacing(_SECTION_SPACING)
        merge_layout.addWidget(DetailedMergeSection(self._merge_sections))
        self._merge_sections.hide()

        logo_label = QLabel(self)
        logo_label.setObjectName("sidebarLogo")
        logo_label.setPixmap(
            QPixmap(str(APP_ICON_PATH)).scaled(
                64,
                64,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

        self._details = FileDetailsSection()
        self._details.expanded_groups_changed.connect(self.details_groups_changed)
        self._details.reveal_requested.connect(self.reveal_file_requested)
        self._details_area = _FitScrollArea(self._details, self)
        self._details_area.setObjectName("fileDetailsArea")
        self._details_area.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(4)
        layout.addWidget(self._document_sections)
        layout.addWidget(self._merge_sections)
        layout.addStretch(1)
        # Shown with the document sections, at the bottom of the panel.
        layout.addWidget(self._details_area)
        # Shown with the merge sections, at the bottom of the panel.
        self._merge_save_button = QPushButton("Save merged document...", self)
        self._merge_save_button.setObjectName("mergeSaveButton")
        self._merge_save_button.clicked.connect(self.merge_save_requested)
        self._merge_save_button.hide()
        self.set_merged_has_pages(False)
        layout.addWidget(self._merge_save_button)
        layout.addSpacing(_SECTION_SPACING)
        layout.addWidget(logo_label, alignment=Qt.AlignmentFlag.AlignHCenter)

    def show_merge_sections(self, merge: bool) -> None:
        """Show the merge sections (``True``) or the document sections."""
        self._merge_mode = merge
        self._document_sections.setVisible(not merge)
        self._merge_sections.setVisible(merge)
        self._merge_save_button.setVisible(merge)
        self._update_details_visibility()

    def set_file_details(self, rows: dict[str, list[DetailRow]]) -> None:
        """Show the current document's details (see ``details_section.detail_rows``)."""
        self._details.set_details(rows)
        self._has_details = True
        self._update_details_visibility()

    def clear_file_details(self) -> None:
        """Hide the file details (no document, or a merge tab)."""
        self._has_details = False
        self._update_details_visibility()

    def expanded_details_groups(self) -> list[str]:
        """Keys of the expanded file details groups."""
        return self._details.expanded_groups()

    def set_expanded_details_groups(self, keys: Iterable[str]) -> None:
        """Expand exactly the file details groups ``keys``."""
        self._details.set_expanded_groups(keys)

    def _update_details_visibility(self) -> None:
        self._details_area.setVisible(self._has_details and not self._merge_mode)

    def set_merge_documents(
        self,
        names: list[str],
        rows: list[int | None],
        visible: list[bool],
        capacity: int | None,
    ) -> None:
        """Show a merge's documents (see :meth:`MergeDocumentsSection.set_documents`)."""
        self._merge_documents.set_documents(names, rows, visible, capacity)

    def set_merged_has_pages(self, has_pages: bool) -> None:
        """Whether the merge can be saved and quick merges would replace pages."""
        self._quick_merge.set_merged_has_pages(has_pages)
        self._merge_save_button.setEnabled(has_pages)
        shortcut = QKeySequence(QKeySequence.StandardKey.Save).toString(
            QKeySequence.SequenceFormat.NativeText
        )
        self._merge_save_button.setToolTip(
            f"Save the merged document ({shortcut})"
            if has_pages
            else "Add pages to the merged document first"
        )

    def reset_quick_merge(self, names: list[str]) -> None:
        """List a merge's documents for quick merges (all checked); close the panel."""
        self._quick_merge.set_documents(names)

    def set_page_position(self, current_page: int, page_count: int) -> None:
        """Show the given 1-based current page out of ``page_count`` total."""
        self._page_nav.set_page_position(current_page, page_count)
        self._search.set_document_open(True)

    def clear(self) -> None:
        """Show the "no document open" placeholder state."""
        self._page_nav.clear()
        self._search.set_document_open(False)

    def focus_search(self) -> None:
        """Focus and select the search field's text (e.g. on Ctrl+F)."""
        self._search.focus_field()

    def set_search_text(self, text: str) -> None:
        """Show ``text`` in the search field without emitting :attr:`search_query_changed`."""
        self._search.set_text(text)

    def update_search_results(
        self, current_match: int, total_matches: int, searching: bool
    ) -> None:
        """Update the "x of y found" label and prev/next buttons' state."""
        self._search.update_results(current_match, total_matches, searching)
