"""Compressing PDFs (``core/compress.py``): lossless cleanup and image levels."""

from __future__ import annotations

import functools
import random
from io import BytesIO

import pikepdf
import pytest
from PIL import Image, ImageFilter
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from pdfalchemy.core.compress import (
    CompressionCancelled,
    CompressionError,
    CompressionSettings,
    CompressionStep,
    ImageLevel,
    compress_pdf,
)
from pdfalchemy.core.info import read_signatures

IMAGE_PIXELS = 1600
#: The image is drawn 4 inches wide/high, i.e. at 400 DPI.
IMAGE_INCHES = 4


def text_pdf(pages: int = 5) -> bytes:
    """Text pages with uncompressed content streams."""
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pageCompression=0)
    for page in range(pages):
        for line in range(40):
            pdf.drawString(50, 780 - line * 18, f"Page {page + 1} line {line} alchemy")
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


@functools.cache
def photo() -> Image.Image:
    random.seed(1)
    noise = random.randbytes(IMAGE_PIXELS * IMAGE_PIXELS * 3)
    image = Image.frombytes("RGB", (IMAGE_PIXELS, IMAGE_PIXELS), noise)
    return image.filter(ImageFilter.GaussianBlur(2))


def image_pdf(picture: Image.Image | None = None) -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    side = IMAGE_INCHES * 72
    pdf.drawImage(ImageReader(picture or photo()), 72, 300, width=side, height=side)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def image_sizes(data: bytes) -> list[tuple[int, int]]:
    return [
        image.image.size
        for page in PdfReader(BytesIO(data)).pages
        for image in page.images
    ]


def test_lossless_cleanup_shrinks_and_keeps_the_text():
    data = text_pdf()

    result = compress_pdf(data, CompressionSettings(True, ImageLevel.NONE))

    assert result.original_size == len(data)
    assert result.is_smaller
    assert result.saved_fraction > 0.5
    before, after = PdfReader(BytesIO(data)), PdfReader(BytesIO(result.data))
    assert [p.extract_text() for p in after.pages] == [
        p.extract_text() for p in before.pages
    ]


@pytest.mark.parametrize(
    ("level", "pixels"),
    [
        (ImageLevel.LOW, 300 * IMAGE_INCHES),
        (ImageLevel.MEDIUM, 150 * IMAGE_INCHES),
        (ImageLevel.HIGH, 96 * IMAGE_INCHES),
    ],
)
def test_image_levels_downsample_to_their_resolution_at_the_shown_size(level, pixels):
    data = image_pdf()

    result = compress_pdf(data, CompressionSettings(False, level))

    assert image_sizes(result.data) == [(pixels, pixels)]
    assert result.compressed_size < len(data) / 4


def test_images_shown_at_a_low_resolution_keep_their_size():
    # 80 px over 4 inches is 20 DPI, below every level.
    data = image_pdf(photo().resize((80, 80)))

    result = compress_pdf(data, CompressionSettings(False, ImageLevel.HIGH))

    assert image_sizes(result.data) == [(80, 80)]


def test_lossless_cleanup_stores_identical_images_once():
    single = image_pdf()
    writer = PdfWriter()
    for _copy in range(2):
        # Separate readers, so each copy of the image is its own object.
        writer.append(PdfReader(BytesIO(single)))
    buffer = BytesIO()
    writer.write(buffer)

    result = compress_pdf(buffer.getvalue(), CompressionSettings(True, ImageLevel.NONE))

    with pikepdf.open(BytesIO(result.data)) as pdf:
        images = {
            image.objgen
            for page in pdf.pages
            for image in page.obj.Resources.XObject.values()
        }
    assert len(images) == 1
    assert result.compressed_size < len(single) * 1.2


def test_an_encrypted_pdf_stays_encrypted():
    writer = PdfWriter(clone_from=PdfReader(BytesIO(text_pdf())))
    writer.encrypt(user_password="", owner_password="owner", algorithm="AES-256")
    buffer = BytesIO()
    writer.write(buffer)

    result = compress_pdf(buffer.getvalue(), CompressionSettings(True, ImageLevel.NONE))

    with pikepdf.open(BytesIO(result.data)) as pdf:
        assert pdf.is_encrypted


def test_progress_reports_each_step_and_can_cancel():
    steps = []
    compress_pdf(
        image_pdf(),
        CompressionSettings(True, ImageLevel.MEDIUM),
        lambda step, done, total: steps.append((step, done, total)),
    )
    assert steps[0][0] is CompressionStep.READING
    assert (CompressionStep.IMAGES, 1, 1) in steps
    assert steps[-1] == (CompressionStep.WRITING, 100, 100)

    def cancel(step, _done, _total):
        if step is CompressionStep.WRITING:
            raise CompressionCancelled

    with pytest.raises(CompressionCancelled):
        compress_pdf(text_pdf(), CompressionSettings(), cancel)


def test_unreadable_data_raises_a_compression_error():
    with pytest.raises(CompressionError):
        compress_pdf(b"not a pdf", CompressionSettings())


def test_signatures_are_detected_in_the_data_to_compress(sign_pdf):
    data = text_pdf(1)
    assert read_signatures(data) == ()
    assert len(read_signatures(sign_pdf(data))) == 1
