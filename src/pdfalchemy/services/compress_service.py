"""Running a compression in the background while a progress dialog shows it.

The PDF is compressed (see :mod:`pdfalchemy.core.compress`) on a worker
thread, so the window stays responsive and the user can cancel.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QEventLoop, Qt, QThread, Signal
from PySide6.QtWidgets import QProgressDialog, QWidget

from pdfalchemy.core.compress import (
    CompressionCancelled,
    CompressionResult,
    CompressionSettings,
    CompressionStep,
    compress_pdf,
)

#: Quick compressions finish without the progress dialog showing up.
_PROGRESS_DELAY_MS = 400


class _CompressionThread(QThread):
    progressed = Signal(object, int, int)

    def __init__(self, data: bytes, settings: CompressionSettings) -> None:
        super().__init__()
        self._data = data
        self._settings = settings
        self._cancelled = threading.Event()
        self.result: CompressionResult | None = None
        self.error: Exception | None = None

    def cancel(self) -> None:
        self._cancelled.set()

    @property
    def was_cancelled(self) -> bool:
        return self._cancelled.is_set()

    def run(self) -> None:
        try:
            self.result = compress_pdf(self._data, self._settings, self._report)
        except Exception as error:  # noqa: BLE001 - reported to the UI thread
            self.error = error

    def _report(self, step: CompressionStep, done: int, total: int) -> None:
        if self._cancelled.is_set():
            raise CompressionCancelled
        self.progressed.emit(step, done, total)


def step_text(step: CompressionStep, done: int, total: int) -> str:
    """What the progress dialog says the compression is doing."""
    if step is CompressionStep.IMAGES:
        return f"Compressing images ({min(done + 1, total)} of {total})..."
    if step is CompressionStep.WRITING:
        return "Optimizing the file structure..."
    return "Reading the document..."


def run_compression(
    parent: QWidget | None,
    title: str,
    data: bytes,
    settings: CompressionSettings,
) -> CompressionResult | None:
    """Compress ``data`` while showing progress; ``None`` if cancelled.

    ``title`` names the document (e.g. ``"a.pdf (2 of 3)"``). Raises what
    :func:`compress_pdf` raises, e.g.
    :class:`~pdfalchemy.core.compress.CompressionError`.
    """
    progress = QProgressDialog(f'Compressing "{title}"', "Cancel", 0, 0, parent)
    progress.setWindowTitle("Compress")
    progress.setWindowModality(Qt.WindowModality.WindowModal)
    progress.setAutoReset(False)
    progress.setAutoClose(False)
    progress.setMinimumWidth(360)
    progress.setMinimumDuration(_PROGRESS_DELAY_MS)

    def show_step(step: CompressionStep, done: int, total: int) -> None:
        if thread.was_cancelled:
            return
        progress.setLabelText(f'Compressing "{title}"\n{step_text(step, done, total)}')
        if total > 0:
            progress.setRange(0, total)
            progress.setValue(done)
        else:
            progress.setRange(0, 0)

    thread = _CompressionThread(data, settings)
    loop = QEventLoop()
    thread.progressed.connect(show_step)
    thread.finished.connect(loop.quit)
    # A cancelled compression stops at its next progress report.
    progress.canceled.connect(thread.cancel)
    thread.start()
    loop.exec()
    thread.wait()
    progress.deleteLater()
    if thread.was_cancelled:
        return None
    if thread.error is not None:
        raise thread.error
    return thread.result
