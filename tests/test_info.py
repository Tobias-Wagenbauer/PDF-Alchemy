"""Unit tests for core/info.py: document details read from a PDF's bytes."""

from __future__ import annotations

import datetime
from io import BytesIO

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions
from reportlab.lib.pagesizes import A4, landscape, letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from pdfalchemy.core.document import PdfDocument
from pdfalchemy.core.info import (
    SignatureState,
    parse_pdf_date,
    read_document_info,
)


def text_pdf(**metadata: str) -> bytes:
    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4)
    if "title" in metadata:
        pdf.setTitle(metadata["title"])
    if "author" in metadata:
        pdf.setAuthor(metadata["author"])
    pdf.drawString(100, 700, "Page one")
    pdf.showPage()
    pdf.setPageSize(landscape(letter))
    pdf.drawString(100, 300, "Page two")
    pdf.showPage()
    pdf.save()
    return output.getvalue()


def _scanned_page_pdf() -> bytes:
    """One page with an image and one with text (reportlab lists fonts on both)."""
    image = BytesIO()
    Image.new("RGB", (40, 40), "white").save(image, "PNG")
    image.seek(0)
    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4)
    pdf.drawImage(ImageReader(image), 0, 0, 200, 200)
    pdf.showPage()
    pdf.drawString(100, 700, "OCR text")
    pdf.showPage()
    pdf.save()
    return output.getvalue()


def test_reads_version_sizes_text_and_metadata():
    info = read_document_info(text_pdf(title="Report", author="Ann"))

    assert info.pdf_version == "1.3"
    assert info.page_count == 2
    assert info.page_sizes == (("A4 portrait", 1), ("Letter landscape", 1))
    assert (info.text_pages, info.image_only_pages) == (2, 0)
    assert (info.title, info.author) == ("Report", "Ann")
    assert info.created is not None and info.created.tzinfo is not None
    assert info.encryption is None
    assert info.signatures == ()


def test_pages_with_only_images_count_as_scanned():
    info = read_document_info(_scanned_page_pdf())

    assert (info.text_pages, info.image_only_pages) == (1, 1)


def test_encryption_algorithm_and_restrictions():
    writer = PdfWriter(clone_from=PdfReader(BytesIO(text_pdf())))
    writer.encrypt(
        "", "owner", permissions_flag=UserAccessPermissions.PRINT, algorithm="AES-256"
    )
    output = BytesIO()
    writer.write(output)

    encryption = read_document_info(output.getvalue()).encryption

    assert encryption is not None
    assert encryption.algorithm == "AES-256"
    assert "printing" not in encryption.restrictions
    assert {"editing", "copying"} <= set(encryption.restrictions)


def test_signature_signer_time_and_state(sign_pdf):
    signed = sign_pdf(text_pdf())

    (signature,) = read_document_info(signed).signatures

    assert signature.field_name == "Signature1"
    assert signature.signer == "Jane Doe"
    assert signature.signed_at is not None
    assert not signature.is_timestamp
    assert signature.state == SignatureState.COVERS_DOCUMENT
    # Something appended after signing (like an incremental update).
    appended = signed + b"\n% later revision\n"
    assert read_document_info(appended).signatures[0].state == (
        SignatureState.CHANGED_AFTER
    )


def test_edits_rewrite_the_file_and_break_signatures(sign_pdf):
    document = PdfDocument(sign_pdf(text_pdf()), "signed.pdf")
    document.apply(lambda writer: writer.pages[0].rotate(90))

    (signature,) = read_document_info(document.data).signatures

    assert signature.state == SignatureState.BROKEN


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "D:20261209154300+01'00'",
            datetime.datetime(
                2026,
                12,
                9,
                15,
                43,
                tzinfo=datetime.timezone(datetime.timedelta(hours=1)),
            ),
        ),
        (
            "D:20261209154300Z",
            datetime.datetime(2026, 12, 9, 15, 43, tzinfo=datetime.UTC),
        ),
        ("D:2026", datetime.datetime(2026, 1, 1)),
        ("D:20261399", None),
        ("garbage", None),
    ],
)
def test_parse_pdf_date(text, expected):
    assert parse_pdf_date(text) == expected
