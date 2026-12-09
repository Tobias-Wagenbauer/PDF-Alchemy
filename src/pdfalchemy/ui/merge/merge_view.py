"""The merge tab: source documents on the sides, the merged document in the centre.

Each source document gets a column listing its pages, small enough for about
three pages per column height. The columns are arranged left and right of
the (larger) merged document as set in the sidebar (see
:class:`SourceArrangement`); only as many as fit next to the merged
document's full width are shown. Pages are dragged into drop zones in the
centre column, or double-clicked to add them at the end. Several pages of
one source can be selected (Ctrl/Shift+click) and dragged in together, in
page order. A page in the
merged document leaves a short outline in its source column; removing it
(its "x" button) puts it back there.

Every change goes through :class:`core.merge.MergeModel`; the widgets are
then synced to it, reusing existing page widgets so scroll positions stay.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from functools import partial
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QDrag,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPixmap,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdfalchemy.core.document import write_file_atomically
from pdfalchemy.core.merge import A4_SIZE, MergeEntry, MergeModel, MergeSource
from pdfalchemy.ui.icons import ICON_SIZE, more_icon
from pdfalchemy.ui.merge.arrangement import SourceArrangement
from pdfalchemy.ui.merge.drag import PageDrag
from pdfalchemy.ui.merge.page_renderer import PageRenderer
from pdfalchemy.ui.merge.page_widgets import DropZone, MergedPageCard, SourcePageSlot
from pdfalchemy.ui.theme import Colors

#: Source pages (portrait) visible per column height.
PAGES_PER_SIDE_VIEW = 2.5
#: How much larger the merged document's pages are than the source pages.
CENTER_SCALE = 1.5
#: Height (px) of the drop zones between pages of the merged document.
DROP_ZONE_HEIGHT = 48

APPEND_TOP_TEXT = "Append remaining pages to top"
APPEND_BOTTOM_TEXT = "Append remaining pages to bottom"
#: File name (without ".pdf") suggested when saving a merge.
MERGED_FILE_STEM = "Merged"

_PORTRAIT_RATIO = A4_SIZE[0] / A4_SIZE[1]
_COLUMN_MARGIN = 12
_ITEM_SPACING = 12
_SCROLLBAR_WIDTH = 10
#: Width (px) the merged document's column needs besides its pages.
CENTER_MARGINS = 2 * _COLUMN_MARGIN + _SCROLLBAR_WIDTH
_MIN_PAGE_HEIGHT = 60
_HEADER_BUTTON_SIZE = 20
_DRAG_IMAGE_SIZE = 120
# Dragging several pages shows a second page this far (px) behind the first
# and a badge (this diameter, px) with the number of pages.
_DRAG_STACK_OFFSET = 6
_DRAG_BADGE_SIZE = 24
# While dragging, the merged document scrolls when the cursor is this close
# (px) to its top/bottom edge, by up to _AUTOSCROLL_STEP px per tick.
_AUTOSCROLL_MARGIN = 48
_AUTOSCROLL_STEP = 24
_AUTOSCROLL_INTERVAL_MS = 30


def fit_size(page_size: tuple[float, float], box_width: int, box_height: int) -> QSize:
    """The largest size with ``page_size``'s aspect ratio fitting the box."""
    width, height = page_size
    scale = min(box_width / width, box_height / height)
    return QSize(max(1, round(width * scale)), max(1, round(height * scale)))


def _stacked_drag_image(image: QPixmap, count: int) -> QPixmap:
    """``image`` in front of another page, with a badge showing ``count``."""
    ratio = image.devicePixelRatio()
    page = QRectF(QPointF(0, 0), image.deviceIndependentSize())
    text = str(count)
    font = QApplication.font()
    font.setBold(True)
    badge_width = max(_DRAG_BADGE_SIZE, QFontMetrics(font).horizontalAdvance(text) + 12)
    radius = _DRAG_BADGE_SIZE / 2
    page.translate(0, radius)
    width = page.width() + max(_DRAG_STACK_OFFSET, badge_width / 2)
    height = page.bottom() + _DRAG_STACK_OFFSET

    result = QPixmap(round(width * ratio), round(height * ratio))
    result.setDevicePixelRatio(ratio)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor(Colors.BORDER))
    painter.setBrush(QColor("white"))
    painter.drawRect(page.translated(_DRAG_STACK_OFFSET, _DRAG_STACK_OFFSET))
    painter.drawPixmap(page.topLeft(), image)
    badge = QRectF(page.right() - badge_width / 2, 0, badge_width, _DRAG_BADGE_SIZE)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(Colors.ACCENT_DEFAULT))
    painter.drawRoundedRect(badge, radius, radius)
    painter.setFont(font)
    painter.setPen(QColor(Colors.TEXT_PRIMARY))
    painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return result


