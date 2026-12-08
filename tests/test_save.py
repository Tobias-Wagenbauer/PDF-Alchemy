"""Save / Save As / Save a Copy and unsaved-changes prompts through ``MainWindow``."""

from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMessageBox
from reportlab.pdfgen import canvas

from pdfalchemy.ui import main_window
from pdfalchemy.ui.main_window import MainWindow

Button = QMessageBox.StandardButton
PAGE_COUNT = 3


def _rotate_first_page(writer):
    writer.pages[0].rotate(90)


def _rotation_on_disk(path) -> int:
    return PdfReader(BytesIO(Path(path).read_bytes())).pages[0].rotation


@pytest.fixture
def pdf_paths(tmp_path):
    paths = []
    for name in ("alpha.pdf", "beta.pdf"):
        path = tmp_path / name
        pdf = canvas.Canvas(str(path))
        for index in range(PAGE_COUNT):
            pdf.drawString(100, 700, f"{name} page {index + 1} alchemy")
            pdf.showPage()
        pdf.save()
        paths.append(str(path))
    return paths


@pytest.fixture
def window(qtbot):
    win = MainWindow()
    # Scripted answers to the unsaved-changes prompt (the real one is modal).
    win.answers = []
    win.prompted = []

    def ask(viewer):
        win.prompted.append(Path(viewer.file_path).name)
        return win.answers.pop(0) if win.answers else Button.Discard

    win._ask_save_changes = ask
    qtbot.addWidget(win)
    win.resize(1100, 700)
    win.show()
    qtbot.waitExposed(win)
    return win


@pytest.fixture
def save_dialog(monkeypatch):
    """Answers the next save dialogs with the paths appended to the list."""
    answers: list[str] = []
    monkeypatch.setattr(
        main_window, "prompt_save_pdf_path", lambda *_args: answers.pop(0)
    )
    return answers


@pytest.fixture
def warnings(monkeypatch):
    shown: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda _parent, title, _text: shown.append(title)
    )
    return shown


def _edit_current(window):
    window._tabs.current_viewer().apply_edit(_rotate_first_page)


def test_edit_marks_tab_and_title_and_save_writes_the_open_file(window, pdf_paths):
    window.open_path(pdf_paths[0])
    tab_bar = window._tabs.tab_bar
    assert not window.save_action.isEnabled()
    assert window.save_as_action.isEnabled()

    _edit_current(window)
    assert tab_bar.tabText(0) == "*alpha.pdf"
    assert window.windowTitle().endswith(f"*{pdf_paths[0]}")
    assert window.save_action.isEnabled()

    # Overwriting works although the file is open (it isn't kept locked).
    window.save_action.trigger()
    assert _rotation_on_disk(pdf_paths[0]) == 90
    assert tab_bar.tabText(0) == "alpha.pdf"
    assert window.windowTitle().endswith(pdf_paths[0])
    assert not window.save_action.isEnabled()


def test_edit_keeps_zoom_and_page(window, pdf_paths):
    window.open_path(pdf_paths[0])
    viewer = window._tabs.current_viewer()
    viewer.set_zoom_factor(2.0)
    viewer.jump_to_page(2)

    _edit_current(window)
    assert viewer.zoom_factor == pytest.approx(2.0)
    assert viewer.page_position() == (2, PAGE_COUNT)
    # The rotated first page is shown landscape now.
    size = viewer.document.pagePointSize(0)
    assert size.width() > size.height()


def test_save_as_moves_the_tab_to_the_new_file(
    window, pdf_paths, save_dialog, tmp_path
):
    window.open_path(pdf_paths[0])
    _edit_current(window)
    target = str(tmp_path / "renamed.pdf")
    save_dialog.append(target)

    window.save_as_action.trigger()
    viewer = window._tabs.current_viewer()
    assert viewer.file_path == target
    assert not viewer.is_modified
    assert window._tabs.tab_bar.tabText(0) == "renamed.pdf"
    assert window._tabs.tab_bar.tabToolTip(0) == target
    assert _rotation_on_disk(target) == 90
    assert _rotation_on_disk(pdf_paths[0]) == 0


def test_save_a_copy_keeps_the_tab_on_the_original(
    window, pdf_paths, save_dialog, tmp_path
):
    window.open_path(pdf_paths[0])
    _edit_current(window)
    target = str(tmp_path / "copy.pdf")
    save_dialog.append(target)

    window.save_copy_action.trigger()
    viewer = window._tabs.current_viewer()
    assert viewer.file_path == pdf_paths[0]
    assert viewer.is_modified
    assert window._tabs.tab_bar.tabText(0) == "*alpha.pdf"
    assert _rotation_on_disk(target) == 90
    assert _rotation_on_disk(pdf_paths[0]) == 0


