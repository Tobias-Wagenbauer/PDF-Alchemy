"""Sidebar sections shown while a merge tab is current."""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdfalchemy.ui.icons import ICON_SIZE, append_icon, grip_icon, interleave_icon
from pdfalchemy.ui.theme import Colors

INTERLEAVE_TOOLTIP = "Interleave documents page by page"
APPEND_TOOLTIP = "Append documents one after another"
APPEND_HINT = "Adds all pages of the checked documents, one document after another:"
INTERLEAVE_HINT = (
    "Takes one page from each checked document in turn (all first pages, "
    "then all second pages, ...):"
)
REPLACE_HINT = "This replaces the pages already in the merged document."
NO_ROOM_TOOLTIP = "No room for more documents. Hide one or make the window wider."
MERGED_DOCUMENT_ROW = "Merged document"
_QUICK_BUTTON_SIZE = 32
_SOURCE_ROLE = Qt.ItemDataRole.UserRole
_NO_ROOM_ROLE = Qt.ItemDataRole.UserRole + 1
_DIVIDER = -1


def _setup_reorderable_list(widget: QListWidget) -> None:
    """A list whose rows are reordered by dragging, sized to show all rows."""
    widget.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
    widget.setDefaultDropAction(Qt.DropAction.MoveAction)
    widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    widget.setIconSize(QSize(ICON_SIZE, ICON_SIZE))


def _fit_list_height(widget: QListWidget) -> None:
    rows = widget.count()
    row_height = widget.sizeHintForRow(0) if rows else 0
    widget.setFixedHeight(row_height * rows + 2 * widget.frameWidth())


def count_text(shown: int, total: int, capacity: int | None) -> str:
    """``"3 of 6 shown · room for 4"`` (without the room part if not known)."""
    text = f"{shown} of {total} shown"
    if capacity is not None:
        text += f" \u00b7 room for {capacity}"
    return text


