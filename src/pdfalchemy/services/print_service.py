"""Printing PDF documents through the native Windows print dialog.

:func:`print_document` prints one document as one print job: it asks for the
settings (printer, pages, copies, ...) with the system print dialog, then
renders the chosen pages from the document's PDF bytes, so unsaved edits and
merges print as shown. Pages are drawn as images of at most
:data:`MAX_RENDER_DPI`, scaled to fit the printable area and turned by 90°
when that fits them larger (e.g. landscape pages on portrait paper). Copies
and collation are left to the printer driver.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QIODevice,
    QPointF,
    QRectF,
    QSize,
    QSizeF,
    Qt,
)
from PySide6.QtGui import QPageRanges, QPainter
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPrintSupport import QAbstractPrintDialog, QPrintDialog, QPrinter
from PySide6.QtWidgets import QDialog, QProgressDialog, QWidget

#: Pages are rendered at no more than this resolution (and scaled up to the
#: printer's), which keeps an A4 page image around 35 MB.
MAX_RENDER_DPI = 300

#: The progress dialog only shows up for jobs taking longer than this (ms).
_PROGRESS_DELAY_MS = 500

_DialogOption = QAbstractPrintDialog.PrintDialogOption


class PrintError(Exception):
    """A document could not be printed; ``str()`` is the reason."""


def create_printer() -> QPrinter:
    """A printer for the system's default print device, at its full resolution."""
    return QPrinter(QPrinter.PrinterMode.HighResolution)


def print_document(
    parent: QWidget | None,
    printer: QPrinter,
    title: str,
    data: bytes,
    current_page: int | None = None,
) -> bool:
    """Ask for print settings and print the PDF ``data`` as one job.

    ``title`` names the print job; ``current_page`` (0-based) enables the
    dialog's "Current page" choice. The printer keeps the chosen settings
    (except the page range) for the next document. Returns ``False`` if the
    user cancelled; raises :class:`PrintError` on failure.
    """
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    document = QPdfDocument()
    try:
        document.load(buffer)
        page_count = document.pageCount()
        if document.error() != QPdfDocument.Error.None_ or page_count <= 0:
            raise PrintError("The document could not be read for printing.")
        printer.setDocName(title)
        if not ask_print_settings(
            parent, printer, page_count, current_page is not None
        ):
            return False
        pages = pages_to_print(printer, page_count, current_page)
        return _print_pages(parent, printer, document, pages, title)
    finally:
        document.close()


def ask_print_settings(
    parent: QWidget | None,
    printer: QPrinter,
    page_count: int,
    has_current_page: bool,
) -> bool:
    """Show the print dialog for a ``page_count``-page document.

    It starts with "All pages" selected. Returns whether the user chose to
    print.
    """
    if printer.outputFormat() != QPrinter.OutputFormat.NativeFormat:
        # The native dialog only works with a system printer.
        raise PrintError("No printer is installed.")
    printer.setPrintRange(QPrinter.PrintRange.AllPages)
    printer.setPageRanges(QPageRanges())
    dialog = QPrintDialog(printer, parent)
    dialog.setOptions(
        _DialogOption.PrintPageRange
        | _DialogOption.PrintCollateCopies
        | _DialogOption.PrintShowPageSize
    )
    dialog.setOption(_DialogOption.PrintCurrentPage, has_current_page)
    dialog.setMinMax(1, page_count)
    dialog.setFromTo(1, page_count)
    try:
        return dialog.exec() == QDialog.DialogCode.Accepted
    finally:
        dialog.deleteLater()


def pages_to_print(
    printer: QPrinter, page_count: int, current_page: int | None = None
) -> list[int]:
    """0-based indices of the pages chosen in the print dialog, in print order."""
    ranges = printer.pageRanges()
    match printer.printRange():
        case QPrinter.PrintRange.CurrentPage if current_page is not None:
            pages = [current_page]
        case QPrinter.PrintRange.PageRange if not ranges.isEmpty():
            pages = [page for page in range(page_count) if ranges.contains(page + 1)]
        case _:
            pages = list(range(page_count))
    if printer.pageOrder() == QPrinter.PageOrder.LastPageFirst:
        pages.reverse()
    return pages


def fit_page(page: QSizeF, area: QSizeF) -> tuple[QRectF, bool]:
    """Where a ``page``-sized page goes in ``area``: as large as fits, centred.

    Returns the rect it covers in ``area`` and whether it is turned by 90°,
    which it only is if that makes it larger.
    """
    if page.isEmpty() or area.isEmpty():
        return QRectF(QPointF(0, 0), area), False

    def scale(width: float, height: float) -> float:
        return min(area.width() / width, area.height() / height)

    upright = scale(page.width(), page.height())
    turned = scale(page.height(), page.width())
    rotated = turned > upright * (1 + 1e-6)
    if rotated:
        size = QSizeF(page.height(), page.width()) * turned
    else:
        size = page * upright
    origin = QPointF(
        (area.width() - size.width()) / 2, (area.height() - size.height()) / 2
    )
    return QRectF(origin, size), rotated


def _print_pages(
    parent: QWidget | None,
    printer: QPrinter,
    document: QPdfDocument,
    pages: list[int],
    title: str,
) -> bool:
    """Print ``pages`` of ``document``; ``False`` if cancelled in the progress dialog."""
    if not pages:
        return True
    progress = QProgressDialog(
        f'Printing "{title}"...', "Cancel", 0, len(pages), parent
    )
    progress.setWindowTitle("Print")
    progress.setWindowModality(Qt.WindowModality.WindowModal)
    progress.setMinimumDuration(_PROGRESS_DELAY_MS)
    painter = QPainter()
    if not painter.begin(printer):
        progress.deleteLater()
        raise PrintError("The printer could not be started.")
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area = printer.pageRect(QPrinter.Unit.DevicePixel).size()
        render_scale = min(1.0, MAX_RENDER_DPI / max(printer.resolution(), 1))
        for count, page in enumerate(pages):
            progress.setValue(count)
            if progress.wasCanceled():
                printer.abort()
                return False
            if count and not printer.newPage():
                raise PrintError("The printer stopped accepting pages.")
            _draw_page(painter, document, page, area, render_scale)
        progress.setValue(len(pages))
        return True
    finally:
        painter.end()
        progress.deleteLater()


def _draw_page(
    painter: QPainter,
    document: QPdfDocument,
    page: int,
    area: QSizeF,
    render_scale: float,
) -> None:
    target, rotated = fit_page(document.pagePointSize(page), area)
    # The page's own (unturned) size on paper, in device pixels.
    if rotated:
        width, height = target.height(), target.width()
    else:
        width, height = target.width(), target.height()
    image = document.render(
        page,
        QSize(
            max(1, round(width * render_scale)), max(1, round(height * render_scale))
        ),
    )
    painter.save()
    painter.translate(target.center())
    if rotated:
        painter.rotate(-90)
    painter.drawImage(QRectF(-width / 2, -height / 2, width, height), image)
    painter.restore()