class _ElidedLabel(QLabel):
    """A label showing as much of its text as fits, elided in the middle."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._full_text = text
        self.setToolTip(text)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.setText(
            self.fontMetrics().elidedText(
                self._full_text,
                Qt.TextElideMode.ElideMiddle,
                self.contentsRect().width(),
            )
        )


class _Column(QWidget):
    """A heading over a vertically scrolling list."""

    def __init__(self, title: str, object_name: str, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self.header_row = QWidget(self)
        self.header_row.setObjectName("mergeColumnHeaderRow")
        self.header_row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._header = _ElidedLabel(title, self.header_row)
        self._header.setObjectName("mergeColumnHeader")
        self.header_layout = QHBoxLayout(self.header_row)
        self.header_layout.setContentsMargins(0, 0, 4, 0)
        self.header_layout.setSpacing(0)
        self.header_layout.addWidget(self._header, 1)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("mergeScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.content = QWidget()
        self.content.setObjectName("mergeScrollContent")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(
            _COLUMN_MARGIN, _COLUMN_MARGIN, _COLUMN_MARGIN, _COLUMN_MARGIN
        )
        self.content_layout.setSpacing(_ITEM_SPACING)
        self.scroll_area.setWidget(self.content)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header_row)
        layout.addWidget(self.scroll_area, 1)

    def header_height(self) -> int:
        self.header_row.ensurePolished()
        self._header.ensurePolished()
        return self.header_row.sizeHint().height()


class SourceColumn(_Column):
    """The pages of one source document, headed by its name and a "..." menu.

    Unused pages can be selected: a click selects just that page, Ctrl+click
    adds or removes one, Shift+click selects the unused pages from the last
    clicked one (the anchor) to this one; clicking next to the pages clears
    the selection. Dragging a selected page drags the whole selection.

    The menu places the pages not used yet at the top or bottom of the
    merged document.
    """

    #: Emitted with the 0-based page the user started dragging and the pages
    #: to drag (the selection, in page order, if that page is selected).
    drag_requested = Signal(int, object)
    #: Emitted with the 0-based page the user double-clicked.
    append_requested = Signal(int)
    #: Emitted with ``True`` (top) / ``False`` (bottom) to place the pages
    #: not used yet there.
    append_remaining_requested = Signal(bool)
    #: Emitted when the selected pages changed.
    selection_changed = Signal()

    def __init__(
        self,
        renderer: PageRenderer,
        source_index: int,
        source: MergeSource,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(source.name, "mergeSourceColumn", parent)
        self._source = source
        self._slots: list[SourcePageSlot] = []
        self._selected: set[int] = set()
        self._anchor: int | None = None
        # A click on a selected page that only takes effect on release, so
        # the page can still be dragged with the rest of the selection:
        # (page, True) removes it from the selection, (page, False) makes it
        # the only selected page.
        self._pending_click: tuple[int, bool] | None = None
        for page in range(source.page_count):
            slot = SourcePageSlot(renderer, source_index, page, self.content)
            slot.page_view.pressed.connect(partial(self._on_pressed, page))
            slot.page_view.clicked.connect(partial(self._on_clicked, page))
            slot.page_view.drag_requested.connect(partial(self._on_drag, page))
            slot.page_view.double_clicked.connect(
                partial(self.append_requested.emit, page)
            )
            self.content_layout.addWidget(slot)
            self._slots.append(slot)
        self.content_layout.addStretch(1)
        self.content.installEventFilter(self)

        self.menu = QMenu(self)
        self.menu.setObjectName("mergeColumnMenu")
        self.append_top_action = self.menu.addAction(APPEND_TOP_TEXT)
        self.append_top_action.triggered.connect(
            lambda: self.append_remaining_requested.emit(True)
        )
        self.append_bottom_action = self.menu.addAction(APPEND_BOTTOM_TEXT)
        self.append_bottom_action.triggered.connect(
            lambda: self.append_remaining_requested.emit(False)
        )
        self.menu_button = QToolButton(self.header_row)
        self.menu_button.setObjectName("mergeColumnMenuButton")
        self.menu_button.setIcon(more_icon())
        self.menu_button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        self.menu_button.setFixedSize(_HEADER_BUTTON_SIZE, _HEADER_BUTTON_SIZE)
        self.menu_button.setAutoRaise(True)
        self.menu_button.setToolTip("More actions")
        self.menu_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_button.setMenu(self.menu)
        self.header_layout.addWidget(self.menu_button)
        self.update_menu()

    def slot(self, page: int) -> SourcePageSlot:
        return self._slots[page]

    def update_menu(self) -> None:
        """Enable the append entries only while there are unused pages."""
        remaining = any(not slot.is_used for slot in self._slots)
        self.append_top_action.setEnabled(remaining)
        self.append_bottom_action.setEnabled(remaining)

    def number_height(self) -> int:
        """Height (px) a page's number adds below it."""
        if not self._slots:
            return 0
        label = self._slots[0].findChild(QLabel, "mergePageNumber")
        label.ensurePolished()
        return label.sizeHint().height() + self._slots[0].layout().spacing()

    def set_page_box(self, width: int, height: int) -> None:
        """Fit every page into ``width`` x ``height`` px."""
        for page, slot in enumerate(self._slots):
            slot.set_sizes(
                fit_size(self._source.page_sizes[page], width, height), width
            )

    def set_used(self, used: Sequence[bool]) -> None:
        for slot, is_used in zip(self._slots, used, strict=True):
            slot.set_used(is_used)
        self.update_menu()
        unused = {page for page in self._selected if not used[page]}
        if unused != self._selected:
            self.set_selection(unused)

    # -- Selection -------------------------------------------------------------

    def selected_pages(self) -> list[int]:
        """The selected pages, in page order."""
        return sorted(self._selected)

    def set_selection(self, pages: Iterable[int], anchor: int | None = None) -> None:
        """Select the unused ones of ``pages`` (and set the anchor, if given)."""
        selected = {page for page in pages if not self._slots[page].is_used}
        if anchor is not None:
            self._anchor = anchor
        if selected == self._selected:
            return
        self._selected = selected
        for page, slot in enumerate(self._slots):
            slot.set_selected(page in selected)
        self.selection_changed.emit()

    def clear_selection(self) -> None:
        self._pending_click = None
        self.set_selection(())

    def _on_pressed(self, page: int, modifiers: Qt.KeyboardModifier) -> None:
        self._pending_click = None
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            if self._anchor is None:
                self._anchor = page
            low, high = sorted((self._anchor, page))
            self.set_selection(range(low, high + 1))
        elif page not in self._selected:
            if modifiers & Qt.KeyboardModifier.ControlModifier:
                self.set_selection([*self._selected, page], anchor=page)
            else:
                self.set_selection([page], anchor=page)
        else:
            toggle = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
            self._pending_click = (page, toggle)

    def _on_clicked(self, page: int, _modifiers: Qt.KeyboardModifier) -> None:
        pending, self._pending_click = self._pending_click, None
        if pending is None or pending[0] != page:
            return
        if pending[1]:
            self.set_selection(self._selected - {page}, anchor=page)
        else:
            self.set_selection([page], anchor=page)

    def _on_drag(self, page: int) -> None:
        self._pending_click = None
        pages = self.selected_pages() if page in self._selected else [page]
        self.drag_requested.emit(page, pages)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched is self.content
            and isinstance(event, QMouseEvent)
            and event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.clear_selection()
        return super().eventFilter(watched, event)


