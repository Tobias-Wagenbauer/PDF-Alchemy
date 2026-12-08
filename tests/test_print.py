"""Printing through ``MainWindow``: File → Print (current tab) and the tab menu (selection)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pypdf import PdfReader
from PySide6.QtCore import QPoint, QSizeF, Qt
from PySide6.QtGui import QPageRanges
from PySide6.QtPrintSupport import QPrinter
from reportlab.pdfgen import canvas

from pdfalchemy.services import print_service
from pdfalchemy.services.print_service import fit_page
from pdfalchemy.ui.main_window import MainWindow

PAGE_COUNT = 4


@pytest.fixture
def pdf_paths(tmp_path):
    paths = []
    for name in ("alpha.pdf", "beta.pdf", "gamma.pdf"):
        path = tmp_path / name
        pdf = canvas.Canvas(str(path))
        for index in range(PAGE_COUNT):
            pdf.drawString(100, 700, f"{name} page {index + 1}")
            pdf.showPage()
        pdf.save()
        paths.append(str(path))
    return paths


@pytest.fixture
def window(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.resize(1100, 700)
    win.show()
    qtbot.waitExposed(win)
    return win


@pytest.fixture
def print_dialog(monkeypatch, tmp_path, window):
    """Scripted print dialogs, each printing to ``printed/<document name>``.

    Append callables to ``answers`` to set up the printer per dialog
    (returning whether to print); without one, all pages are printed.
    ``calls`` records ``(document, tab shown, page count, has current page)``.
    """
    out_dir = tmp_path / "printed"
    out_dir.mkdir()
    dialog = SimpleNamespace(answers=[], calls=[], folder=out_dir)

    def ask(_parent, printer, page_count, has_current_page):
        name = printer.docName()
        shown = window._tabs.current_content().title
        dialog.calls.append((name, shown, page_count, has_current_page))
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(out_dir / name))
        printer.setPrintRange(QPrinter.PrintRange.AllPages)
        answer = dialog.answers.pop(0) if dialog.answers else lambda _printer: True
        return answer(printer)

    monkeypatch.setattr(print_service, "ask_print_settings", ask)
    return dialog


def _printed_pages(dialog, name) -> int:
    return len(PdfReader(dialog.folder / name).pages)


def _click_tab(qtbot, bar, index, modifier=Qt.KeyboardModifier.NoModifier):
    rect = bar.tabRect(index)
    qtbot.mouseClick(
        bar,
        Qt.MouseButton.LeftButton,
        modifier,
        QPoint(rect.left() + 8, rect.center().y()),
    )


def test_file_print_prints_the_current_tab_only(window, pdf_paths, print_dialog):
    assert not window.print_action.isEnabled()
    for path in pdf_paths[:2]:
        window.open_path(path)
    assert window.print_action.isEnabled()
    window._tabs.current_viewer().jump_to_page(3)

    def current_page(printer):
        printer.setPrintRange(QPrinter.PrintRange.CurrentPage)
        return True

    print_dialog.answers.append(current_page)
    window.print_action.trigger()

    assert print_dialog.calls == [("beta.pdf", "beta.pdf", PAGE_COUNT, True)]
    assert _printed_pages(print_dialog, "beta.pdf") == 1
    assert not (print_dialog.folder / "alpha.pdf").exists()


def test_tab_menu_prints_each_selected_document_with_its_own_dialog(
    qtbot, window, pdf_paths, print_dialog
):
    for path in pdf_paths:
        window.open_path(path)
    bar = window._tabs.tab_bar
    _click_tab(qtbot, bar, 0)
    _click_tab(qtbot, bar, 2, Qt.KeyboardModifier.ControlModifier)

    def pages_two_to_three(printer):
        printer.setPrintRange(QPrinter.PrintRange.PageRange)
        printer.setPageRanges(QPageRanges.fromString("2-3"))
        return True

    print_dialog.answers.append(pages_two_to_three)
    menu = bar.context_menu_for(2)
    assert menu.print_action.text() == "Print 2 documents..."
    menu.print_action.trigger()

    # Each document's tab is shown behind its dialog; the current tab
    # (gamma) is current again afterwards.
    assert [call[:2] for call in print_dialog.calls] == [
        ("alpha.pdf", "alpha.pdf"),
        ("gamma.pdf", "gamma.pdf"),
    ]
    assert _printed_pages(print_dialog, "alpha.pdf") == 2
    assert _printed_pages(print_dialog, "gamma.pdf") == PAGE_COUNT
    assert window._tabs.current_viewer().file_path == pdf_paths[2]
    assert bar.selected_indices() == [0, 2]


def test_cancelling_a_print_dialog_skips_the_remaining_documents(
    qtbot, window, pdf_paths, print_dialog
):
    for path in pdf_paths:
        window.open_path(path)
    bar = window._tabs.tab_bar
    _click_tab(qtbot, bar, 0)
    _click_tab(qtbot, bar, 2, Qt.KeyboardModifier.ShiftModifier)

    print_dialog.answers += [lambda _printer: True, lambda _printer: False]
    bar.context_menu_for(2).print_action.trigger()

    assert [call[0] for call in print_dialog.calls] == ["alpha.pdf", "beta.pdf"]
    assert (print_dialog.folder / "alpha.pdf").exists()
    assert not (print_dialog.folder / "beta.pdf").exists()
    assert not (print_dialog.folder / "gamma.pdf").exists()
    assert window._tabs.current_viewer().file_path == pdf_paths[2]


def test_fit_page_scales_centres_and_turns_pages_that_fit_larger():
    portrait = QSizeF(100, 200)

    rect, rotated = fit_page(QSizeF(50, 100), portrait)
    assert not rotated
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == (0, 0, 100, 200)

    rect, rotated = fit_page(QSizeF(200, 100), portrait)
    assert rotated
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == (0, 0, 100, 200)

    rect, rotated = fit_page(QSizeF(100, 100), portrait)
    assert not rotated
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == (0, 50, 100, 100)
