"""Renders (and caches) page images of the merge sources."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Sequence

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QSize
from PySide6.QtGui import QPixmap
from PySide6.QtPdf import QPdfDocument

from pdfalchemy.core.merge import MergeSource

#: Rendered pages kept in memory; the least recently used are dropped first.
_CACHE_LIMIT = 300


class PageRenderer(QObject):
    """Renders pages of the merge sources from their in-memory snapshots."""

    def __init__(
        self, sources: Sequence[MergeSource], parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._documents: list[QPdfDocument] = []
        # QPdfDocument reads from these buffers, which must outlive it.
        self._buffers: list[QBuffer] = []
        for source in sources:
            buffer = QBuffer(self)
            buffer.setData(QByteArray(source.data))
            buffer.open(QIODevice.OpenModeFlag.ReadOnly)
            document = QPdfDocument(self)
            document.load(buffer)
            self._buffers.append(buffer)
            self._documents.append(document)
        self._cache: OrderedDict[tuple[int, int, int, int], QPixmap] = OrderedDict()

    def pixmap(self, source: int, page: int, size: QSize, ratio: float) -> QPixmap:
        """Page ``page`` of source ``source`` at ``size`` (logical px) for ``ratio`` DPR."""
        width, height = round(size.width() * ratio), round(size.height() * ratio)
        key = (source, page, width, height)
        pixmap = self._cache.get(key)
        if pixmap is not None:
            self._cache.move_to_end(key)
            return pixmap
        image = self._documents[source].render(page, QSize(width, height))
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(ratio)
        self._cache[key] = pixmap
        if len(self._cache) > _CACHE_LIMIT:
            self._cache.popitem(last=False)
        return pixmap
