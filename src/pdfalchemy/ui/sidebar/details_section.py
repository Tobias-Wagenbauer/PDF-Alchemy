"""Sidebar section with details of the current document and its file.

Shown at the bottom of the sidebar for document tabs, in four groups —
File, Document, Metadata and Security — each expanded or collapsed by
clicking its header. There is one section for all tabs, so the groups the
user expanded stay expanded when switching tabs (``MainWindow`` also keeps
them across restarts).

:func:`detail_rows` turns the facts from ``core.info`` into the rows shown;
:class:`FileDetailsSection` displays them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QAction, QMouseEvent, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pdfalchemy.core.info import (
    DocumentInfo,
    FileStatus,
    SignatureInfo,
    SignatureState,
    format_size,
)

#: The groups, top to bottom, as (key, title).
GROUPS: tuple[tuple[str, str], ...] = (
    ("file", "File"),
    ("document", "Document"),
    ("metadata", "Metadata"),
    ("security", "Security"),
)
DEFAULT_EXPANDED = ("file", "security")

NOT_SET = "\u2014"
UNREADABLE_TEXT = "These details couldn't be read from the document."
NOT_VERIFIED_TOOLTIP = (
    "Signatures are detected, not cryptographically verified: PDF Alchemy "
    "checks that the signed part of the file is still in place, not whether "
    "the signature is valid or the signer trusted."
)
UNSAVED_SIGNATURE_WARNING = (
    "Your edits rewrite the file, which breaks the signatures once saved. "
    "Save a Copy keeps the original signed."
)
_LABEL_COLUMN_WIDTH = 76
_EXPANDED_ARROW = "\u25be"
_COLLAPSED_ARROW = "\u25b8"
_ATTENTION_MARK = "\u26a0"


class Tone(Enum):
    """How a value is emphasised (see the ``tone`` property in the QSS)."""

    NORMAL = "normal"
    MUTED = "muted"
    HIGHLIGHT = "highlight"
    WARNING = "warning"
    LINK = "link"


@dataclass(frozen=True)
class DetailRow:
    """One "label: value" row. Rows without a label span the whole width."""

    label: str
    value: str
    tooltip: str = ""
    tone: Tone = Tone.NORMAL
    #: Wrap long values onto more lines instead of eliding them.
    wrap: bool = False
    #: Elide in the middle (keeps a file name's extension visible).
    elide_middle: bool = False
    #: Clicking the value asks to show this file in Explorer.
    reveal_path: str | None = None


def format_datetime(value: datetime) -> str:
    """``"9 Dec 2026, 15:43"`` in local time."""
    if value.tzinfo is not None:
        value = value.astimezone()
    return f"{value.day} {value:%b %Y, %H:%M}"


def detail_rows(
    file_path: str,
    is_modified: bool,
    status: FileStatus,
    info: DocumentInfo | None,
) -> dict[str, list[DetailRow]]:
    """The rows of each group (by key) for a document and its file.

    ``info`` is ``None`` if the document's details couldn't be read.
    """
    if info is None:
        unreadable = [DetailRow("", UNREADABLE_TEXT, tone=Tone.MUTED, wrap=True)]
        return {
            "file": _file_rows(file_path, is_modified, status),
            "document": unreadable,
            "metadata": unreadable,
            "security": unreadable,
        }
    return {
        "file": _file_rows(file_path, is_modified, status),
        "document": _document_rows(info),
        "metadata": _metadata_rows(info),
        "security": _security_rows(info, is_modified),
    }


def _value_row(label: str, value: str | None, tooltip: str = "") -> DetailRow:
    if not value:
        return DetailRow(label, NOT_SET, tooltip, Tone.MUTED)
    return DetailRow(label, value, tooltip)


def _date_row(label: str, value: datetime | None, tooltip: str = "") -> DetailRow:
    return _value_row(label, format_datetime(value) if value else None, tooltip)


def _file_rows(
    file_path: str, is_modified: bool, status: FileStatus
) -> list[DetailRow]:
    path = Path(file_path)
    folder = str(path.parent)
    rows = [
        DetailRow("Name", path.name, file_path, elide_middle=True),
        DetailRow(
            "Folder",
            folder,
            f"{folder}\nClick to show the file in Explorer",
            Tone.LINK,
            elide_middle=True,
            reveal_path=file_path,
        ),
    ]
    if status.size is None:
        rows.append(_value_row("Size", None))
    else:
        rows.append(
            DetailRow("Size", format_size(status.size), f"{status.size:,} bytes")
        )
    rows.append(_date_row("Modified", status.modified, "Last changed on disk"))

    if not status.exists:
        rows.append(DetailRow("Status", "Not found on disk", tone=Tone.WARNING))
    else:
        states = ["Unsaved changes" if is_modified else "Saved"]
        if status.read_only:
            states.append("Read-only")
        rows.append(
            DetailRow(
                "Status",
                " \u00b7 ".join(states),
                tone=Tone.HIGHLIGHT if is_modified else Tone.NORMAL,
            )
        )
    return rows


def _document_rows(info: DocumentInfo) -> list[DetailRow]:
    rows = [_value_row("PDF version", info.pdf_version)]

    sizes = info.page_sizes
    if len(sizes) == 1:
        rows.append(DetailRow("Page size", sizes[0][0]))
    elif sizes:
        rows.append(
            DetailRow(
                "Page size",
                "Mixed sizes",
                "\n".join(
                    f"{label}: {count} page{'s' if count != 1 else ''}"
                    for label, count in sizes
                ),
            )
        )
    else:
        rows.append(_value_row("Page size", None))

    text_tooltip = (
        "Text on pages without a text layer can't be searched or copied; "
        "such pages are usually scanned images."
    )
    if info.page_count and info.text_pages == info.page_count:
        text_layer = DetailRow("Text layer", "Yes", text_tooltip)
    elif info.text_pages == 0:
        text_layer = DetailRow(
            "Text layer",
            "No \u2014 looks scanned" if info.image_only_pages else "No",
            text_tooltip,
            Tone.HIGHLIGHT if info.image_only_pages else Tone.NORMAL,
        )
    else:
        text_layer = DetailRow(
            "Text layer",
            f"On {info.text_pages} of {info.page_count} pages",
            text_tooltip,
            Tone.HIGHLIGHT,
        )
    rows.append(text_layer)
    return rows


def _metadata_rows(info: DocumentInfo) -> list[DetailRow]:
    return [
        _value_row("Title", info.title),
        _value_row("Author", info.author),
        _value_row("Subject", info.subject),
        _value_row("Keywords", info.keywords),
        _value_row("Creator", info.creator, "App the original document was made with"),
        _value_row("Producer", info.producer, "App that wrote the PDF"),
        _date_row("Created", info.created, "Creation date stored in the PDF"),
        _date_row("Modified", info.modified, "Modification date stored in the PDF"),
    ]


def _security_rows(info: DocumentInfo, is_modified: bool) -> list[DetailRow]:
    rows: list[DetailRow] = []
    signatures = info.signatures
    if signatures and is_modified:
        rows.append(
            DetailRow("", UNSAVED_SIGNATURE_WARNING, tone=Tone.WARNING, wrap=True)
        )
    count = len(signatures)
    rows.append(
        DetailRow(
            "Signatures",
            f"{count} (not verified)" if count else "None",
            NOT_VERIFIED_TOOLTIP if count else "",
        )
    )
    for signature in signatures:
        rows.extend(_signature_rows(signature, is_modified))

    if info.encryption is None:
        rows.append(DetailRow("Encryption", "None"))
    else:
        rows.append(
            DetailRow(
                "Encryption",
                info.encryption.algorithm,
                "Opens without a password; the permissions are protected by an "
                "owner password",
            )
        )
        restrictions = info.encryption.restrictions
        if restrictions:
            rows.append(
                DetailRow(
                    "Not allowed",
                    ", ".join(restrictions).capitalize(),
                    "Restrictions set by the document's owner",
                    wrap=True,
                )
            )
        else:
            rows.append(DetailRow("Restrictions", "None"))
    return rows


def _signature_rows(signature: SignatureInfo, is_modified: bool) -> list[DetailRow]:
    tooltip = f"Field: {signature.field_name}" if signature.field_name else ""
    rows = [
        _value_row(
            "Timestamp by" if signature.is_timestamp else "Signed by",
            signature.signer or "Unknown signer",
            tooltip,
        ),
        _date_row("Signed on", signature.signed_at, tooltip),
    ]
    # With unsaved edits, the warning above covers the (rewritten) signatures.
    if signature.state == SignatureState.BROKEN and not is_modified:
        rows.append(
            DetailRow(
                "",
                "Broken: the file was rewritten after signing.",
                tone=Tone.WARNING,
                wrap=True,
            )
        )
    elif signature.state == SignatureState.CHANGED_AFTER:
        rows.append(
            DetailRow(
                "",
                "Changed after signing (later signatures or edits were added).",
                tone=Tone.HIGHLIGHT,
                wrap=True,
            )
        )
    return rows


class ElidedLabel(QLabel):
    """A one-line label that elides its text to the available width.

    Never widens the sidebar; the full text is shown as a tooltip when
    elided, and its context menu copies the full text.
    """

    clicked = Signal()

    def __init__(
        self,
        text: str = "",
        mode: Qt.TextElideMode = Qt.TextElideMode.ElideRight,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._full_text = ""
        self._tooltip = ""
        self._mode = mode
        self._clickable = False
        # Takes the width the layout gives it instead of asking for its
        # text's width (see sizeHint()).
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        copy_action = QAction("Copy", self)
        copy_action.triggered.connect(
            lambda: QApplication.clipboard().setText(self._full_text)
        )
        self.addAction(copy_action)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.set_full_text(text)

    def full_text(self) -> str:
        return self._full_text

    def set_full_text(self, text: str, tooltip: str = "") -> None:
        """Show ``text`` (elided as needed); ``tooltip`` overrides the default."""
        self._full_text = text
        self._tooltip = tooltip
        self._elide()

    def sizeHint(self) -> QSize:
        return QSize(0, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._elide()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Accepting the press makes the release come here too.
        if self._clickable and event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            self._clickable
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            event.accept()
            self.clicked.emit()
            return
        super().mouseReleaseEvent(event)

    def set_clickable(self, clickable: bool) -> None:
        """Make the label a link: pointing-hand cursor, emits :attr:`clicked`."""
        self._clickable = clickable
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()
        # Lets the stylesheet's :hover rule apply.
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, clickable)

    def _elide(self) -> None:
        elided = self.fontMetrics().elidedText(
            self._full_text, self._mode, max(self.width(), 0)
        )
        self.setText(elided)
        self.setToolTip(
            self._tooltip or (self._full_text if elided != self._full_text else "")
        )


class DetailsGroup(QWidget):
    """A collapsible group: a header button over label/value rows."""

    #: Emitted when the user expands (``True``) or collapses the group.
    toggled = Signal(bool)
    #: Emitted with a file path when its (link) value is clicked.
    reveal_requested = Signal(str)

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._attention = ""

        self.header = QPushButton(self)
        self.header.setObjectName("detailsGroupHeader")
        self.header.setCheckable(True)
        self.header.setFlat(True)
        self.header.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.header.toggled.connect(self._on_toggled)

        self.body = QWidget(self)
        self._grid = QGridLayout(self.body)
        self._grid.setContentsMargins(12, 2, 0, 4)
        self._grid.setHorizontalSpacing(8)
        self._grid.setVerticalSpacing(3)
        self._grid.setColumnMinimumWidth(0, _LABEL_COLUMN_WIDTH)
        self._grid.setColumnStretch(1, 1)
        self.body.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(self.body)
        self._update_header()

    @property
    def title(self) -> str:
        return self._title

    def is_expanded(self) -> bool:
        return self.header.isChecked()

    def set_expanded(self, expanded: bool) -> None:
        """Expand or collapse without emitting :attr:`toggled`."""
        self.header.blockSignals(True)
        self.header.setChecked(expanded)
        self.header.blockSignals(False)
        self._apply_expanded(expanded)

    def set_rows(self, rows: Iterable[DetailRow]) -> None:
        """Replace the rows; the header is flagged if any row is a warning."""
        while (item := self._grid.takeAt(0)) is not None:
            if (widget := item.widget()) is not None:
                widget.hide()
                widget.deleteLater()
        warnings = []
        for index, row in enumerate(rows):
            value = self._value_widget(row)
            if row.label:
                label = QLabel(row.label, self.body)
                label.setObjectName("detailsLabel")
                self._grid.addWidget(label, index, 0, Qt.AlignmentFlag.AlignTop)
                self._grid.addWidget(value, index, 1)
            else:
                self._grid.addWidget(value, index, 0, 1, 2)
            if row.tone == Tone.WARNING:
                warnings.append(row.value)
        self._attention = "\n".join(warnings)
        self._update_header()

    def rows_text(self) -> list[tuple[str, str]]:
        """The shown rows as (label, full value) pairs (label ``""`` if none)."""
        rows: list[tuple[str, str]] = []
        for index in range(self._grid.rowCount()):
            first = self._grid.itemAtPosition(index, 0)
            second = self._grid.itemAtPosition(index, 1)
            if first is None:
                continue
            if second is None or second is first:
                rows.append(("", _full_text(first.widget())))
            else:
                rows.append((_full_text(first.widget()), _full_text(second.widget())))
        return rows

    def _value_widget(self, row: DetailRow) -> QLabel:
        label: QLabel
        if row.wrap:
            label = QLabel(row.value, self.body)
            label.setWordWrap(True)
            label.setToolTip(row.tooltip)
        else:
            mode = (
                Qt.TextElideMode.ElideMiddle
                if row.elide_middle
                else Qt.TextElideMode.ElideRight
            )
            elided = ElidedLabel(parent=self.body, mode=mode)
            elided.set_full_text(row.value, row.tooltip)
            if row.reveal_path is not None:
                path = row.reveal_path
                elided.set_clickable(True)
                elided.clicked.connect(lambda: self.reveal_requested.emit(path))
            label = elided
        label.setObjectName("detailsValue")
        label.setProperty("tone", row.tone.value)
        return label

    def _on_toggled(self, expanded: bool) -> None:
        self._apply_expanded(expanded)
        self.toggled.emit(expanded)

    def _apply_expanded(self, expanded: bool) -> None:
        self.body.setVisible(expanded)
        self._update_header()

    def _update_header(self) -> None:
        arrow = _EXPANDED_ARROW if self.is_expanded() else _COLLAPSED_ARROW
        text = f"{arrow}  {self._title}"
        if self._attention:
            text += f"  {_ATTENTION_MARK}"
        self.header.setText(text)
        self.header.setToolTip(self._attention)
        if self.header.property("attention") != bool(self._attention):
            self.header.setProperty("attention", bool(self._attention))
            self.header.style().unpolish(self.header)
            self.header.style().polish(self.header)


def _full_text(widget: QWidget | None) -> str:
    if isinstance(widget, ElidedLabel):
        return widget.full_text()
    return widget.text() if isinstance(widget, QLabel) else ""


class FileDetailsSection(QWidget):
    """The File / Document / Metadata / Security groups of the current document."""

    #: Emitted with the keys of the expanded groups after the user expanded
    #: or collapsed one.
    expanded_groups_changed = Signal(list)
    #: Emitted with the file path when the user clicks the folder.
    reveal_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("fileDetails")
        self.groups: dict[str, DetailsGroup] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        # Keeps the groups at the bottom when there's room to spare.
        layout.addStretch(1)
        for key, title in GROUPS:
            group = DetailsGroup(title, self)
            group.toggled.connect(self._on_group_toggled)
            group.reveal_requested.connect(self.reveal_requested)
            layout.addWidget(group)
            self.groups[key] = group
        self.set_expanded_groups(DEFAULT_EXPANDED)

    def set_details(self, rows: dict[str, list[DetailRow]]) -> None:
        """Show the rows of each group (see :func:`detail_rows`)."""
        for key, group in self.groups.items():
            group.set_rows(rows.get(key, []))

    def expanded_groups(self) -> list[str]:
        """Keys of the expanded groups, top to bottom."""
        return [key for key, group in self.groups.items() if group.is_expanded()]

    def set_expanded_groups(self, keys: Iterable[str]) -> None:
        """Expand exactly the groups ``keys`` (unknown keys are ignored)."""
        expanded = set(keys)
        for key, group in self.groups.items():
            group.set_expanded(key in expanded)

    def _on_group_toggled(self, _expanded: bool) -> None:
        self.expanded_groups_changed.emit(self.expanded_groups())