class _DocumentDelegate(QStyledItemDelegate):
    """Draws rows that can't be shown for lack of room as disabled."""

    def initStyleOption(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> None:
        super().initStyleOption(option, index)
        if index.data(_NO_ROOM_ROLE):
            option.state &= ~QStyle.StateFlag.State_Enabled


class MergeDocumentsSection(QWidget):
    """The merge's source documents, listed in their left-to-right screen order.

    Rows above the "Merged document" row are shown left of the merged
    document, rows below it right of it. Rows (including that one) are
    reordered by dragging; a row's checkbox shows or hides its column.
    """

    #: Emitted with the new order (source indices, ``None`` for the merged
    #: document) after the user moved a row.
    rows_changed = Signal(list)
    #: Emitted with a source index and whether its column should be shown.
    visibility_changed = Signal(int, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._updating = False

        heading = QLabel("Documents", self)
        heading.setObjectName("sidebarHeading")
        self.count_label = QLabel(self)
        self.count_label.setObjectName("mergeDocumentCount")
        self.count_label.setWordWrap(True)

        self.list = QListWidget(self)
        self.list.setObjectName("mergeDocumentList")
        _setup_reorderable_list(self.list)
        self.list.setItemDelegate(_DocumentDelegate(self.list))
        self.list.itemChanged.connect(self._on_item_changed)
        self.list.model().rowsMoved.connect(self._on_rows_moved)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(heading)
        layout.addWidget(self.count_label)
        layout.addSpacing(4)
        layout.addWidget(self.list)

    def rows(self) -> list[int | None]:
        """The listed order (source indices, ``None`` for the merged document)."""
        rows: list[int | None] = []
        for row in range(self.list.count()):
            source = self.list.item(row).data(_SOURCE_ROLE)
            rows.append(None if source == _DIVIDER else source)
        return rows

    def set_documents(
        self,
        names: Sequence[str],
        rows: Sequence[int | None],
        visible: Sequence[bool],
        capacity: int | None,
    ) -> None:
        """Show the documents ``names`` in ``rows`` order with their visibility.

        ``capacity`` is how many columns fit (``None`` if not known yet);
        once that many are shown, hidden documents can't be checked.
        """
        shown = sum(visible)
        has_room = capacity is None or shown < capacity
        self._updating = True
        try:
            # Items are only recreated when the order differs, so they aren't
            # deleted while a click or drop on them is still being handled.
            if self.rows() != list(rows):
                self.list.clear()
                for source in rows:
                    self.list.addItem(self._create_item(names, source))
            for row in range(self.list.count()):
                item = self.list.item(row)
                source = item.data(_SOURCE_ROLE)
                if source != _DIVIDER:
                    self._update_item(item, names[source], visible[source], has_room)
            self.count_label.setText(count_text(shown, len(names), capacity))
            _fit_list_height(self.list)
        finally:
            self._updating = False

    def _create_item(self, names: Sequence[str], source: int | None) -> QListWidgetItem:
        if source is None:
            item = QListWidgetItem(f"\u2014 {MERGED_DOCUMENT_ROW} \u2014")
            item.setData(_SOURCE_ROLE, _DIVIDER)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsDragEnabled
            )
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setForeground(QColor(Colors.TEXT_SECONDARY))
            font = QFont(item.font())
            font.setItalic(True)
            item.setFont(font)
            item.setToolTip(
                "Documents above are shown left of the merged document, "
                "documents below right of it"
            )
            return item
        item = QListWidgetItem(grip_icon(), names[source])
        item.setData(_SOURCE_ROLE, source)
        return item

    @staticmethod
    def _update_item(
        item: QListWidgetItem, name: str, visible: bool, has_room: bool
    ) -> None:
        no_room = not visible and not has_room
        flags = (
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsDragEnabled
        )
        if not no_room:
            flags |= Qt.ItemFlag.ItemIsUserCheckable
        item.setFlags(flags)
        item.setCheckState(
            Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked
        )
        item.setData(_NO_ROOM_ROLE, no_room)
        item.setToolTip(NO_ROOM_TOOLTIP if no_room else name)

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        source = item.data(_SOURCE_ROLE)
        if self._updating or source == _DIVIDER:
            return
        self.visibility_changed.emit(source, item.checkState() == Qt.CheckState.Checked)

    def _on_rows_moved(self, *_args: object) -> None:
        if not self._updating:
            self.rows_changed.emit(self.rows())


class QuickMergeSection(QWidget):
    """Quick merge buttons, Append and Interleave, sharing one options panel.

    Either button opens the panel: the documents (reorder by dragging, check
    to include) and a button that fills the merged document with all pages
    of the checked documents, one document after another (Append) or one
    page of each in turn (Interleave). If the merged document already has
    pages, replacing them must be confirmed first.
    """

    #: Emitted with the source indices whose pages to append, in order.
    append_requested = Signal(list)
    #: Emitted with the source indices whose pages to interleave, in order.
    interleave_requested = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._has_pages = False
        heading = QLabel("Quick merge", self)
        heading.setObjectName("sidebarHeading")

        self.append_button = self._create_button(append_icon(), APPEND_TOOLTIP)
        self.interleave_button = self._create_button(
            interleave_icon(), INTERLEAVE_TOOLTIP
        )
        # Which panel texts and signal each button stands for.
        self._modes = {
            self.append_button: (APPEND_HINT, "Append now", self.append_requested),
            self.interleave_button: (
                INTERLEAVE_HINT,
                "Interleave now",
                self.interleave_requested,
            ),
        }
        row = QHBoxLayout()
        row.setSpacing(8)
        for button in self._modes:
            button.setCheckable(True)
            button.toggled.connect(partial(self._on_mode_toggled, button))
            row.addWidget(button)
        row.addStretch(1)

        self.panel = QWidget(self)
        self.panel.setObjectName("quickMergePanel")
        self._hint = QLabel(self.panel)
        self._hint.setObjectName("mergeHint")
        self._hint.setWordWrap(True)

        self.source_list = QListWidget(self.panel)
        self.source_list.setObjectName("quickMergeList")
        _setup_reorderable_list(self.source_list)
        self.source_list.itemChanged.connect(self._update_run_button)
        self.source_list.model().rowsMoved.connect(self._update_run_button)

        self._replace_box = QWidget(self.panel)
        replace_hint = QLabel(REPLACE_HINT, self._replace_box)
        replace_hint.setObjectName("mergeHint")
        replace_hint.setWordWrap(True)
        self.replace_check = QCheckBox("Replace current merge", self._replace_box)
        self.replace_check.setObjectName("quickMergeReplaceCheck")
        self.replace_check.toggled.connect(self._update_run_button)
        replace_layout = QVBoxLayout(self._replace_box)
        replace_layout.setContentsMargins(0, 0, 0, 0)
        replace_layout.setSpacing(4)
        replace_layout.addWidget(replace_hint)
        replace_layout.addWidget(self.replace_check)
        self._replace_box.hide()

        self.run_button = QPushButton(self.panel)
        self.run_button.setObjectName("quickMergeRunButton")
        self.run_button.clicked.connect(self._run)

        panel_layout = QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(0, 4, 0, 0)
        panel_layout.setSpacing(8)
        panel_layout.addWidget(self._hint)
        panel_layout.addWidget(self.source_list)
        panel_layout.addWidget(self._replace_box)
        panel_layout.addWidget(self.run_button)
        self.panel.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(heading)
        layout.addLayout(row)
        layout.addWidget(self.panel)
        self._update_run_button()

    def _create_button(self, icon: QIcon, tooltip: str) -> QToolButton:
        button = QToolButton(self)
        button.setObjectName("quickMergeButton")
        button.setIcon(icon)
        button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        button.setFixedSize(_QUICK_BUTTON_SIZE, _QUICK_BUTTON_SIZE)
        button.setToolTip(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    def set_documents(self, names: Sequence[str]) -> None:
        """List ``names`` (all checked, in source order) and close the panel."""
        self._close_panel()
        self.source_list.clear()
        for source, name in enumerate(names):
            item = QListWidgetItem(grip_icon(), name)
            item.setData(_SOURCE_ROLE, source)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsDragEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            item.setCheckState(Qt.CheckState.Checked)
            item.setToolTip(name)
            self.source_list.addItem(item)
        _fit_list_height(self.source_list)
        self.replace_check.setChecked(False)
        self._update_run_button()

    def set_merged_has_pages(self, has_pages: bool) -> None:
        """Whether a quick merge would replace pages (then it must be confirmed)."""
        if has_pages != self._has_pages:
            self._has_pages = has_pages
            self.replace_check.setChecked(False)
            self._replace_box.setVisible(has_pages)
            self._update_run_button()

    def selected_sources(self) -> list[int]:
        """The checked documents' source indices, in listed order."""
        items = (self.source_list.item(r) for r in range(self.source_list.count()))
        return [
            item.data(_SOURCE_ROLE)
            for item in items
            if item.checkState() == Qt.CheckState.Checked
        ]

    def _current_mode(self) -> QToolButton | None:
        return next((b for b in self._modes if b.isChecked()), None)

    def _on_mode_toggled(self, button: QToolButton, checked: bool) -> None:
        if checked:
            for other in self._modes:
                if other is not button:
                    other.setChecked(False)
            hint, run_text, _signal = self._modes[button]
            self._hint.setText(hint)
            self.run_button.setText(run_text)
        self.panel.setVisible(self._current_mode() is not None)
        self.replace_check.setChecked(False)

    def _close_panel(self) -> None:
        for button in self._modes:
            button.setChecked(False)

    def _update_run_button(self, *_args: object) -> None:
        self.run_button.setEnabled(
            bool(self.selected_sources())
            and (not self._has_pages or self.replace_check.isChecked())
        )

    def _run(self) -> None:
        mode = self._current_mode()
        sources = self.selected_sources()
        if mode is not None and sources:
            self._modes[mode][2].emit(sources)
            self._close_panel()


class DetailedMergeSection(QWidget):
    """Heading for the detailed merge options (none yet)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        heading = QLabel("Detailed merge", self)
        heading.setObjectName("sidebarHeading")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(heading)
