"""Drag-and-drop payload for pages in the merge view."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from PySide6.QtCore import QMimeData

MIME_TYPE = "application/x-pdfalchemy-merge-page"


@dataclass(frozen=True)
class PageDrag:
    """A page being dragged within one merge view (identified by ``view_id``).

    Either a source page (``source`` and ``page``) or a page of the merged
    document (``index``).
    """

    view_id: int
    source: int | None = None
    page: int | None = None
    index: int | None = None

    def to_mime(self) -> QMimeData:
        mime = QMimeData()
        mime.setData(MIME_TYPE, json.dumps(asdict(self)).encode())
        return mime

    @classmethod
    def from_mime(cls, mime: QMimeData) -> PageDrag | None:
        """The payload in ``mime``, or ``None`` if it carries none (or a broken one)."""
        if not mime.hasFormat(MIME_TYPE):
            return None
        try:
            return cls(**json.loads(bytes(mime.data(MIME_TYPE).data())))
        except TypeError, ValueError:
            return None
