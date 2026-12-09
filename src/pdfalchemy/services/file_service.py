"""File open/save dialogs and related path utilities.

Qt dialogs are used here (rather than a lower-level Windows API) because
QFileDialog already renders as the native Windows file picker while staying
cross-platform; this keeps the only Qt-specific "OS integration" concern
isolated to the services layer instead of leaking into ui/ widgets.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QProcess, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QWidget

_PDF_FILTER = "PDF Files (*.pdf)"

#: Filter string shown in the native file dialogs, restricting selection
#: to PDF files (with an "All files" fallback).
PDF_FILE_FILTER = f"{_PDF_FILTER};;All Files (*)"


def prompt_open_pdf_paths(
    parent: QWidget | None = None, directory: str = ""
) -> list[str]:
    """Show the native file-open dialog, filtered to PDF files.

    The dialog starts in ``directory`` (Qt's default when empty). Several
    files can be selected at once. Returns the selected file paths, or an
    empty list if the user cancelled.
    """
    file_paths, _selected_filter = QFileDialog.getOpenFileNames(
        parent,
        "Open PDF",
        directory,
        PDF_FILE_FILTER,
    )
    return file_paths


def prompt_save_pdf_path(
    parent: QWidget | None, title: str, suggested_path: str
) -> str:
    """Show the native file-save dialog, starting at ``suggested_path``.

    The dialog itself asks before overwriting an existing file. With the PDF
    filter selected, a missing ``.pdf`` extension is added. Returns the
    chosen path, or ``""`` if the user cancelled.
    """
    file_path, selected_filter = QFileDialog.getSaveFileName(
        parent, title, suggested_path, PDF_FILE_FILTER
    )
    if file_path and selected_filter == _PDF_FILTER:
        file_path = with_pdf_suffix(file_path)
    return file_path


def with_pdf_suffix(file_path: str) -> str:
    """``file_path`` with ``.pdf`` appended unless it already ends with it."""
    if Path(file_path).suffix.lower() == ".pdf":
        return file_path
    return f"{file_path}.pdf"


def in_directory(suggested_path: str, directory: str) -> str:
    """``suggested_path`` placed in ``directory`` if it has no folder of its own."""
    if not directory or Path(suggested_path).parent != Path("."):
        return suggested_path
    return str(Path(directory) / suggested_path)


def copy_path_suggestion(file_path: str | None) -> str:
    """Suggested path for "Save a Copy": ``name - Copy.pdf`` next to the original."""
    if not file_path:
        return "Copy.pdf"
    path = Path(file_path)
    return str(path.with_name(f"{path.stem} - Copy{path.suffix or '.pdf'}"))


def compressed_path_suggestion(file_path: str) -> str:
    """Suggested path for a compressed copy: ``name_compressed.pdf`` beside it."""
    path = Path(file_path)
    return str(path.with_name(f"{path.stem}_compressed{path.suffix or '.pdf'}"))


def show_in_explorer(file_path: str) -> None:
    """Open the file's folder in Explorer with the file selected.

    If the file is gone, its folder is opened (if that still exists).
    """
    native_path = os.path.normpath(os.path.abspath(file_path))
    if os.path.exists(native_path) and os.name == "nt":
        process = QProcess()
        process.setProgram("explorer.exe")
        # Explorer needs exactly `/select,"path"`, which Qt's own argument
        # quoting wouldn't produce for paths with spaces.
        process.setNativeArguments(f'/select,"{native_path}"')
        process.startDetached()
        return
    folder = os.path.dirname(native_path)
    if os.path.isdir(folder):
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
