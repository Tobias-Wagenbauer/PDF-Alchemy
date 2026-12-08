"""Help → About PDF Alchemy: version, project links, license and system info."""

from __future__ import annotations

import platform

import pypdf
import PySide6
from PySide6.QtCore import QSysInfo, Qt, QTimer, qVersion
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pdfalchemy import __version__
from pdfalchemy.paths import APP_ICON_PATH
from pdfalchemy.ui.theme import Colors

APP_NAME = "PDF Alchemy"
DESCRIPTION = (
    "A free, open-source Windows desktop app for viewing and editing PDF files."
)
COPYRIGHT = "© 2026 Tobias Wagenbauer"
WEBSITE_URL = "https://github.com/Tobias-Wagenbauer/PDF-Alchemy"
ISSUES_URL = f"{WEBSITE_URL}/issues"
LICENSE_URL = f"{WEBSITE_URL}/blob/main/LICENSE"
AI_NOTE = (
    "Developed with AI assistance: written largely by an AI assistant, "
    "directed and reviewed by Tobias Wagenbauer. Expect rough edges, and "
    "double-check results before relying on them for anything important."
)
_ICON_SIZE = 64
_COPIED_FEEDBACK_MS = 1500


def system_info() -> list[tuple[str, str]]:
    """``(name, version)`` of the app and the software it runs on, for bug reports."""
    return [
        (APP_NAME, __version__),
        ("Python", platform.python_version()),
        ("Qt", qVersion()),
        ("PySide6", PySide6.__version__),
        ("pypdf", pypdf.__version__),
        ("Operating system", QSysInfo.prettyProductName()),
    ]


def _link(url: str, text: str) -> str:
    return f'<a href="{url}" style="color: {Colors.ACCENT_HOVER};">{text}</a>'


class AboutDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("aboutDialog")
        self.setWindowTitle(f"About {APP_NAME}")

        icon = QLabel(self)
        icon.setPixmap(
            QPixmap(str(APP_ICON_PATH)).scaled(
                _ICON_SIZE,
                _ICON_SIZE,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        name = QLabel(APP_NAME, self)
        name.setObjectName("aboutAppName")
        version = QLabel(f"Version {__version__}", self)
        version.setObjectName("helpCaption")
        version.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        title_column = QVBoxLayout()
        title_column.setSpacing(0)
        title_column.addStretch(1)
        title_column.addWidget(name)
        title_column.addWidget(version)
        title_column.addStretch(1)
        title_row = QHBoxLayout()
        title_row.setSpacing(16)
        title_row.addWidget(icon)
        title_row.addLayout(title_column, 1)

        description = QLabel(DESCRIPTION, self)
        description.setWordWrap(True)
        legal = QLabel(
            f"{COPYRIGHT}<br>Released under the {_link(LICENSE_URL, 'MIT License')}.",
            self,
        )
        links = QLabel(
            f"{_link(WEBSITE_URL, 'Website (GitHub)')}"
            f"&nbsp;&nbsp;·&nbsp;&nbsp;{_link(ISSUES_URL, 'Report a bug')}",
            self,
        )
        for label in (legal, links):
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setOpenExternalLinks(True)
        ai_note = QLabel(AI_NOTE, self)
        ai_note.setObjectName("helpCaption")
        ai_note.setWordWrap(True)

        divider = QFrame(self)
        divider.setObjectName("helpDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        system_heading = QLabel("System information", self)
        system_heading.setObjectName("helpHeading")
        self.system_info_label = QLabel(
            "<br>".join(
                f'<span style="color: {Colors.TEXT_SECONDARY};">{key}:</span> {value}'
                for key, value in system_info()
            ),
            self,
        )
        self.system_info_label.setTextFormat(Qt.TextFormat.RichText)
        self.system_info_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        self.copy_button = QPushButton("Copy system info", self)
        self.copy_button.setObjectName("secondaryButton")
        self.copy_button.setToolTip("Copy the versions above, e.g. for a bug report")
        self.copy_button.clicked.connect(self.copy_system_info)
        self._copied_timer = QTimer(self)
        self._copied_timer.setSingleShot(True)
        self._copied_timer.setInterval(_COPIED_FEEDBACK_MS)
        self._copied_timer.timeout.connect(self._reset_copy_button)
        close_button = QPushButton("Close", self)
        close_button.setDefault(True)
        close_button.clicked.connect(self.accept)
        button_row = QHBoxLayout()
        button_row.addWidget(self.copy_button)
        button_row.addStretch(1)
        button_row.addWidget(close_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 16)
        layout.setSpacing(12)
        layout.addLayout(title_row)
        layout.addWidget(description)
        layout.addWidget(legal)
        layout.addWidget(links)
        layout.addWidget(ai_note)
        layout.addWidget(divider)
        layout.addWidget(system_heading)
        layout.addWidget(self.system_info_label)
        layout.addSpacing(8)
        layout.addLayout(button_row)
        self.setFixedWidth(440)

    def copy_system_info(self) -> None:
        QGuiApplication.clipboard().setText(
            "\n".join(f"{key}: {value}" for key, value in system_info())
        )
        self.copy_button.setText("Copied")
        self._copied_timer.start()

    def _reset_copy_button(self) -> None:
        self.copy_button.setText("Copy system info")
