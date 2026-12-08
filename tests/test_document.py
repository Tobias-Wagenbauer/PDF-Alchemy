"""Unit tests for core/document.py: in-memory editing and atomic saving."""

from __future__ import annotations

import os
import stat
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from pdfalchemy.core.document import PdfDocument


def _rotate_first_page(writer):
    writer.pages[0].rotate(90)


def _rotation(data: bytes) -> int:
    return PdfReader(BytesIO(data)).pages[0].rotation


@pytest.fixture
def pdf_path(tmp_path):
    path = tmp_path / "doc.pdf"
    pdf = canvas.Canvas(str(path))
    pdf.drawString(100, 700, "hello")
    pdf.showPage()
    pdf.save()
    return str(path)


def test_apply_changes_memory_only_until_saved(pdf_path):
    original = Path(pdf_path).read_bytes()
    document = PdfDocument.open(pdf_path)
    assert not document.is_modified

    document.apply(_rotate_first_page)
    assert document.is_modified
    assert _rotation(document.data) == 90
    assert Path(pdf_path).read_bytes() == original

    document.save()
    assert not document.is_modified
    assert _rotation(Path(pdf_path).read_bytes()) == 90


def test_failed_edit_leaves_document_unchanged(pdf_path):
    document = PdfDocument.open(pdf_path)
    before = document.data

    def broken(writer):
        writer.pages[0].rotate(90)
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        document.apply(broken)
    assert document.data == before
    assert not document.is_modified


def test_save_to_new_path_moves_the_document_there(pdf_path, tmp_path):
    document = PdfDocument.open(pdf_path)
    document.apply(_rotate_first_page)
    target = str(tmp_path / "renamed.pdf")

    document.save(target)
    assert document.file_path == target
    assert not document.is_modified
    assert _rotation(Path(target).read_bytes()) == 90
    assert _rotation(Path(pdf_path).read_bytes()) == 0


def test_save_copy_keeps_path_and_unsaved_state(pdf_path, tmp_path):
    document = PdfDocument.open(pdf_path)
    document.apply(_rotate_first_page)
    copy = str(tmp_path / "copy.pdf")

    document.save_copy(copy)
    assert document.file_path == pdf_path
    assert document.is_modified
    assert Path(copy).read_bytes() == document.data


def test_unmodified_save_copy_is_byte_identical(pdf_path, tmp_path):
    copy = tmp_path / "copy.pdf"
    PdfDocument.open(pdf_path).save_copy(str(copy))
    assert copy.read_bytes() == Path(pdf_path).read_bytes()


def test_save_without_any_path_is_an_error():
    document = PdfDocument(b"%PDF-1.4")
    with pytest.raises(ValueError):
        document.save()


def test_failed_save_keeps_target_and_leaves_no_temp_file(pdf_path, tmp_path):
    original = Path(pdf_path).read_bytes()
    document = PdfDocument.open(pdf_path)
    document.apply(_rotate_first_page)
    os.chmod(pdf_path, stat.S_IREAD)
    try:
        with pytest.raises(PermissionError):
            document.save()
    finally:
        os.chmod(pdf_path, stat.S_IREAD | stat.S_IWRITE)

    assert document.is_modified
    assert Path(pdf_path).read_bytes() == original
    assert sorted(p.name for p in tmp_path.iterdir()) == ["doc.pdf"]


@pytest.mark.skipif(os.name != "nt", reason="Windows locks files open elsewhere")
def test_save_over_a_file_locked_by_another_program_cleans_up(pdf_path, tmp_path):
    document = PdfDocument.open(pdf_path)
    document.apply(_rotate_first_page)

    # Held open without delete sharing, like a file open in another program.
    with open(pdf_path, "rb"), pytest.raises(PermissionError):
        document.save()

    assert document.is_modified
    assert _rotation(Path(pdf_path).read_bytes()) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["doc.pdf"]
