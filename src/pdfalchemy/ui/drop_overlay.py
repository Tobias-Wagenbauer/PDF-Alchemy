"""Dropping PDF files onto the window: which files a drag carries, and the
overlay shown over the window while they're dragged over it."""

from __future__ import annotations

import os

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


def dropped_files(mime: QMimeData) -> tuple[list[str], int]:
    """The PDF files a drag carries, and how many other items it carries.

    Only local files ending in ``.pdf`` (any case) count as PDFs; folders,
    other files and non-local URLs are counted as skipped. Duplicates are
    dropped, keeping the first occurrence.
    """
    pdfs: list[str] = []
    skipped = 0
    for url in mime.urls() if mime.hasUrls() else []:
        path = url.toLocalFile() if url.isLocalFile() else ""
        if path and path.lower().endswith(".pdf") and os.path.isfile(path):
            path = os.path.normpath(path)
            if path not in pdfs:
                pdfs.append(path)
        else:
            skipped += 1
    return pdfs, skipped


class DropOverlay(QWidget):
    """Covers the window while PDFs are dragged over it, saying what a drop does.

    It ignores the mouse, so drag events keep going to the widgets below.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dropOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self.heading_label = QLabel(self)
        self.heading_label.setObjectName("dropOverlayHeading")
        self.heading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle_label = QLabel(self)
        self.subtitle_label.setObjectName("dropOverlaySubtitle")
        self.subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        frame = QFrame(self)
        frame.setObjectName("dropOverlayFrame")
        frame_layout = QVBoxLayout(frame)
        frame_layout.addStretch(1)
        frame_layout.addWidget(self.heading_label)
        frame_layout.addWidget(self.subtitle_label)
        frame_layout.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.addWidget(frame)
        self.hide()

    def show_for(self, pdfs: list[str], skipped: int) -> None:
        """Show the overlay over the whole parent for a drag of ``pdfs``."""
        if len(pdfs) == 1:
            self.heading_label.setText(f"Drop to open {os.path.basename(pdfs[0])}")
        else:
            self.heading_label.setText(f"Drop to open {len(pdfs)} PDFs")
        if skipped:
            noun = "item that isn't a PDF" if skipped == 1 else "items that aren't PDFs"
            self.subtitle_label.setText(f"{skipped} {noun} will be skipped")
        self.subtitle_label.setVisible(bool(skipped))
        parent = self.parentWidget()
        if parent is not None:
            self.setGeometry(parent.rect())
        self.raise_()
        self.show()