@pytest.mark.parametrize("action", ["save_as_action", "save_copy_action"])
def test_saving_over_a_file_open_in_another_tab_is_refused(
    window, pdf_paths, save_dialog, warnings, action
):
    window.open_path(pdf_paths[1])
    window.open_path(pdf_paths[0])
    _edit_current(window)
    save_dialog.append(pdf_paths[1])

    getattr(window, action).trigger()
    assert warnings == ["File is open"]
    assert _rotation_on_disk(pdf_paths[1]) == 0
    assert window._tabs.current_viewer().is_modified


@pytest.mark.skipif(os.name != "nt", reason="Windows locks files open elsewhere")
def test_failed_save_reports_the_error_and_keeps_changes(window, pdf_paths, warnings):
    window.open_path(pdf_paths[0])
    _edit_current(window)

    with open(pdf_paths[0], "rb"):  # locked, like a file open in another program
        window.save_action.trigger()
    assert warnings == ["Could not save PDF"]
    assert window._tabs.current_viewer().is_modified
    assert window._tabs.tab_bar.tabText(0) == "*alpha.pdf"


def test_closing_a_modified_tab_asks_first(window, pdf_paths):
    window.open_path(pdf_paths[0])
    window.open_path(pdf_paths[1])
    window.close_action.trigger()  # beta is unmodified: no prompt
    assert window.prompted == []
    assert window._tabs.count() == 1

    _edit_current(window)
    window.answers.append(Button.Cancel)
    window.close_action.trigger()
    assert window.prompted == ["alpha.pdf"]
    assert window._tabs.count() == 1

    window.answers.append(Button.Save)
    window.close_action.trigger()
    assert window._tabs.count() == 0
    assert _rotation_on_disk(pdf_paths[0]) == 90


def test_closing_several_tabs_prompts_for_each_modified_one(window, pdf_paths):
    for path in pdf_paths:
        window.open_path(path)
        _edit_current(window)
    window.answers.extend([Button.Discard, Button.Cancel])

    window._tabs.close_requested.emit([0, 1])
    assert window.prompted == ["alpha.pdf", "beta.pdf"]
    # Cancel on the second document stops the whole close.
    assert window._tabs.count() == 2

    window._tabs.close_requested.emit([0, 1])
    assert window._tabs.count() == 0
    assert _rotation_on_disk(pdf_paths[0]) == 0


def test_cancel_keeps_the_window_open(window, pdf_paths):
    window.open_path(pdf_paths[0])
    _edit_current(window)
    window.answers.append(Button.Cancel)

    assert not window.close()
    assert window.isVisible()


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    """Back ``MainWindow`` settings with an INI file shared by all windows."""
    path = str(tmp_path / "settings.ini")
    monkeypatch.setattr(
        MainWindow,
        "_settings",
        lambda _self: QSettings(path, QSettings.Format.IniFormat),
    )
    return path


def test_open_dialog_starts_in_the_folder_last_opened_from(
    qtbot, monkeypatch, settings_file, pdf_paths, tmp_path
):
    started_in: list[str] = []

    def prompt(_parent, directory):
        started_in.append(directory)
        return [pdf_paths[0]]

    monkeypatch.setattr(main_window, "prompt_open_pdf_paths", prompt)
    first = MainWindow()
    qtbot.addWidget(first)
    first._handle_open()
    # A later window (i.e. the next app start) remembers the folder.
    second = MainWindow()
    qtbot.addWidget(second)
    second._handle_open()

    assert started_in == ["", str(tmp_path)]


def test_save_dialog_puts_a_bare_suggestion_in_the_last_folder(
    window, monkeypatch, settings_file, pdf_paths, tmp_path
):
    target_folder = tmp_path / "out"
    target_folder.mkdir()
    suggestions: list[str] = []

    def prompt(_parent, _title, suggested_path):
        suggestions.append(suggested_path)
        return str(target_folder / "saved.pdf")

    monkeypatch.setattr(main_window, "prompt_save_pdf_path", prompt)
    window.open_path(pdf_paths[0])
    viewer = window._tabs.current_viewer()
    window._save_as(viewer)
    monkeypatch.setattr(type(viewer), "suggested_path", property(lambda _v: ""))
    window._save_as(viewer)

    assert suggestions == [pdf_paths[0], str(target_folder)]