class MergedColumn(_Column):
    """The merged document: its pages with drop zones before, between and after them.

    While it's empty, a single page-sized drop zone stands for the first page.
    """

    #: Emitted with the gap position and the :class:`PageDrag` dropped there.
    dropped = Signal(int, object)
    #: Emitted with the gap position where an empty page should be added.
    add_blank_requested = Signal(int)
    #: Emitted with the :class:`MergedPageCard` to remove / start dragging.
    remove_requested = Signal(object)
    drag_requested = Signal(object)

    def __init__(
        self,
        renderer: PageRenderer,
        model: MergeModel,
        view_id: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Merged document", "mergeResultColumn", parent)
        self._renderer = renderer
        self._model = model
        self._view_id = view_id
        self._cards: dict[MergeEntry, MergedPageCard] = {}
        self._zones: list[DropZone] = []
        self._order: list[QWidget] = []
        self._box = (1, 1)
        self.content_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self._autoscroll_timer = QTimer(self)
        self._autoscroll_timer.setInterval(_AUTOSCROLL_INTERVAL_MS)
        self._autoscroll_timer.timeout.connect(self._autoscroll)

    def cards(self) -> list[MergedPageCard]:
        """The page widgets, in merged-document order."""
        return [self._cards[entry] for entry in self._model.entries]

    def zones(self) -> list[DropZone]:
        """The drop zones, in order (zone ``i`` inserts before page ``i``)."""
        return list(self._zones)

    def sync(self) -> None:
        """Match the widgets to the model's pages, reusing existing ones."""
        entries = self._model.entries
        for entry in [e for e in self._cards if e not in entries]:
            card = self._cards.pop(entry)
            card.hide()
            card.deleteLater()
        for index, entry in enumerate(entries):
            card = self._cards.get(entry)
            if card is None:
                card = self._create_card(entry)
            card.index = index

        while len(self._zones) < len(entries) + 1:
            self._zones.append(self._create_zone())
        while len(self._zones) > len(entries) + 1:
            zone = self._zones.pop()
            zone.hide()
            zone.deleteLater()
        for position, zone in enumerate(self._zones):
            zone.position = position

        order: list[QWidget] = [self._zones[0]]
        for index, entry in enumerate(entries):
            order += [self._cards[entry], self._zones[index + 1]]
        if order != self._order:
            while self.content_layout.count():
                self.content_layout.takeAt(0)
            for widget in order:
                self.content_layout.addWidget(
                    widget, alignment=Qt.AlignmentFlag.AlignHCenter
                )
                widget.show()
            self.content_layout.addStretch(1)
            self._order = order
        self._apply_sizes()

    def set_page_box(self, width: int, height: int) -> None:
        """Fit every page into ``width`` x ``height`` px."""
        self._box = (width, height)
        self._apply_sizes()

    def _apply_sizes(self) -> None:
        box_width, box_height = self._box
        portrait = fit_size(A4_SIZE, box_width, box_height)
        zone_width = portrait.width()
        for entry, card in self._cards.items():
            size = fit_size(self._model.page_size(entry), box_width, box_height)
            card.set_page_size(size)
            zone_width = max(zone_width, size.width())
        if len(self._zones) == 1 and not self._cards:
            self._zones[0].setFixedSize(portrait)
        else:
            for zone in self._zones:
                zone.setFixedSize(zone_width, DROP_ZONE_HEIGHT)

    def _create_card(self, entry: MergeEntry) -> MergedPageCard:
        card = MergedPageCard(self._renderer, entry, self.content)
        card.remove_requested.connect(lambda: self.remove_requested.emit(card))
        card.page_view.drag_requested.connect(lambda: self.drag_requested.emit(card))
        self._cards[entry] = card
        return card

    def _create_zone(self) -> DropZone:
        zone = DropZone(self._view_id, self.content)
        zone.dropped.connect(lambda payload: self.dropped.emit(zone.position, payload))
        zone.add_blank_requested.connect(
            lambda: self.add_blank_requested.emit(zone.position)
        )
        return zone

    # -- Scrolling while dragging --------------------------------------------

    def start_autoscroll(self) -> None:
        self._autoscroll_timer.start()

    def stop_autoscroll(self) -> None:
        self._autoscroll_timer.stop()

    def _autoscroll(self) -> None:
        viewport = self.scroll_area.viewport()
        pos = viewport.mapFromGlobal(QCursor.pos())
        if not 0 <= pos.x() < viewport.width():
            return
        if -_AUTOSCROLL_MARGIN <= pos.y() < _AUTOSCROLL_MARGIN:
            depth = _AUTOSCROLL_MARGIN - pos.y()
            direction = -1
        elif (
            viewport.height() - _AUTOSCROLL_MARGIN
            <= pos.y()
            < (viewport.height() + _AUTOSCROLL_MARGIN)
        ):
            depth = pos.y() - (viewport.height() - _AUTOSCROLL_MARGIN)
            direction = 1
        else:
            return
        step = max(
            1,
            round(
                _AUTOSCROLL_STEP * min(depth, _AUTOSCROLL_MARGIN) / _AUTOSCROLL_MARGIN
            ),
        )
        bar = self.scroll_area.verticalScrollBar()
        bar.setValue(bar.value() + direction * step)


class MergeView(QWidget):
    """Tab content for merging documents page by page (see module docs).

    Like a document tab it has a :attr:`title`, an unsaved state and can be
    saved; it has unsaved changes from the start until it's saved.
    """

    #: Emitted when the merged document changed (and with it :attr:`can_save`).
    document_state_changed = Signal()

    #: Emitted with the path after :meth:`save` wrote the merged document.
    saved = Signal(str)

    #: Emitted when the source columns were rearranged, shown or hidden, or
    #: the number that fits changed (see :attr:`arrangement`).
    arrangement_changed = Signal()

    def __init__(
        self,
        sources: Sequence[MergeSource],
        title: str,
        parent: QWidget | None = None,
        folder: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("mergeView")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._model = MergeModel(sources)
        self._title = title
        self._file_path: str | None = None
        # Where the save dialog starts (the first document's folder).
        self._folder = folder
        self._renderer = PageRenderer(sources, self)
        self._arrangement = SourceArrangement(len(sources))
        # Column and page sizes, set by _update_sizes().
        self._side_width = 0
        self._side_inner = 1
        self._center_page_height = 1

        self._source_columns = [
            SourceColumn(self._renderer, index, source, self)
            for index, source in enumerate(sources)
        ]
        for index, column in enumerate(self._source_columns):
            column.drag_requested.connect(partial(self._drag_source_pages, index))
            column.append_requested.connect(partial(self.append_page, index))
            column.append_remaining_requested.connect(
                partial(self.append_remaining, index)
            )
            column.selection_changed.connect(partial(self._selection_changed, index))
        self._merged = MergedColumn(self._renderer, self._model, self.drag_id, self)
        self._merged.dropped.connect(self.drop)
        self._merged.add_blank_requested.connect(self.add_blank_page)
        self._merged.remove_requested.connect(lambda card: self.remove_page(card.index))
        self._merged.drag_requested.connect(self._drag_merged_page)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._apply_arrangement()

        self._merged.sync()

    # -- Tab content -----------------------------------------------------------

    @property
    def title(self) -> str:
        """Name shown on the tab (without the unsaved marker)."""
        return self._title

    @property
    def file_path(self) -> str | None:
        """Where the merged document was saved, or ``None`` before that."""
        return self._file_path

    @property
    def is_modified(self) -> bool:
        """``True`` until the merged document has been saved."""
        return self._file_path is None

    @property
    def can_save(self) -> bool:
        """Whether there is something to save (at least one page)."""
        return len(self._model) > 0

    @property
    def suggested_path(self) -> str:
        """Path the save dialogs start with: "Merged.pdf" (or "Merged (2).pdf", ...
        if taken) in the first document's folder."""
        folder = Path(self._folder) if self._folder else None
        name = f"{MERGED_FILE_STEM}.pdf"
        number = 2
        while folder is not None and (folder / name).exists():
            name = f"{MERGED_FILE_STEM} ({number}).pdf"
            number += 1
        return str(folder / name) if folder is not None else name

    @property
    def model(self) -> MergeModel:
        return self._model

    @property
    def drag_id(self) -> int:
        """Identifies drags started in this view (see :class:`PageDrag`)."""
        return id(self)

    def save(self, file_path: str | None = None) -> None:
        """Write the merged document to ``file_path`` and emit :attr:`saved`.

        Raises :class:`OSError` on failure and :class:`ValueError` without a
        path or pages.
        """
        target = file_path or self._file_path
        if target is None:
            raise ValueError("The merged document has no file path yet.")
        write_file_atomically(target, self._model.build())
        self._file_path = target
        self.document_state_changed.emit()
        self.saved.emit(target)

    def save_copy(self, file_path: str) -> None:
        """Write the merged document to ``file_path``, keeping this view as is."""
        write_file_atomically(file_path, self._model.build())

    def pdf_data(self) -> bytes:
        """The merged document as PDF bytes.

        Raises :class:`ValueError` without pages.
        """
        return self._model.build()

    # -- Source columns --------------------------------------------------------

    @property
    def arrangement(self) -> SourceArrangement:
        """Where the source columns are and which are shown (read only;
        change it with :meth:`set_source_rows` / :meth:`set_source_visible`)."""
        return self._arrangement

    def source_names(self) -> list[str]:
        return [source.name for source in self._model.sources]

    def set_source_rows(self, rows: Sequence[int | None]) -> None:
        """Rearrange the source columns (see :meth:`SourceArrangement.rows`)."""
        self._arrangement.set_rows(rows)
        self._arrangement_changed()

    def set_source_visible(self, source: int, visible: bool) -> None:
        """Show or hide a source's column (not shown if there's no room)."""
        self._arrangement.set_visible(source, visible)
        # Also when refused, so listeners show the actual state again.
        self._arrangement_changed()

    def _arrangement_changed(self) -> None:
        self._apply_arrangement()
        self.arrangement_changed.emit()

    def _apply_arrangement(self) -> None:
        left, right = self._arrangement.left(), self._arrangement.right()
        while self._layout.count():
            self._layout.takeAt(0)
        for source in left:
            self._layout.addWidget(self._source_columns[source])
        self._layout.addWidget(self._merged, 1)
        for source in right:
            self._layout.addWidget(self._source_columns[source])
        shown = {*left, *right}
        for index, column in enumerate(self._source_columns):
            column.setVisible(index in shown)
        self._update_center_box()

    # -- Editing ---------------------------------------------------------------

    def source_column(self, source: int) -> SourceColumn:
        return self._source_columns[source]

    @property
    def merged_column(self) -> MergedColumn:
        return self._merged

    def place_page(self, position: int, source: int, page: int) -> None:
        """Put a source page into the merged document at gap ``position``."""
        self.place_pages(position, source, [page])

    def place_pages(self, position: int, source: int, pages: Sequence[int]) -> None:
        """Put source pages into the merged document at gap ``position``, in order."""
        self._model.insert_pages(position, source, pages)
        self._changed()

    def append_page(self, source: int, page: int) -> None:
        """Put a source page at the end of the merged document (if not used yet)."""
        if not self._model.is_placed(source, page):
            self.place_page(len(self._model), source, page)

    def move_page(self, index: int, position: int) -> None:
        """Move merged page ``index`` to gap ``position`` (counted before the move)."""
        self._model.move(index, position)
        self._changed()

    def add_blank_page(self, position: int) -> None:
        self._model.insert_blank(position)
        self._changed()

    def remove_page(self, index: int) -> None:
        """Remove merged page ``index``; a source page goes back to its column."""
        self._model.remove(index)
        self._changed()

    def append_sources(self, sources: Sequence[int]) -> None:
        """Replace the merged document with all pages of ``sources``, in order."""
        self._model.append_sources(sources)
        self._changed()

    def interleave_sources(self, sources: Sequence[int]) -> None:
        """Replace the merged document with the pages of ``sources``, taken in turns."""
        self._model.interleave_sources(sources)
        self._changed()

    def append_remaining(self, source: int, at_top: bool) -> None:
        """Place the unused pages of ``source`` at the top or bottom, in page order."""
        position = 0 if at_top else len(self._model)
        if self._model.insert_remaining(position, source):
            self._changed()

    def drop(self, position: int, payload: PageDrag) -> None:
        """Handle ``payload`` dropped on the drop zone at gap ``position``.

        Source pages already in the merged document are skipped.
        """
        if payload.index is not None:
            self.move_page(payload.index, position)
        elif payload.source is not None and payload.pages:
            pages = list(dict.fromkeys(payload.pages))
            pages = [p for p in pages if not self._model.is_placed(payload.source, p)]
            if pages:
                self.place_pages(position, payload.source, pages)

    def _changed(self) -> None:
        for index, column in enumerate(self._source_columns):
            column.set_used(
                [
                    self._model.is_placed(index, page)
                    for page in range(self._model.sources[index].page_count)
                ]
            )
        self._merged.sync()
        self.document_state_changed.emit()

    def _selection_changed(self, source: int) -> None:
        """Keep the selection within one source: selecting clears the others."""
        if not self._source_columns[source].selected_pages():
            return
        for index, column in enumerate(self._source_columns):
            if index != source:
                column.clear_selection()

    # -- Dragging --------------------------------------------------------------

    def _drag_source_pages(self, source: int, page: int, pages: list[int]) -> None:
        view = self._source_columns[source].slot(page).page_view
        payload = PageDrag(self.drag_id, source=source, pages=tuple(pages))
        self._run_drag(view, payload, len(pages))

    def _drag_merged_page(self, card: MergedPageCard) -> None:
        self._run_drag(card.page_view, PageDrag(self.drag_id, index=card.index))

    def _run_drag(self, widget: QWidget, payload: PageDrag, count: int = 1) -> None:
        drag = QDrag(widget)
        drag.setMimeData(payload.to_mime())
        image = widget.grab().scaled(
            _DRAG_IMAGE_SIZE,
            _DRAG_IMAGE_SIZE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        if count > 1:
            image = _stacked_drag_image(image, count)
        drag.setPixmap(image)
        drag.setHotSpot(image.rect().center() / image.devicePixelRatio())
        self._merged.start_autoscroll()
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._merged.stop_autoscroll()

    # -- Layout ----------------------------------------------------------------

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_sizes()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        # The first resize arrives before the view counts as visible.
        self._update_sizes()

    def _update_sizes(self) -> None:
        """Size the pages and show as many source columns as fit.

        Source pages get about a third of the column height; the merged
        document always gets the width its (larger) pages need.
        """
        column = self._source_columns[0]
        available = self.height() - column.header_height() - 2 * _COLUMN_MARGIN
        per_page = column.number_height() + _ITEM_SPACING
        page_height = max(
            _MIN_PAGE_HEIGHT,
            int((available - PAGES_PER_SIDE_VIEW * per_page) / PAGES_PER_SIDE_VIEW),
        )
        side_inner = round(page_height * _PORTRAIT_RATIO)
        self._side_width = side_inner + 2 * _COLUMN_MARGIN + _SCROLLBAR_WIDTH
        self._side_inner = side_inner
        self._center_page_height = round(page_height * CENTER_SCALE)
        for source_column in self._source_columns:
            source_column.setFixedWidth(self._side_width)
            source_column.set_page_box(side_inner, page_height)

        # Before it's shown, the view doesn't have its real size yet.
        if self.isVisible():
            center_minimum = (
                round(self._center_page_height * _PORTRAIT_RATIO) + CENTER_MARGINS
            )
            capacity = max(1, (self.width() - center_minimum) // self._side_width)
            if capacity != self._arrangement.capacity:
                self._arrangement.set_capacity(capacity)
                self._arrangement_changed()
                return
        self._update_center_box()

    def _update_center_box(self) -> None:
        shown = len(self._arrangement.left()) + len(self._arrangement.right())
        center_width = self.width() - shown * self._side_width - CENTER_MARGINS
        self._merged.set_page_box(
            max(self._side_inner, center_width), self._center_page_height
        )
