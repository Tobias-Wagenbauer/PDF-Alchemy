"""``core/merge.py``: placing, moving and removing pages, and building the PDF."""

from __future__ import annotations

from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from pdfalchemy.core.merge import (
    A4_SIZE,
    BlankPage,
    MergeModel,
    MergeSource,
    SourcePage,
)

LETTER = (612.0, 792.0)
LANDSCAPE = (800.0, 500.0)


def _pdf(name: str, sizes: list[tuple[float, float]]) -> bytes:
    output = BytesIO()
    pdf = canvas.Canvas(output)
    for index, size in enumerate(sizes):
        pdf.setPageSize(size)
        pdf.drawString(50, 50, f"{name}-{index + 1}")
        pdf.showPage()
    pdf.save()
    return output.getvalue()


@pytest.fixture
def model():
    return MergeModel(
        [
            MergeSource.from_bytes("a.pdf", _pdf("A", [LETTER, LETTER, LANDSCAPE])),
            MergeSource.from_bytes("b.pdf", _pdf("B", [LANDSCAPE, LETTER])),
        ]
    )


def _texts(data: bytes) -> list[str]:
    return [page.extract_text().strip() for page in PdfReader(BytesIO(data)).pages]


def test_insert_move_and_remove_keep_order(model):
    model.insert_page(0, 0, 1)
    model.insert_page(0, 1, 0)
    model.insert_page(2, 0, 0)
    assert model.entries == (SourcePage(1, 0), SourcePage(0, 1), SourcePage(0, 0))
    assert model.is_placed(0, 1) and not model.is_placed(0, 2)

    # Gaps are counted before the move; the gaps around a page keep it in place.
    model.move(0, 3)
    assert model.entries == (SourcePage(0, 1), SourcePage(0, 0), SourcePage(1, 0))
    model.move(1, 1)
    model.move(1, 2)
    assert model.entries == (SourcePage(0, 1), SourcePage(0, 0), SourcePage(1, 0))

    assert model.remove(0) == SourcePage(0, 1)
    assert not model.is_placed(0, 1)
    assert len(model) == 2


def test_a_source_page_can_only_be_placed_once(model):
    model.insert_page(0, 0, 0)
    with pytest.raises(ValueError):
        model.insert_page(1, 0, 0)
    with pytest.raises(IndexError):
        model.insert_page(0, 0, 3)
    with pytest.raises(IndexError):
        model.insert_page(5, 1, 0)


def test_insert_pages_places_them_in_order_or_not_at_all(model):
    model.insert_page(0, 1, 0)
    model.insert_pages(0, 0, [2, 0])
    assert model.entries == (SourcePage(0, 2), SourcePage(0, 0), SourcePage(1, 0))
    for pages, error in (
        ([1, 0], ValueError),
        ([1, 1], ValueError),
        ([1, 3], IndexError),
    ):
        with pytest.raises(error):
            model.insert_pages(0, 0, pages)
    assert not model.is_placed(0, 1)
    assert len(model) == 3


def _size(blank: BlankPage) -> tuple[float, float]:
    return blank.width, blank.height


def test_blank_page_takes_its_neighbours_size(model):
    assert _size(model.insert_blank(0)) == A4_SIZE
    model.remove(0)

    model.insert_page(0, 1, 0)  # landscape
    model.insert_page(1, 0, 0)  # letter
    # First page: like the page after it; otherwise like the page before it.
    assert _size(model.insert_blank(0)) == LANDSCAPE
    assert _size(model.insert_blank(3)) == LETTER
    # Same-sized blank pages are still distinct entries.
    first, second = model.insert_blank(0), model.insert_blank(0)
    assert first != second


def test_page_size_accounts_for_rotation():
    writer = PdfWriter(clone_from=PdfReader(BytesIO(_pdf("R", [LETTER]))))
    writer.pages[0].rotate(90)
    output = BytesIO()
    writer.write(output)
    source = MergeSource.from_bytes("r.pdf", output.getvalue())
    assert source.page_sizes == ((LETTER[1], LETTER[0]),)


def test_build_writes_pages_in_merged_order(model):
    model.insert_page(0, 1, 1)
    model.insert_page(1, 0, 2)
    model.insert_blank(1)
    model.insert_page(3, 0, 0)

    data = model.build()
    reader = PdfReader(BytesIO(data))
    assert _texts(data) == ["B-2", "", "A-3", "A-1"]
    blank = reader.pages[1].mediabox
    assert (float(blank.width), float(blank.height)) == LETTER


def test_append_sources_replaces_the_merged_pages(model):
    model.insert_blank(0)
    model.insert_page(1, 0, 0)
    model.append_sources([1, 0])
    assert model.entries == (
        SourcePage(1, 0),
        SourcePage(1, 1),
        SourcePage(0, 0),
        SourcePage(0, 1),
        SourcePage(0, 2),
    )
    # Only some sources: the others keep their pages.
    model.append_sources([1])
    assert model.entries == (SourcePage(1, 0), SourcePage(1, 1))
    assert not model.is_placed(0, 0)
    with pytest.raises(ValueError):
        model.append_sources([1, 1])
    with pytest.raises(IndexError):
        model.append_sources([2])


def test_insert_remaining_places_the_unplaced_pages_in_order(model):
    model.insert_page(0, 0, 1)
    model.insert_page(1, 1, 0)
    assert model.remaining_pages(0) == [0, 2]
    assert model.insert_remaining(0, 0) == 2
    assert model.entries[:3] == (SourcePage(0, 0), SourcePage(0, 2), SourcePage(0, 1))
    assert model.insert_remaining(len(model), 1) == 1
    assert model.entries[-1] == SourcePage(1, 1)
    assert model.insert_remaining(0, 1) == 0


def test_interleave_takes_pages_in_turns_and_skips_exhausted_sources(model):
    model.insert_blank(0)
    model.interleave_sources([1, 0])  # b has 2 pages, a has 3
    assert model.entries == (
        SourcePage(1, 0),
        SourcePage(0, 0),
        SourcePage(1, 1),
        SourcePage(0, 1),
        SourcePage(0, 2),
    )
    model.interleave_sources([0])
    assert model.entries == (SourcePage(0, 0), SourcePage(0, 1), SourcePage(0, 2))
    with pytest.raises(ValueError):
        model.interleave_sources([0, 0])


def test_build_without_pages_fails(model):
    with pytest.raises(ValueError):
        model.build()
