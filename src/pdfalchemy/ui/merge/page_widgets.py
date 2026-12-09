"""Widgets of the merge view: page images, source page slots, merged pages, drop zones."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdfalchemy.core.merge import MergeEntry, SourcePage
from pdfalchemy.ui.icons import ICON_SIZE, add_page_icon, close_icon
from pdfalchemy.ui.merge.drag import PageDrag
from pdfalchemy.ui.merge.page_renderer import PageRenderer
from pdfalchemy.ui.theme import Colors

#: Height (px) of a used page's outline left in its source column.
USED_SLOT_HEIGHT = 28
ADD_EMPTY_TEXT = "Add empty"
SOURCE_PAGE_TOOLTIP = (
    "Drag into the merged document, or double-click to add it at the end.\n"
    "Ctrl+click or Shift+click to select several pages and drag them together."
)
_BUTTON_SIZE = 20
# Room (px) the add button needs around its icon/text (sideways and
# vertically), and the gap between a drop zone's drop area and its button.
_BUTTON_PADDING = 16
_BUTTON_V_PADDING = 10
_ZONE_SPACING = 8
# A selected page's accent border (px) and the opacity of its accent tint.
_SELECTION_BORDER = 3
_SELECTION_TINT_ALPHA = 0.16


class PageView(QWidget):
    """One page drawn at the widget's (fixed) size: rendered, or white if blank.

    A left press emits :attr:`pressed`, and releasing it without dragging
    :attr:`clicked` (both with the keyboard modifiers). Dragging it emits
    :attr:`drag_requested`; the owner starts the drag.
    """

    drag_requested = Signal()
    double_clicked = Signal()
    #: Emitted with the ``Qt.KeyboardModifiers`` of the press / click.
    pressed = Signal(object)
    clicked = Signal(object)

    def __init__(
        self,
        renderer: PageRenderer,
        source: int | None,
        page: int | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("mergePageView")
        self._renderer = renderer
        self._source = source
        self._page = page
        self._press_pos: QPoint | None = None
        self._selected = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    @property
    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        """Highlight the page (with an accent border and tint) or not."""
        if selected != self._selected:
            self._selected = selected
            self.update()

    def page_pixmap(self) -> QPixmap:
        """The page as currently shown (e.g. for the drag image)."""
        return self.grab()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("white"))
        if self._source is not None and self._page is not None:
            painter.drawPixmap(
                0,
                0,
                self._renderer.pixmap(
                    self._source, self._page, self.size(), self.devicePixelRatioF()
                ),
            )
        if self._selected:
            tint = QColor(Colors.ACCENT_DEFAULT)
            tint.setAlphaF(_SELECTION_TINT_ALPHA)
            painter.fillRect(self.rect(), tint)
            pen = QPen(QColor(Colors.ACCENT_DEFAULT), _SELECTION_BORDER)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            painter.setPen(pen)
            half = _SELECTION_BORDER / 2
            painter.drawRect(QRectF(self.rect()).adjusted(half, half, -half, -half))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
            self.pressed.emit(event.modifiers())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._press_pos is not None
            and (event.position().toPoint() - self._press_pos).manhattanLength()
            >= QApplication.startDragDistance()
        ):
            self._press_pos = None
            self.drag_requested.emit()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        not_dragged = self._press_pos is not None
        self._press_pos = None
        if event.button() == Qt.MouseButton.LeftButton and not_dragged:
            self.clicked.emit(event.modifiers())
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = None
            self.double_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class SourcePageSlot(QWidget):
    """A page in a source column, or the short outline left once it's used."""

    def __init__(
        self,
        renderer: PageRenderer,
        source: int,
        page: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.page_view = PageView(renderer, source, page, self)
        self.page_view.setToolTip(SOURCE_PAGE_TOOLTIP)
        self._number = QLabel(str(page + 1), self)
        self._number.setObjectName("mergePageNumber")
        self._number.setProperty("selected", False)
        self._number.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.used_outline = QLabel(f"Page {page + 1}", self)
        self.used_outline.setObjectName("mergeUsedSlot")
        self.used_outline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.used_outline.setFixedHeight(USED_SLOT_HEIGHT)
        self.used_outline.setToolTip("In the merged document")
        self.used_outline.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.page_view, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self._number)
        layout.addWidget(self.used_outline, alignment=Qt.AlignmentFlag.AlignHCenter)

    @property
    def is_used(self) -> bool:
        """Whether the page is in the merged document (only its outline is shown)."""
        return self.used_outline.isVisibleTo(self)

    def set_used(self, used: bool) -> None:
        self.page_view.setVisible(not used)
        self._number.setVisible(not used)
        self.used_outline.setVisible(used)

    @property
    def is_selected(self) -> bool:
        return self.page_view.is_selected

    def set_selected(self, selected: bool) -> None:
        """Highlight the page and its number (accent) or not."""
        self.page_view.set_selected(selected)
        if self._number.property("selected") != selected:
            self._number.setProperty("selected", selected)
            self._number.style().unpolish(self._number)
            self._number.style().polish(self._number)

    def set_sizes(self, page_size: QSize, width: int) -> None:
        """Show the page at ``page_size`` and the used outline ``width`` px wide."""
        self.page_view.setFixedSize(page_size)
        self.used_outline.setFixedWidth(width)


