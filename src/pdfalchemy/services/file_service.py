"""File open/save dialogs and related path utilities.

Qt dialogs are used here (rather than a lower-level Windows API) because
QFileDialog already renders as the native Windows file picker while staying
cross-platform; this keeps the only Qt-specific "OS integration" concern
isolated to the services layer instead of leaking into ui/ widgets.
"""

from __future__ import annotations

from PySide6.QtWidgets import QFileDialog, QWidget

#: Filter string shown in the native file-open dialog, restricting selection
#: to PDF files (with an "All files" fallback).
PDF_FILE_FILTER = "PDF Files (*.pdf);;All Files (*)"


def prompt_open_pdf_paths(parent: QWidget | None = None) -> list[str]:
    """Show the native file-open dialog, filtered to PDF files.

    Several files can be selected at once. Returns the selected file paths,
    or an empty list if the user cancelled.
    """
    file_paths, _selected_filter = QFileDialog.getOpenFileNames(
        parent,
        "Open PDF",
        "",
        PDF_FILE_FILTER,
    )
    return file_paths
