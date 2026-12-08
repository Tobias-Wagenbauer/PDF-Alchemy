"""PDF page viewer widget, built on Qt's QPdfView/QPdfDocument.

Qt's `QtPdf` module is used directly here rather than through `core/`,
because `QPdfDocument` is Qt's combined document-model-and-renderer object —
wrapping it in a Qt-free abstraction would add no value at this layer. See
docs/ARCHITECTURE.md for the reasoning behind keeping `core/` Qt-free while
still allowing `ui/` to use Qt's PDF module for viewing.

The pages are rendered from the bytes of a :class:`core.document.PdfDocument`
(the editable, savable model) rather than from the file, so the file isn't
locked while it's open and edits show up without saving first.

This widget is a thin coordinator: zoom, search, page geometry, and the
highlight overlay each live in their own module of this package.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from pypdf import PdfWriter
from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QEvent,
    QIODevice,
    QObject,
    QPointF,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import QKeyEvent, QResizeEvent
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from pdfalchemy.core.document import PdfDocument
from pdfalchemy.ui.viewer.empty_state import EmptyStateView
from pdfalchemy.ui.viewer.overlays import SearchHighlightOverlay
from pdfalchemy.ui.viewer.page_layout import LayoutParams, PageLayout
from pdfalchemy.ui.viewer.search import SearchController
from pdfalchemy.ui.viewer.zoom import ZoomControl, ZoomController

_FLOAT_MARGIN = 12


class PdfViewerWidget(QWidget):
    """Displays a single PDF document using Qt's built-in PDF renderer."""

    #: Emitted whenever the current page or total page count changes.
    #: Args: ``current_page`` (1-based), ``page_count`` (0 when no document
    #: is open).
    page_position_changed = Signal(int, int)

    #: Emitted when the zoom factor changes (1.0 == 100%).
    zoom_changed = Signal(float)

    #: Emitted when the user clicks "Open PDF..." on the empty-state card.
    open_requested = Signal()

    #: Emitted when search results change.
    #: Args: ``current_match`` (1-based, 0 if none), ``total_matches``,
    #: ``searching`` (``True`` while more results may still arrive).
    search_results_changed = Signal(int, int, bool)

    #: Emitted when :attr:`is_modified` or :attr:`file_path` changed (an
    #: edit or a save).
    document_state_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pdfViewer")

        self._document = QPdfDocument(self)
        # Page geometry, rebuilt lazily. Qt's own "current page" is not
        # reliable when several pages are visible, so the page is derived
        # from this layout instead.
        self._page_layout = PageLayout()
        # Set while a programmatic jump is scrolling the view, and kept
        # afterwards until the user scrolls or zooms again: the last pages
        # may not be scrollable to the top when zoomed out, so the requested
        # page is reported instead of the one derived from the layout.
        self._jumping = False
        self._forced_page: int | None = None
        self._pdf: PdfDocument | None = None
        # QPdfDocument reads from this buffer, which must outlive the load.
        self._buffer: QBuffer | None = None
        # Set while an edited document is re-rendered, so the view keeps its
        # zoom instead of fitting the first page again.
        self._reloading = False
        # Kept so a tabbed UI can restore the sidebar when switching back.
        self._search_query = ""
        self._search_results: tuple[int, int, bool] = (0, 0, False)

        self._view = QPdfView(self)
        self._view.setDocument(self._document)
        self._view.setPageMode(QPdfView.PageMode.MultiPage)
        self._view.setZoomMode(QPdfView.ZoomMode.Custom)
        # Focusing the viewer focuses the page view, which handles the keys.
        self.setFocusProxy(self._view)

        self._zoom = ZoomController(self._view, self._document, self)
        self._search = SearchController(self._document, self)

        self._empty_state = EmptyStateView(self)
        self._empty_state.open_requested.connect(self.open_requested)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)
        layout.addWidget(self._empty_state)

        self._zoom_control = ZoomControl(self)
        self._zoom_control.zoom_in_requested.connect(self.zoom_in)
        self._zoom_control.zoom_out_requested.connect(self.zoom_out)
        self._zoom_control.reset_requested.connect(self.reset_zoom)
        self._zoom_control.fit_width_requested.connect(self.fit_page_width)
        self._zoom_control.fit_height_requested.connect(self.fit_page_height)
        self._zoom_control.set_zoom(self._zoom.zoom)
        self._zoom_control.hide()
        self._view.hide()

        self._search_overlay = SearchHighlightOverlay(
            self._view, self._search, self.page_layout, self
        )
        self._search_overlay.hide()
        # The overlay must track the viewport's real geometry: this widget's
        # own resizeEvent runs before the layout has resized the view.
        self._view.installEventFilter(self)
        self._view.viewport().installEventFilter(self)
        self._zoom.zoom_changed.connect(self._on_zoom_changed)
        self._search.results_changed.connect(self._on_search_results_changed)
        self._search.match_activated.connect(self._on_match_activated)
        self._search.highlights_changed.connect(self._search_overlay.update)
        self._search.active_changed.connect(self._search_overlay.setVisible)

        self._document.pageCountChanged.connect(self._on_page_count_changed)
        self._document.statusChanged.connect(self._on_status_changed)
        self._view.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        self._view.verticalScrollBar().rangeChanged.connect(self._position_zoom_control)
        self._view.horizontalScrollBar().valueChanged.connect(
            self._search_overlay.update
        )

    # -- Document ---------------------------------------------------------

    @property
    def document(self) -> QPdfDocument:
        """The underlying ``QPdfDocument`` backing this viewer."""
        return self._document

    @property
    def pdf(self) -> PdfDocument | None:
        """The editable document shown, or ``None`` if none is open."""
        return self._pdf

    @property
    def file_path(self) -> str | None:
        """Path of the open document, or ``None`` if none is open (or never saved)."""
        return self._pdf.file_path if self._pdf is not None else None

    @property
    def is_modified(self) -> bool:
        """Whether the open document has unsaved edits."""
        return self._pdf is not None and self._pdf.is_modified

    @property
    def title(self) -> str:
        """Name shown on the tab: the file name, or "Untitled"."""
        return Path(self.file_path).name if self.file_path else "Untitled"

    @property
    def can_save(self) -> bool:
        """Whether there is a document to save."""
        return self._pdf is not None

    @property
    def suggested_path(self) -> str:
        """Path the Save As dialog starts with: the document's own file."""
        return self.file_path or ""

    def load(self, file_path: str) -> QPdfDocument.Error:
        """Load a PDF file for viewing.

        Returns the resulting :class:`QPdfDocument.Error` (``None_`` on
        success) so the caller can report a failure to the user.
        """
        try:
            pdf = PdfDocument.open(file_path)
        except FileNotFoundError, IsADirectoryError:
            return QPdfDocument.Error.FileNotFound
        except OSError:
            return QPdfDocument.Error.Unknown

        self._show_data(pdf.data)
        error = self._document.error()
        self._pdf = pdf if error == QPdfDocument.Error.None_ else None
        return error

    def close_document(self) -> None:
        """Close the currently displayed document, clearing the view."""
        self._document.close()
        self._pdf = None
        self._buffer = None
        self._on_page_count_changed()

    def apply_edit(self, edit: Callable[[PdfWriter], None]) -> None:
        """Edit the document (see :meth:`PdfDocument.apply`) and show the result.

        The zoom and scroll position are kept. Exceptions from ``edit``
        propagate, leaving the document unchanged.
        """
        if self._pdf is None:
            return
        self._pdf.apply(edit)
        self._reload()
        self.document_state_changed.emit()

    def save(self, file_path: str | None = None) -> None:
        """Save the document to ``file_path`` (default: its own path).

        Raises :class:`OSError` on failure; see :meth:`PdfDocument.save`.
        """
        if self._pdf is None:
            return
        self._pdf.save(file_path)
        self.document_state_changed.emit()

    def save_copy(self, file_path: str) -> None:
        """Write the document to ``file_path``, keeping its own path and state.

        Raises :class:`OSError` on failure.
        """
        if self._pdf is not None:
            self._pdf.save_copy(file_path)

    def pdf_data(self) -> bytes:
        """The document as shown (with unsaved edits), as PDF bytes.

        Raises :class:`ValueError` if no document is open.
        """
        if self._pdf is None:
            raise ValueError("No document is open.")
        return self._pdf.data

    def _show_data(self, data: bytes) -> None:
        buffer = QBuffer(self)
        buffer.setData(QByteArray(data))
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        # Loading from an in-memory buffer completes synchronously.
        self._document.load(buffer)
        if self._buffer is not None:
            self._buffer.deleteLater()
        self._buffer = buffer

    def _reload(self) -> None:
        """Re-render the edited document, keeping the zoom, scroll and search."""
        if self._pdf is None:
            return
        h_bar = self._view.horizontalScrollBar()
        v_bar = self._view.verticalScrollBar()
        scroll = (h_bar.value(), v_bar.value())
        forced_page = self._forced_page
        query = self._search_query

        self._reloading = True
        try:
            self._show_data(self._pdf.data)
        finally:
            self._reloading = False
        self._view.setZoomFactor(self._zoom.total_scale)
        self._jumping = True
        try:
            h_bar.setValue(scroll[0])
            v_bar.setValue(scroll[1])
        finally:
            self._jumping = False
        if forced_page is not None and forced_page < self._document.pageCount():
            self._forced_page = forced_page
        self._emit_page_position()
        if query:
            self.set_search_query(query)

    # -- Navigation -------------------------------------------------------

    def jump_to_page(self, page_number: int) -> None:
        """Scroll the view to the start (top-left) of the given page.

        ``page_number`` is 1-based and clamped to the valid page range. Does
        nothing if no document is open.
        """
        page_count = self._document.pageCount()
        if page_count <= 0:
            return

        page_index = max(0, min(page_number - 1, page_count - 1))
        self._jump_to(page_index, QPointF(0, 0))

    def next_page(self) -> None:
        """Jump to the start of the page after the current one (stops at the last)."""
        current_page, page_count = self.page_position()
        if current_page < page_count:
            self.jump_to_page(current_page + 1)

    def previous_page(self) -> None:
        """Jump to the start of the page before the current one (stops at the first)."""
        current_page, page_count = self.page_position()
        if page_count > 0 and current_page > 1:
            self.jump_to_page(current_page - 1)

    def _jump_to(self, page_index: int, location: QPointF) -> None:
        self._jumping = True
        try:
            self._view.pageNavigator().jump(page_index, location)
        finally:
            self._jumping = False
        self._forced_page = page_index
        self._emit_page_position()

    def _reveal_rect(self, page_index: int, rect: QRectF) -> None:
        """Scroll so ``rect`` (page points) is in the central zone of the viewport.

        ``QPdfPageNavigator.jump`` ignores the target location in multi-page
        mode (it only goes to the page top), so a match low on a zoomed page
        would stay out of view; the scrollbars are set directly instead.
        """
        h_bar = self._view.horizontalScrollBar()
        v_bar = self._view.verticalScrollBar()
        viewport = self._view.viewport()
        target_x, target_y = self.page_layout().scroll_to_reveal(
            page_index,
            (rect.x(), rect.y(), rect.width(), rect.height()),
            (h_bar.value(), v_bar.value()),
            (viewport.width(), viewport.height()),
        )
        self._jumping = True
        try:
            h_bar.setValue(target_x)
            v_bar.setValue(target_y)
        finally:
            self._jumping = False
        self._forced_page = page_index
        self._emit_page_position()

    # -- Zoom -------------------------------------------------------------

    @property
    def zoom_factor(self) -> float:
        """Current zoom factor (1.0 == 100%)."""
        return self._zoom.zoom

    def set_zoom_factor(self, factor: float, anchor: QPointF | None = None) -> None:
        """Zoom to ``factor`` (clamped), keeping the viewport point ``anchor`` fixed.

        ``anchor`` defaults to the centre of the viewport.
        """
        self._zoom.set_zoom_factor(factor, anchor)

    def zoom_in(self) -> None:
        """Zoom to the next fixed step above the current zoom."""
        self._zoom.zoom_in()

    def zoom_out(self) -> None:
        """Zoom to the next fixed step below the current zoom."""
        self._zoom.zoom_out()

    def reset_zoom(self) -> None:
        """Return to 100%."""
        self._zoom.reset_zoom()

    def fit_page_width(self) -> None:
        """Zoom so the current page fills the viewport width."""
        if self._document.pageCount() > 0:
            page_index = self.page_position()[0] - 1
            self._zoom.fit_width(page_index)
            self._center_page(page_index, vertical=False)

    def fit_page_height(self) -> None:
        """Zoom so the current page fits the viewport height, and scroll to it."""
        if self._document.pageCount() > 0:
            page_index = self.page_position()[0] - 1
            self._zoom.fit_height(page_index)
            self._center_page(page_index, vertical=True)

    def _center_page(self, page_index: int, vertical: bool) -> None:
        """Centre the page in the viewport horizontally (and vertically if asked).

        Pages narrower than the widest one sit centred in a wider column, so
        after fitting them the view must scroll sideways to show them.
        """
        page = self._document.pagePointSize(page_index)
        x, y, width, height = self.page_layout().page_rect_to_content(
            page_index, 0, 0, page.width(), page.height()
        )
        viewport = self._view.viewport()
        self._jumping = True
        try:
            self._view.horizontalScrollBar().setValue(
                round(x - (viewport.width() - width) / 2)
            )
            if vertical:
                self._view.verticalScrollBar().setValue(
                    round(y - (viewport.height() - height) / 2)
                )
        finally:
            self._jumping = False
        self._forced_page = page_index
        self._emit_page_position()

    def _on_zoom_changed(self, factor: float) -> None:
        self._forced_page = None
        self._zoom_control.set_zoom(factor)
        self.zoom_changed.emit(factor)
        self._emit_page_position()
        self._search_overlay.update()

    # -- Search -----------------------------------------------------------

    @property
    def search_query(self) -> str:
        """The text last passed to :meth:`set_search_query` (empty once cleared)."""
        return self._search_query

    @property
    def search_results(self) -> tuple[int, int, bool]:
        """The latest ``search_results_changed`` arguments."""
        return self._search_results

    def set_search_query(self, text: str) -> None:
        """Queue a debounced search for ``text`` (see :class:`SearchController`)."""
        self._search_query = text
        self._search.set_query(text)

    def clear_search(self) -> None:
        """Stop/clear any search and remove its highlights immediately."""
        self._search_query = ""
        self._search.clear()

    def _on_search_results_changed(
        self, current_match: int, total_matches: int, searching: bool
    ) -> None:
        self._search_results = (current_match, total_matches, searching)
        self.search_results_changed.emit(current_match, total_matches, searching)

    def search_next(self) -> None:
        """Jump to the next match, wrapping around after the last one."""
        self._search.next()

    def search_prev(self) -> None:
        """Jump to the previous match, wrapping around before the first one."""
        self._search.previous()

    def _on_match_activated(self, page_index: int, rect: QRectF) -> None:
        self._reveal_rect(page_index, rect)

    # -- Page geometry ----------------------------------------------------

    def page_layout(self) -> PageLayout:
        """The page geometry for the current zoom and viewport, rebuilt if stale."""
        margins = self._view.documentMargins()
        params = LayoutParams(
            dpi_x=self.logicalDpiX(),
            dpi_y=self.logicalDpiY(),
            scale=self._zoom.total_scale,
            margin_left=margins.left(),
            margin_right=margins.right(),
            margin_top=margins.top(),
            page_spacing=self._view.pageSpacing(),
            viewport_width=self._view.viewport().width(),
        )
        if not self._page_layout.matches(params):
            sizes = [
                (size.width(), size.height())
                for size in (
                    self._document.pagePointSize(index)
                    for index in range(self._document.pageCount())
                )
            ]
            self._page_layout.rebuild(sizes, params)
        return self._page_layout

    def page_position(self) -> tuple[int, int]:
        """The current 1-based page and the page count (``(1, 0)`` without a document)."""
        page_count = self._document.pageCount()
        if page_count <= 0:
            return 1, 0

        if self._forced_page is not None:
            page_index = self._forced_page
        else:
            scroll_bar = self._view.verticalScrollBar()
            page_index = self.page_layout().visible_page_index(
                scroll_bar.value(), self._view.viewport().height(), scroll_bar.maximum()
            )
        return page_index + 1, page_count

    def _emit_page_position(self, *_args: object) -> None:
        self.page_position_changed.emit(*self.page_position())

    # -- Qt event handlers & state changes --------------------------------

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_zoom_control()
        self._position_search_overlay()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            self._position_search_overlay()
        elif (
            watched is self._view
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right)
        ):
            # Left/Right change pages instead of scrolling sideways.
            if event.key() == Qt.Key.Key_Right:
                self.next_page()
            else:
                self.previous_page()
            return True
        return super().eventFilter(watched, event)

    def _position_zoom_control(self, *_args: object) -> None:
        control = self._zoom_control
        control.adjustSize()
        viewport_right = self._view.viewport().geometry().right()
        control.move(viewport_right - control.width() - _FLOAT_MARGIN, _FLOAT_MARGIN)
        control.raise_()

    def _position_search_overlay(self) -> None:
        viewport_rect = self._view.viewport().geometry()
        top_left = self._view.mapTo(self, viewport_rect.topLeft())
        self._search_overlay.setGeometry(
            top_left.x(), top_left.y(), viewport_rect.width(), viewport_rect.height()
        )
        self._search_overlay.raise_()

    def _on_status_changed(self, status: QPdfDocument.Status) -> None:
        # A new document was just loaded or the previous one closed — any
        # search results/highlights refer to content that's gone now.
        self.clear_search()
        self._on_page_count_changed()
        if status == QPdfDocument.Status.Ready:
            # The page view was hidden until now; lay it out at its real size
            # first, or the fit would use a stale viewport height.
            self.layout().activate()
            if not self._reloading:
                self._zoom.fit_to_page()

    def _on_page_count_changed(self, *_args: object) -> None:
        has_document = self._document.pageCount() > 0

        self._page_layout.invalidate()
        self._forced_page = None
        self._zoom_control.setVisible(has_document)
        self._view.setVisible(has_document)
        self._empty_state.setVisible(not has_document)
        if not has_document:
            # QPdfView doesn't recompute its (now empty) scroll range on its
            # own when the document is closed, leaving the previous page's
            # scrollbar and rendering stuck on screen; toggling the zoom
            # mode forces it to re-layout against the empty document.
            self._view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self._view.setZoomMode(QPdfView.ZoomMode.Custom)
        self._position_zoom_control()
        self._position_search_overlay()
        self._emit_page_position()

    def _on_scrolled(self, _value: int) -> None:
        if not self._jumping:
            self._forced_page = None
        self._emit_page_position()
        self._search_overlay.update()
