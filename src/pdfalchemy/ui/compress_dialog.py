"""The dialog asking how to compress a document (see ``core/compress.py``).

For several documents it is shown before each one, with the settings used
last; "Apply to all remaining documents" compresses the rest the same way
without asking again, and "Skip" leaves out just this document.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from pdfalchemy.core.compress import CompressionSettings, ImageLevel

_HEADER_MAX_WIDTH = 380

#: Option label and description per image level, in display order.
IMAGE_LEVEL_OPTIONS: tuple[tuple[ImageLevel, str, str], ...] = (
    (ImageLevel.NONE, "None", "Keep images as they are"),
    (
        ImageLevel.LOW,
        "Low",
        f"Up to {ImageLevel.LOW.max_dpi} DPI, high quality (good for printing)",
    ),
    (
        ImageLevel.MEDIUM,
        "Medium",
        f"Up to {ImageLevel.MEDIUM.max_dpi} DPI (good for screens and e-mail)",
    ),
    (
        ImageLevel.HIGH,
        "High",
        f"Up to {ImageLevel.HIGH.max_dpi} DPI, smallest file, lower image quality",
    ),
)

SIGNATURE_WARNING = (
    "This document is digitally signed. The signature won't be valid in "
    "the compressed copy."
)


class CompressChoice(Enum):
    COMPRESS = "compress"
    #: Leave out this document (only offered for several documents).
    SKIP = "skip"
    #: Stop: don't compress this or any of the remaining documents.
    CANCEL = "cancel"


@dataclass(frozen=True)
class CompressAnswer:
    choice: CompressChoice
    settings: CompressionSettings
    apply_to_remaining: bool = False


class CompressDialog(QDialog):
    """Lossless cleanup and image level for document ``position`` of ``count``."""

    def __init__(
        self,
        file_name: str,
        settings: CompressionSettings,
        parent: QWidget | None = None,
        *,
        position: int = 1,
        count: int = 1,
        signed: bool = False,
        apply_to_remaining: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("compressDialog")
        self.setWindowTitle("Compress")
        self.choice = CompressChoice.CANCEL

        header = QLabel(self)
        header.setObjectName("helpHeading")
        header.ensurePolished()
        header.setText(
            header.fontMetrics().elidedText(
                file_name, Qt.TextElideMode.ElideMiddle, _HEADER_MAX_WIDTH
            )
        )
        header.setToolTip(file_name)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(8)
        layout.addWidget(header)
        if count > 1:
            caption = QLabel(f"Document {position} of {count}", self)
            caption.setObjectName("helpCaption")
            layout.addWidget(caption)

        self.signature_warning: QLabel | None = None
        if signed:
            self.signature_warning = QLabel(SIGNATURE_WARNING, self)
            self.signature_warning.setObjectName("compressWarning")
            self.signature_warning.setWordWrap(True)
            layout.addWidget(self.signature_warning)

        layout.addSpacing(4)
        self.lossless_check = QCheckBox("Lossless cleanup", self)
        self.lossless_check.setChecked(settings.lossless)
        layout.addWidget(self.lossless_check)
        layout.addWidget(
            self._caption(
                "Removes unused and duplicate data and packs the file tighter. "
                "Pages look exactly the same."
            )
        )

        layout.addSpacing(4)
        images_heading = QLabel("Image compression", self)
        layout.addWidget(images_heading)
        self._level_group = QButtonGroup(self)
        self.level_buttons: dict[ImageLevel, QRadioButton] = {}
        for level, label, description in IMAGE_LEVEL_OPTIONS:
            button = QRadioButton(f"{label}  —  {description}", self)
            button.setChecked(level is settings.image_level)
            self._level_group.addButton(button)
            self.level_buttons[level] = button
            layout.addWidget(button)
        layout.addWidget(
            self._caption(
                "Images are reduced to at most this resolution at the size "
                "they're shown, and stored as JPEG."
            )
        )

        self.apply_all_check: QCheckBox | None = None
        if position < count:
            layout.addSpacing(4)
            self.apply_all_check = QCheckBox(
                f"Apply to all remaining documents ({count - position})", self
            )
            self.apply_all_check.setChecked(apply_to_remaining)
            layout.addWidget(self.apply_all_check)

        self.compress_button = QPushButton("Compress", self)
        self.compress_button.setDefault(True)
        self.compress_button.clicked.connect(
            lambda: self._finish(CompressChoice.COMPRESS)
        )
        cancel_button = QPushButton("Cancel", self)
        cancel_button.setObjectName("secondaryButton")
        cancel_button.clicked.connect(self.reject)
        button_row = QHBoxLayout()
        self.skip_button: QPushButton | None = None
        if count > 1:
            self.skip_button = QPushButton("Skip", self)
            self.skip_button.setObjectName("secondaryButton")
            self.skip_button.setToolTip("Don't compress this document")
            self.skip_button.clicked.connect(lambda: self._finish(CompressChoice.SKIP))
            button_row.addWidget(self.skip_button)
        button_row.addStretch(1)
        button_row.addWidget(cancel_button)
        button_row.addWidget(self.compress_button)
        layout.addSpacing(8)
        layout.addLayout(button_row)

        self.lossless_check.toggled.connect(self._update_compress_button)
        self._level_group.buttonToggled.connect(self._update_compress_button)
        self._update_compress_button()
        self.setFixedWidth(460)

    def _caption(self, text: str) -> QLabel:
        caption = QLabel(text, self)
        caption.setObjectName("helpCaption")
        caption.setWordWrap(True)
        return caption

    def settings(self) -> CompressionSettings:
        """The settings as currently chosen."""
        level = next(
            (lvl for lvl, button in self.level_buttons.items() if button.isChecked()),
            ImageLevel.NONE,
        )
        return CompressionSettings(self.lossless_check.isChecked(), level)

    def answer(self) -> CompressAnswer:
        return CompressAnswer(
            self.choice,
            self.settings(),
            self.apply_all_check is not None and self.apply_all_check.isChecked(),
        )

    def _update_compress_button(self) -> None:
        self.compress_button.setEnabled(self.settings().does_anything)

    def _finish(self, choice: CompressChoice) -> None:
        self.choice = choice
        self.accept()


def ask_compression_settings(
    parent: QWidget | None,
    file_name: str,
    settings: CompressionSettings,
    *,
    position: int = 1,
    count: int = 1,
    signed: bool = False,
    apply_to_remaining: bool = False,
) -> CompressAnswer:
    """Show the :class:`CompressDialog` and return what the user chose."""
    dialog = CompressDialog(
        file_name,
        settings,
        parent,
        position=position,
        count=count,
        signed=signed,
        apply_to_remaining=apply_to_remaining,
    )
    dialog.exec()
    answer = dialog.answer()
    dialog.deleteLater()
    return answer
