"""Document tabs through ``MainWindow``: open, switch, multi-select, close."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit
from reportlab.pdfgen import canvas

from pdfalchemy.ui.main_window import MainWindow
from pdfalchemy.ui.tabs.tab_bar import _TabButtons

PAGE_COUNT = 4


@pytest.fixture
def pdf_paths(tmp_path):
    paths = []
    for name in ("alpha.pdf", "beta.pdf", "gamma.pdf"):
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
    qtbot.addWidget(win)
    win.resize(1100, 700)
    win.show()
    qtbot.waitExposed(win)
    return win


def _click_tab(qtbot, bar, index, modifier=Qt.KeyboardModifier.NoModifier):
    rect = bar.tabRect(index)
    qtbot.mouseClick(
        bar,
        Qt.MouseButton.LeftButton,
        modifier,
        QPoint(rect.left() + 8, rect.center().y()),
    )


def _tab_names(tabs):
    return [tabs.tab_bar.tabText(index) for index in range(tabs.count())]


def test_open_adds_tabs_and_reopening_switches_to_existing(window, pdf_paths):
    tabs = window._tabs
    assert not tabs.tab_bar.isVisibleTo(window)

    window.open_path(pdf_paths[0])
    assert tabs.tab_bar.selected_indices() == [0]
    window.open_path(pdf_paths[1])
    assert _tab_names(tabs) == ["alpha.pdf", "beta.pdf"]
    assert tabs.tab_bar.isVisibleTo(window)
    assert tabs.tab_bar.currentIndex() == 1
    assert tabs.tab_bar.tabToolTip(0) == pdf_paths[0]
    # The new page view is focused, ready for arrow-key page navigation.
    assert QApplication.focusWidget() is tabs.current_viewer()._view

    window.open_path(pdf_paths[0])
    assert tabs.count() == 2
    assert tabs.tab_bar.currentIndex() == 0
    assert window.windowTitle().endswith(pdf_paths[0])


def test_failed_open_adds_no_tab(window, pdf_paths, tmp_path):
    window.open_path(pdf_paths[0])
    error = window._tabs.open_file(str(tmp_path / "missing.pdf"))
    assert error != QPdfDocument.Error.None_
    assert window._tabs.count() == 1
    assert window._tabs.current_viewer().file_path == pdf_paths[0]


def _drag_mime(*paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
    return mime


def _send_drag(widget, event_type, mime, actions=Qt.DropAction.CopyAction):
    """Send a drag event to ``widget`` (a child of the window, like Qt does)."""
    pos = QPointF(widget.rect().center())
    buttons = Qt.MouseButton.LeftButton
    no_modifier = Qt.KeyboardModifier.NoModifier
    if event_type == QEvent.Type.DragEnter:
        event = QDragEnterEvent(pos, actions, mime, buttons, no_modifier)
    else:
        event = QDropEvent(pos, actions, mime, buttons, no_modifier)
    QApplication.sendEvent(widget, event)
    return event


def test_dropped_pdfs_open_in_tabs(qtbot, window, pdf_paths, tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("not a pdf")
    mime = _drag_mime(pdf_paths[0], notes, pdf_paths[1])
    overlay = window._drop_overlay

    enter = _send_drag(window._tabs, QEvent.Type.DragEnter, mime)
    assert enter.isAccepted()
    # Never a move, which would let Explorer delete the dropped files.
    assert enter.dropAction() == Qt.DropAction.CopyAction
    assert overlay.isVisible()
    assert overlay.heading_label.text() == "Drop to open 2 PDFs"
    assert overlay.subtitle_label.text() == "1 item that isn't a PDF will be skipped"

    drop = _send_drag(window._tabs, QEvent.Type.Drop, mime)
    assert drop.isAccepted()
    assert not overlay.isVisible()
    qtbot.waitUntil(lambda: window._tabs.count() == 2)
    assert _tab_names(window._tabs) == ["alpha.pdf", "beta.pdf"]


def test_drags_without_pdfs_or_copy_are_ignored(window, pdf_paths, tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("not a pdf")

    enter = _send_drag(window._tabs, QEvent.Type.DragEnter, _drag_mime(notes))
    assert not enter.isAccepted()
    move_only = _send_drag(
        window._tabs,
        QEvent.Type.DragEnter,
        _drag_mime(pdf_paths[0]),
        actions=Qt.DropAction.MoveAction,
    )
    assert not move_only.isAccepted()
    assert not window._drop_overlay.isVisible()


def test_drag_leaving_the_window_hides_the_overlay(window, pdf_paths):
    _send_drag(window._tabs, QEvent.Type.DragEnter, _drag_mime(pdf_paths[2]))
    overlay = window._drop_overlay
    assert overlay.heading_label.text() == "Drop to open gamma.pdf"
    assert not overlay.subtitle_label.isVisibleTo(overlay)

    QApplication.sendEvent(window._tabs, QDragLeaveEvent())
    assert not overlay.isVisible()
    assert window._tabs.count() == 0


@pytest.mark.parametrize("size", [(1100, 700), (700, 1100)])
def test_new_tab_shows_the_whole_first_page(qtbot, pdf_paths, size):
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(*size)
    window.show()
    # Opened right after show(), like a file passed on the command line.
    window.open_path(pdf_paths[0])
    qtbot.wait(100)  # let the final layout settle before measuring
    viewer = window._tabs.current_viewer()
    page = viewer.document.pagePointSize(0)
    x, y, width, height = viewer.page_layout().page_rect_to_content(
        0, 0, 0, page.width(), page.height()
    )
    viewport = viewer._view.viewport()
    assert viewer.zoom_factor == pytest.approx(1.0)
    assert x >= 0 and x + width <= viewport.width()
    assert y >= 0 and y + height <= viewport.height()
    # Fitted, not just small: the page fills the viewport in one dimension.
    assert max(width / viewport.width(), height / viewport.height()) > 0.9


def test_switching_tabs_restores_page_and_search_state(qtbot, window, pdf_paths):
    tabs = window._tabs
    positions = []
    tabs.page_position_changed.connect(lambda c, n: positions.append((c, n)))
    search_edit = window._sidebar.findChild(QLineEdit, "searchEdit")
    result_label = window._sidebar.findChild(QLabel, "searchResultLabel")

    window.open_path(pdf_paths[0])
    search_edit.setText("alchemy")
    qtbot.waitUntil(lambda: result_label.text() == f"1 of {PAGE_COUNT}")
    tabs.current_viewer().jump_to_page(3)

    window.open_path(pdf_paths[1])
    assert positions[-1] == (1, PAGE_COUNT)
    assert search_edit.text() == ""
    assert result_label.text() == ""

    tabs.previous_tab()
    assert positions[-1] == (3, PAGE_COUNT)
    assert search_edit.text() == "alchemy"
    assert result_label.text() == f"1 of {PAGE_COUNT}"
    # Focus was in the search field, so switching tabs leaves it there.
    search_edit.setFocus()
    tabs.next_tab()
    assert QApplication.focusWidget() is search_edit


def test_ctrl_and_shift_click_select_multiple_tabs(qtbot, window, pdf_paths):
    for path in pdf_paths:
        window.open_path(path)
    bar = window._tabs.tab_bar

    _click_tab(qtbot, bar, 0)
    assert bar.selected_indices() == [0]
    _click_tab(qtbot, bar, 2, Qt.KeyboardModifier.ControlModifier)
    assert bar.selected_indices() == [0, 2]
    assert bar.currentIndex() == 2

    # Ctrl+click on a selected tab deselects it; the current tab moves along.
    _click_tab(qtbot, bar, 2, Qt.KeyboardModifier.ControlModifier)
    assert bar.selected_indices() == [0]
    assert bar.currentIndex() == 0

    # Shift+click selects from the last clicked tab (the anchor).
    _click_tab(qtbot, bar, 0)
    _click_tab(qtbot, bar, 2, Qt.KeyboardModifier.ShiftModifier)
    assert bar.selected_indices() == [0, 1, 2]
    assert bar.currentIndex() == 2

    # A plain click collapses the selection again.
    _click_tab(qtbot, bar, 1)
    assert bar.selected_indices() == [1]


def test_selection_follows_tabs_when_reordered(qtbot, window, pdf_paths):
    for path in pdf_paths:
        window.open_path(path)
    bar = window._tabs.tab_bar
    _click_tab(qtbot, bar, 0)
    _click_tab(qtbot, bar, 1, Qt.KeyboardModifier.ControlModifier)

    bar.moveTab(0, 2)
    assert _tab_names(window._tabs) == ["beta.pdf", "gamma.pdf", "alpha.pdf"]
    assert bar.selected_indices() == [0, 2]


def test_context_menu_closes_all_selected_tabs(qtbot, window, pdf_paths):
    for path in pdf_paths:
        window.open_path(path)
    bar = window._tabs.tab_bar
    _click_tab(qtbot, bar, 0)
    _click_tab(qtbot, bar, 1, Qt.KeyboardModifier.ControlModifier)

    menu = bar.context_menu_for(1)
    header = menu.findChild(QLabel, "tabMenuHeader")
    assert header.text() == "alpha.pdf + 1 more"
    menu.close_action.trigger()

    assert _tab_names(window._tabs) == ["gamma.pdf"]
    assert window._tabs.current_viewer().file_path == pdf_paths[2]


def test_context_menu_on_unselected_tab_selects_only_that_tab(qtbot, window, pdf_paths):
    for path in pdf_paths:
        window.open_path(path)
    bar = window._tabs.tab_bar
    _click_tab(qtbot, bar, 0)
    _click_tab(qtbot, bar, 1, Qt.KeyboardModifier.ControlModifier)

    menu = bar.context_menu_for(2)
    assert bar.selected_indices() == [2]
    assert bar.currentIndex() == 2
    assert menu.findChild(QLabel, "tabMenuHeader").text() == "gamma.pdf"


def test_close_button_closes_its_tab_and_last_close_shows_empty_state(
    qtbot, window, pdf_paths
):
    window.open_path(pdf_paths[0])
    window.open_path(pdf_paths[1])
    bar = window._tabs.tab_bar
    buttons = bar.tabButton(0, bar.ButtonPosition.RightSide)
    assert isinstance(buttons, _TabButtons)
    # The close button sits on the tab's left, apart from the other buttons.
    assert bar.tabButton(0, bar.ButtonPosition.LeftSide) is buttons.close_button

    qtbot.mouseClick(buttons.close_button, Qt.MouseButton.LeftButton)
    assert _tab_names(window._tabs) == ["beta.pdf"]

    window.close_action.trigger()
    assert window._tabs.count() == 0
    assert window._tabs.current_viewer() is None
    assert not bar.isVisibleTo(window)
    assert not window.close_action.isEnabled()
    assert window.windowTitle() == "PDF Alchemy"


def test_next_and_previous_tab_wrap_around(window, pdf_paths):
    for path in pdf_paths:
        window.open_path(path)
    bar = window._tabs.tab_bar
    assert bar.currentIndex() == 2

    window.next_tab_action.trigger()
    assert bar.currentIndex() == 0
    window.previous_tab_action.trigger()
    assert bar.currentIndex() == 2