class MergedPageCard(QWidget):
    """A page of the merged document, with a remove button above its top-right corner."""

    remove_requested = Signal()

    def __init__(
        self,
        renderer: PageRenderer,
        entry: MergeEntry,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.entry = entry
        #: Position in the merged document, kept up to date by the column.
        self.index = 0
        if isinstance(entry, SourcePage):
            self.page_view = PageView(renderer, entry.source, entry.page, self)
        else:
            self.page_view = PageView(renderer, None, None, self)

        self.remove_button = QToolButton(self)
        self.remove_button.setObjectName("mergeRemoveButton")
        self.remove_button.setIcon(close_icon())
        self.remove_button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        self.remove_button.setFixedSize(_BUTTON_SIZE, _BUTTON_SIZE)
        self.remove_button.setAutoRaise(True)
        self.remove_button.setToolTip("Remove from the merged document")
        self.remove_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.remove_button.clicked.connect(self.remove_requested)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.addStretch(1)
        top_row.addWidget(self.remove_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(top_row)
        layout.addWidget(self.page_view)

    def set_page_size(self, size: QSize) -> None:
        self.page_view.setFixedSize(size)
        self.setFixedWidth(size.width())


class _DropArea(QFrame):
    """The part of a drop zone pages are dropped on (only from view ``view_id``)."""

    dropped = Signal(object)

    def __init__(self, view_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("mergeDropZone")
        self.setAcceptDrops(True)
        self.setProperty("dragOver", False)
        self._view_id = view_id

        label = QLabel("Drag page here", self)
        label.setObjectName("mergeDropZoneLabel")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(label)

    def _payload(self, event: QDropEvent) -> PageDrag | None:
        payload = PageDrag.from_mime(event.mimeData())
        if payload is None or payload.view_id != self._view_id:
            return None
        return payload

    def _set_drag_over(self, drag_over: bool) -> None:
        self.setProperty("dragOver", drag_over)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._payload(event) is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self._set_drag_over(True)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        event.acceptProposedAction()

    def dragLeaveEvent(self, _event: QDragLeaveEvent) -> None:
        self._set_drag_over(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_drag_over(False)
        payload = self._payload(event)
        if payload is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self.dropped.emit(payload)


class _AddPageButton(QToolButton):
    """The "Add empty" button: shows its text only if it fits (always as tooltip)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("mergeAddPageButton")
        self.setIcon(add_page_icon())
        self.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        self.setText(ADD_EMPTY_TEXT)
        self.setToolTip("Add empty page")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        metrics = self.fontMetrics()
        text_width = metrics.horizontalAdvance(ADD_EMPTY_TEXT) + _BUTTON_PADDING
        if self.width() >= text_width + ICON_SIZE + 4:
            style = Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        elif (
            self.width() >= text_width
            and self.height() >= ICON_SIZE + metrics.height() + _BUTTON_V_PADDING
        ):
            style = Qt.ToolButtonStyle.ToolButtonTextUnderIcon
        else:
            style = Qt.ToolButtonStyle.ToolButtonIconOnly
        self.setToolButtonStyle(style)


class DropZone(QWidget):
    """Where a page can be dropped into the merged document, or an empty page added.

    The drop area takes 4/5 of the width, the "Add empty" button the rest.
    Only pages dragged within the merge view ``view_id`` are accepted.
    """

    #: Emitted with the :class:`PageDrag` dropped here.
    dropped = Signal(object)
    add_blank_requested = Signal()

    def __init__(self, view_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        #: The gap in the merged document this zone stands for.
        self.position = 0

        self.drop_area = _DropArea(view_id, self)
        self.drop_area.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored
        )
        self.drop_area.dropped.connect(self.dropped)
        self.add_button = _AddPageButton(self)
        self.add_button.clicked.connect(self.add_blank_requested)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_ZONE_SPACING)
        layout.addWidget(self.drop_area, 4)
        layout.addWidget(self.add_button, 1)
