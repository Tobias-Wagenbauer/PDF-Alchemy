"""Drag-and-drop payload for pages in the merge view."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from PySide6.QtCore import QMimeData

MIME_TYPE = "application/x-pdfalchemy-merge-page"


@dataclass(frozen=True)
class PageDrag:
    """Pages being dragged within one merge view (identified by ``view_id``).

    Either pages of one source (``source`` and its 0-based ``pages``, in the
    order they're to be placed) or a page of the merged document (``index``).
    """

    view_id: int
    source: int | None = None
    pages: tuple[int, ...] | None = None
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
            data = json.loads(bytes(mime.data(MIME_TYPE).data()))
            if data.get("pages") is not None:
                data["pages"] = tuple(data["pages"])
            return cls(**data)
        except AttributeError, TypeError, ValueError:
            return None
