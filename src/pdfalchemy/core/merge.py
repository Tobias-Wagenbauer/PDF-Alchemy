"""Merging pages of several PDFs into a new document, page by page.

A :class:`MergeModel` holds snapshots of the source documents (their content
when the merge started) and the ordered pages of the merged document. Each
entry is either a page of a source or an empty page. A source page can be
placed at most once; pages that aren't placed stay with their source.

The merged PDF is only built (with ``pypdf``) by :meth:`MergeModel.build`,
e.g. when it's saved. Every change is a single method call on the model, so
undo/redo can later be added as a history of these operations.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from io import BytesIO

from pypdf import PageObject, PdfReader, PdfWriter

#: How many documents can be merged at once.
MAX_MERGE_SOURCES = 10

#: Size (points) of an empty page added to an empty merged document.
A4_SIZE = (595.276, 841.89)

_blank_page_ids = itertools.count(1)


@dataclass(frozen=True)
class SourcePage:
    """Page ``page`` (0-based) of source ``source`` (index into the sources)."""

    source: int
    page: int


@dataclass(frozen=True)
class BlankPage:
    """An empty page of the given size (points).

    Each blank page is distinct (by ``id``), even if another has the same size.
    """

    width: float
    height: float
    id: int = field(default_factory=lambda: next(_blank_page_ids))


MergeEntry = SourcePage | BlankPage


@dataclass(frozen=True)
class MergeSource:
    """A document pages are taken from: its name, content and page sizes."""

    name: str
    data: bytes
    #: Displayed size (points, rotation applied) of each page.
    page_sizes: tuple[tuple[float, float], ...]

    @classmethod
    def from_bytes(cls, name: str, data: bytes) -> MergeSource:
        """Read the page sizes of the PDF ``data``.

        Raises ``pypdf`` errors if ``data`` isn't a readable PDF.
        """
        reader = PdfReader(BytesIO(data))
        return cls(name, data, tuple(_displayed_size(page) for page in reader.pages))

    @property
    def page_count(self) -> int:
        return len(self.page_sizes)


class MergeModel:
    """The pages of a merged document, taken from snapshots of its sources."""

    def __init__(self, sources: Sequence[MergeSource]) -> None:
        if not sources:
            raise ValueError("A merge needs at least one source document.")
        self._sources = tuple(sources)
        self._entries: list[MergeEntry] = []

    @property
    def sources(self) -> tuple[MergeSource, ...]:
        return self._sources

    @property
    def entries(self) -> tuple[MergeEntry, ...]:
        """The pages of the merged document, in order."""
        return tuple(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def is_placed(self, source: int, page: int) -> bool:
        """Whether that source page is part of the merged document."""
        return SourcePage(source, page) in self._entries

    def page_size(self, entry: MergeEntry) -> tuple[float, float]:
        """Displayed size (points) of ``entry``."""
        if isinstance(entry, BlankPage):
            return entry.width, entry.height
        return self._sources[entry.source].page_sizes[entry.page]

    # -- Changes -----------------------------------------------------------

    def insert_page(self, position: int, source: int, page: int) -> None:
        """Place a source page before the entry at ``position`` (``len`` = at the end).

        Raises :class:`ValueError` if the page is already placed and
        :class:`IndexError` for an invalid source, page or position.
        """
        self.insert_pages(position, source, [page])

    def insert_pages(self, position: int, source: int, pages: Sequence[int]) -> None:
        """Place source pages, in the given order, before the entry at ``position``.

        Nothing is placed if any page is invalid: raises :class:`ValueError`
        if a page is already placed or listed twice and :class:`IndexError`
        for an invalid source, page or position.
        """
        if not 0 <= source < len(self._sources):
            raise IndexError(f"No source {source}.")
        for page in pages:
            if not 0 <= page < self._sources[source].page_count:
                raise IndexError(f"Source {source} has no page {page}.")
            if self.is_placed(source, page):
                raise ValueError(f"Page {page} of source {source} is already placed.")
        if len(set(pages)) != len(pages):
            raise ValueError(f"A page is listed twice: {list(pages)}")
        self._check_position(position)
        self._entries[position:position] = [SourcePage(source, p) for p in pages]

    def insert_blank(self, position: int) -> BlankPage:
        """Insert an empty page at ``position`` and return it.

        It gets the size of the page before it, or of the page after it when
        it's the first page, or A4 when the merged document is empty.
        """
        self._check_position(position)
        if position > 0:
            size = self.page_size(self._entries[position - 1])
        elif self._entries:
            size = self.page_size(self._entries[0])
        else:
            size = A4_SIZE
        blank = BlankPage(size[0], size[1])
        self._entries.insert(position, blank)
        return blank

    def move(self, index: int, position: int) -> None:
        """Move the entry at ``index`` to the gap ``position`` (counted before the move).

        Positions ``index`` and ``index + 1`` (the gaps around the entry)
        leave it where it is.
        """
        self._check_index(index)
        self._check_position(position)
        entry = self._entries.pop(index)
        if position > index:
            position -= 1
        self._entries.insert(position, entry)

    def remove(self, index: int) -> MergeEntry:
        """Remove the entry at ``index``; a source page goes back to its source."""
        self._check_index(index)
        return self._entries.pop(index)

    def remaining_pages(self, source: int) -> list[int]:
        """The pages of ``source`` not placed yet, in page order."""
        return [
            page
            for page in range(self._sources[source].page_count)
            if not self.is_placed(source, page)
        ]

    def insert_remaining(self, position: int, source: int) -> int:
        """Place all not yet placed pages of ``source`` at ``position``, in page order.

        Returns how many pages were placed.
        """
        if not 0 <= source < len(self._sources):
            raise IndexError(f"No source {source}.")
        self._check_position(position)
        pages = [SourcePage(source, page) for page in self.remaining_pages(source)]
        self._entries[position:position] = pages
        return len(pages)

    def interleave_sources(self, sources: Sequence[int]) -> None:
        """Replace the merged document with the pages of ``sources``, taken in turns.

        Page 1 of each source (in the given order), then page 2 of each, and
        so on; a source that has run out of pages is skipped. Sources not
        listed keep their pages. Raises like :meth:`append_sources`.
        """
        self._check_sources(sources)
        longest = max((self._sources[s].page_count for s in sources), default=0)
        self._entries = [
            SourcePage(source, page)
            for page in range(longest)
            for source in sources
            if page < self._sources[source].page_count
        ]

    def append_sources(self, sources: Sequence[int]) -> None:
        """Replace the merged document with all pages of ``sources``, one after another.

        Sources not listed keep their pages, to be placed by hand. Raises
        :class:`IndexError` for an invalid source and :class:`ValueError`
        for a source listed twice.
        """
        self._check_sources(sources)
        self._entries = [
            SourcePage(source, page)
            for source in sources
            for page in range(self._sources[source].page_count)
        ]

    def _check_sources(self, sources: Sequence[int]) -> None:
        if len(set(sources)) != len(sources):
            raise ValueError(f"A source is listed twice: {list(sources)}")
        for source in sources:
            if not 0 <= source < len(self._sources):
                raise IndexError(f"No source {source}.")

    # -- Output ------------------------------------------------------------

    def build(self) -> bytes:
        """The merged document as PDF bytes.

        Raises :class:`ValueError` if it has no pages.
        """
        if not self._entries:
            raise ValueError("The merged document has no pages.")
        readers: dict[int, PdfReader] = {}
        writer = PdfWriter()
        for entry in self._entries:
            if isinstance(entry, BlankPage):
                writer.add_blank_page(entry.width, entry.height)
                continue
            reader = readers.get(entry.source)
            if reader is None:
                reader = PdfReader(BytesIO(self._sources[entry.source].data))
                readers[entry.source] = reader
            writer.add_page(reader.pages[entry.page])
        output = BytesIO()
        writer.write(output)
        return output.getvalue()

    # -- Helpers -----------------------------------------------------------

    def _check_index(self, index: int) -> None:
        if not 0 <= index < len(self._entries):
            raise IndexError(f"No entry {index}.")

    def _check_position(self, position: int) -> None:
        if not 0 <= position <= len(self._entries):
            raise IndexError(f"Invalid position {position}.")


def _displayed_size(page: PageObject) -> tuple[float, float]:
    box = page.cropbox
    width, height = float(box.width), float(box.height)
    if page.rotation % 180 == 90:
        return height, width
    return width, height
