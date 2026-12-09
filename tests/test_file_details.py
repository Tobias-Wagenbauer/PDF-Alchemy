"""The sidebar's file details through ``MainWindow``: content, groups, actions."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication, QMessageBox
from reportlab.pdfgen import canvas

from pdfalchemy.core.info import format_size
from pdfalchemy.ui import main_window
from pdfalchemy.ui.main_window import MainWindow
from pdfalchemy.ui.sidebar.details_section import (
    UNSAVED_SIGNATURE_WARNING,
    ElidedLabel,
)


def _pdf(title: str) -> bytes:
    output = BytesIO()
    pdf = canvas.Canvas(output)
    pdf.setTitle(title)
    pdf.drawString(100, 700, title)
    pdf.showPage()
    pdf.save()
    return output.getvalue()


@pytest.fixture
def pdf_paths(tmp_path, sign_pdf):
    plain = tmp_path / "plain report.pdf"
    plain.write_bytes(_pdf("Report"))
    signed = tmp_path / "signed.pdf"
    signed.write_bytes(sign_pdf(_pdf("Contract")))
    return str(plain), str(signed)


def _show(qtbot, window: MainWindow) -> MainWindow:
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    return window


@pytest.fixture
def window(qtbot):
    return _show(qtbot, MainWindow())


def _groups(window):
    return window._sidebar._details.groups


def _rows(window, key: str) -> dict[str, str]:
    return dict(_groups(window)[key].rows_text())


def _details_shown(window) -> bool:
    return window._sidebar._details_area.isVisibleTo(window._sidebar)


def test_details_follow_the_current_tab(window, pdf_paths):
    plain, signed = pdf_paths
    assert not _details_shown(window)

    window.open_path(plain)
    assert _details_shown(window)
    file_rows = _rows(window, "file")
    assert file_rows["Name"] == "plain report.pdf"
    assert file_rows["Folder"] == str(Path(plain).parent)
    assert file_rows["Size"] == format_size(Path(plain).stat().st_size)
    assert file_rows["Status"] == "Saved"
    assert _rows(window, "metadata")["Title"] == "Report"
    assert _rows(window, "security")["Signatures"] == "None"

    window.open_path(signed)
    assert _rows(window, "file")["Name"] == "signed.pdf"
    security = _rows(window, "security")
    assert security["Signatures"] == "1 (not verified)"
    assert security["Signed by"] == "Jane Doe"

    window._tabs.open_merge([0, 1])
    assert not _details_shown(window)
    window._tabs.tab_bar.setCurrentIndex(0)
    assert _details_shown(window)
    assert _rows(window, "file")["Name"] == "plain report.pdf"

    window._ask_save_changes = lambda _content: QMessageBox.StandardButton.Discard
    window._close_tabs([0, 1, 2])
    assert not _details_shown(window)


def test_expanded_groups_are_shared_by_tabs_and_remembered(
    qtbot, monkeypatch, tmp_path, pdf_paths
):
    settings_path = str(tmp_path / "settings.ini")
    monkeypatch.setattr(
        MainWindow,
        "_settings",
        lambda _self: QSettings(settings_path, QSettings.Format.IniFormat),
    )
    first = _show(qtbot, MainWindow())
    for path in pdf_paths:
        first.open_path(path)
    groups = _groups(first)
    assert first._sidebar.expanded_details_groups() == ["file", "security"]

    qtbot.mouseClick(groups["file"].header, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(groups["metadata"].header, Qt.MouseButton.LeftButton)
    first._tabs.tab_bar.setCurrentIndex(0)

    assert first._sidebar.expanded_details_groups() == ["metadata", "security"]
    assert not groups["file"].body.isVisibleTo(groups["file"])
    assert groups["metadata"].body.isVisibleTo(groups["metadata"])

    # A later window (i.e. the next app start) expands the same groups.
    second = _show(qtbot, MainWindow())
    assert second._sidebar.expanded_details_groups() == ["metadata", "security"]


def test_unsaved_edits_to_a_signed_document_warn(window, pdf_paths):
    window.open_path(pdf_paths[1])
    security = _groups(window)["security"]
    assert not security.header.property("attention")

    window._tabs.current_viewer().apply_edit(lambda w: w.pages[0].rotate(90))

    assert ("", UNSAVED_SIGNATURE_WARNING) in security.rows_text()
    assert security.header.property("attention")
    assert _rows(window, "file")["Status"] == "Unsaved changes"

    # Once saved, the rewritten file's signature is reported broken.
    window._handle_save()
    rows = security.rows_text()
    assert ("", UNSAVED_SIGNATURE_WARNING) not in rows
    assert any(value.startswith("Broken") for label, value in rows if not label)
    assert _rows(window, "file")["Status"] == "Saved"


def test_clicking_the_folder_shows_the_file_in_explorer(
    qtbot, monkeypatch, window, pdf_paths
):
    revealed: list[str] = []
    monkeypatch.setattr(main_window, "show_in_explorer", revealed.append)
    plain = pdf_paths[0]
    window.open_path(plain)
    # Lay out the new rows, so the click hits the label.
    QApplication.processEvents()

    group = _groups(window)["file"]
    (folder_label,) = [
        label
        for label in group.body.findChildren(ElidedLabel)
        if label.full_text() == str(Path(plain).parent) and label.isVisibleTo(group)
    ]
    qtbot.mouseClick(folder_label, Qt.MouseButton.LeftButton)

    assert revealed == [plain]
