"""End-to-end smoke test of the viewer + sidebar through ``MainWindow``.

Exercises the public behaviour (open, page tracking, jump, zoom, search,
close) so structural refactors of the UI layer can be verified headlessly.
Page/search signals are observed through the tab container, which forwards
the current tab's viewer.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas

from pdfalchemy.ui.main_window import MainWindow
from pdfalchemy.ui.viewer.overlays import SearchHighlightOverlay
from pdfalchemy.ui.viewer.viewer_widget import PdfViewerWidget

PAGE_COUNT = 5
SEARCH_PAGES = (1, 3)  # 0-based pages containing the search term


@pytest.fixture
def sample_pdf(tmp_path):
    path = tmp_path / "sample.pdf"
    pdf = canvas.Canvas(str(path))
    for index in range(PAGE_COUNT):
        pdf.drawString(100, 700, f"Page number {index + 1}")
        if index in SEARCH_PAGES:
            pdf.drawString(100, 650, "The alchemy of documents")
        pdf.showPage()
    pdf.save()
    return str(path)


@pytest.fixture
def window(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    return win


def _last(positions):
    return positions[-1]


def _viewer(window):
    return window._tabs.current_viewer()


def test_open_jump_and_close(qtbot, window, sample_pdf):
    positions = []
    window._tabs.page_position_changed.connect(lambda c, n: positions.append((c, n)))

    window.open_path(sample_pdf)
    assert _last(positions) == (1, PAGE_COUNT)

    _viewer(window).jump_to_page(3)
    assert _last(positions) == (3, PAGE_COUNT)

    # Out-of-range requests are clamped.
    _viewer(window).jump_to_page(99)
    assert _last(positions) == (PAGE_COUNT, PAGE_COUNT)

    window._handle_close()
    assert _last(positions) == (1, 0)
    assert not window.close_action.isEnabled()


def test_sidebar_page_jump(qtbot, window, sample_pdf):
    positions = []
    window._tabs.page_position_changed.connect(lambda c, n: positions.append((c, n)))
    window.open_path(sample_pdf)

    window._sidebar.page_jump_requested.emit(2)
    assert _last(positions) == (2, PAGE_COUNT)


def test_sidebar_prev_next_buttons(qtbot, window, sample_pdf):
    positions = []
    window._tabs.page_position_changed.connect(lambda c, n: positions.append((c, n)))
    window.open_path(sample_pdf)
    prev_button = window._sidebar.findChild(QPushButton, "pagePrevButton")
    next_button = window._sidebar.findChild(QPushButton, "pageNextButton")
    assert not prev_button.isEnabled()

    qtbot.mouseClick(next_button, Qt.MouseButton.LeftButton)
    assert _last(positions) == (2, PAGE_COUNT)
    assert prev_button.isEnabled()
    qtbot.mouseClick(prev_button, Qt.MouseButton.LeftButton)
    assert _last(positions) == (1, PAGE_COUNT)

    _viewer(window).jump_to_page(PAGE_COUNT)
    assert not next_button.isEnabled()


def test_arrow_keys_change_page_and_put_its_start_at_the_top(qtbot, window, sample_pdf):
    window.open_path(sample_pdf)
    viewer = _viewer(window)
    viewer.set_zoom_factor(2.0)
    view = viewer._view

    qtbot.keyClick(view, Qt.Key.Key_Right)
    qtbot.keyClick(view, Qt.Key.Key_Right)
    assert viewer.page_position() == (3, PAGE_COUNT)
    page_top = viewer.page_layout().page_rect_to_content(2, 0, 0, 0, 0)[1]
    assert (
        0 <= page_top - view.verticalScrollBar().value() <= view.documentMargins().top()
    )

    qtbot.keyClick(view, Qt.Key.Key_Left)
    assert viewer.page_position() == (2, PAGE_COUNT)

    # Stops at the first page instead of wrapping around.
    qtbot.keyClick(view, Qt.Key.Key_Left)
    qtbot.keyClick(view, Qt.Key.Key_Left)
    assert viewer.page_position() == (1, PAGE_COUNT)


def test_zoom(qtbot, window, sample_pdf):
    window.open_path(sample_pdf)
    viewer = window._tabs.current_viewer()
    assert viewer.zoom_factor == pytest.approx(1.0)

    viewer.zoom_in()
    assert viewer.zoom_factor == pytest.approx(1.25)
    viewer.zoom_out()
    viewer.zoom_out()
    assert viewer.zoom_factor == pytest.approx(0.75)
    viewer.reset_zoom()
    assert viewer.zoom_factor == pytest.approx(1.0)

    viewer.set_zoom_factor(100.0)
    assert viewer.zoom_factor == pytest.approx(5.0)


@pytest.fixture
def mixed_pdf(tmp_path):
    """Portrait pages with a landscape page 2."""
    path = tmp_path / "mixed.pdf"
    pdf = canvas.Canvas(str(path))
    for page_size in (A4, landscape(A4), A4):
        pdf.setPageSize(page_size)
        pdf.showPage()
    pdf.save()
    return str(path)


def _page_rect_in_viewport(viewer, page_index):
    page = viewer.document.pagePointSize(page_index)
    x, y, width, height = viewer.page_layout().page_rect_to_content(
        page_index, 0, 0, page.width(), page.height()
    )
    view = viewer._view
    return (
        x - view.horizontalScrollBar().value(),
        y - view.verticalScrollBar().value(),
        width,
        height,
    )


@pytest.mark.parametrize("page_number", [1, 2])
def test_fit_buttons_fit_the_current_page(qtbot, window, mixed_pdf, page_number):
    window.resize(1100, 700)
    qtbot.waitUntil(lambda: window.width() == 1100)
    window.open_path(mixed_pdf)
    viewer = _viewer(window)
    viewport = viewer._view.viewport()
    viewer.jump_to_page(page_number)

    fit_width = viewer.findChild(QPushButton, "zoomFitWidthButton")
    qtbot.mouseClick(fit_width, Qt.MouseButton.LeftButton)
    x, _y, width, _height = _page_rect_in_viewport(viewer, page_number - 1)
    assert x >= 0 and x + width <= viewport.width()
    assert width / viewport.width() > 0.95
    assert viewer.page_position()[0] == page_number

    fit_height = viewer.findChild(QPushButton, "zoomFitHeightButton")
    qtbot.mouseClick(fit_height, Qt.MouseButton.LeftButton)
    _x, y, _width, height = _page_rect_in_viewport(viewer, page_number - 1)
    assert y >= 0 and y + height <= viewport.height()
    assert height / viewport.height() > 0.95
    assert viewer.page_position()[0] == page_number


def test_search_next_prev_and_clear(qtbot, window, sample_pdf):
    results = []
    window._tabs.search_results_changed.connect(
        lambda i, n, s: results.append((i, n, s))
    )
    positions = []
    window._tabs.page_position_changed.connect(lambda c, n: positions.append((c, n)))
    window.open_path(sample_pdf)

    _viewer(window).set_search_query("alchemy")
    qtbot.waitUntil(
        lambda: results and results[-1][1] == len(SEARCH_PAGES) and not results[-1][2]
    )
    # The first match is activated automatically and scrolled into view.
    assert results[-1][0] == 1
    assert _last(positions)[0] == SEARCH_PAGES[0] + 1

    _viewer(window).search_next()
    assert results[-1][0] == 2
    assert _last(positions)[0] == SEARCH_PAGES[1] + 1

    _viewer(window).search_next()  # wraps around
    assert results[-1][0] == 1

    _viewer(window).search_prev()  # wraps backwards
    assert results[-1][0] == 2

    _viewer(window).clear_search()
    assert results[-1] == (0, 0, False)


def test_zoomed_search_scrolls_the_match_into_the_viewport(qtbot, window, sample_pdf):
    results = []
    window._tabs.search_results_changed.connect(
        lambda i, n, s: results.append((i, n, s))
    )
    window.open_path(sample_pdf)
    viewer = window._tabs.current_viewer()
    viewer.set_zoom_factor(3.0)
    viewer.set_search_query("alchemy")
    qtbot.waitUntil(
        lambda: results and results[-1][1] == len(SEARCH_PAGES) and not results[-1][2]
    )

    for _ in range(len(SEARCH_PAGES)):
        match = viewer._search.results_on_page(viewer._search._current_page)[0]
        rect = match.rectangles()[0]
        x, y, width, height = viewer.page_layout().page_rect_to_content(
            viewer._search._current_page,
            rect.x(),
            rect.y(),
            rect.width(),
            rect.height(),
        )
        view = viewer._view
        scroll_x = view.horizontalScrollBar().value()
        scroll_y = view.verticalScrollBar().value()
        assert 0 <= x - scroll_x and x + width - scroll_x <= view.viewport().width()
        assert 0 <= y - scroll_y and y + height - scroll_y <= view.viewport().height()
        viewer.search_next()


def test_search_overlay_covers_the_whole_viewport(qtbot, sample_pdf):
    viewer = PdfViewerWidget()
    qtbot.addWidget(viewer)
    viewer.resize(900, 600)
    viewer.show()
    viewer.load(sample_pdf)
    overlay = viewer.findChild(SearchHighlightOverlay)
    viewport = viewer._view.viewport()

    qtbot.waitUntil(lambda: viewport.height() > 400)
    assert overlay.size() == viewport.size()
    viewer.resize(1100, 800)
    qtbot.waitUntil(lambda: overlay.size() == viewport.size())
    assert overlay.height() > 600


def test_short_query_does_not_search(qtbot, window, sample_pdf):
    results = []
    window._tabs.search_results_changed.connect(
        lambda i, n, s: results.append((i, n, s))
    )
    window.open_path(sample_pdf)

    _viewer(window).set_search_query("al")
    qtbot.wait(400)  # longer than the debounce delay
    assert results and results[-1] == (0, 0, False)


def test_sidebar_search_label(qtbot, window, sample_pdf):
    window.open_path(sample_pdf)
    search_edit = window._sidebar.findChild(QLineEdit, "searchEdit")
    result_label = window._sidebar.findChild(QLabel, "searchResultLabel")
    search_edit.setText("alchemy")
    qtbot.waitUntil(lambda: result_label.text() == f"1 of {len(SEARCH_PAGES)}")


def test_search_highlights_are_painted(qtbot, window, sample_pdf):
    results = []
    window._tabs.search_results_changed.connect(
        lambda i, n, s: results.append((i, n, s))
    )
    window.open_path(sample_pdf)
    _viewer(window).set_search_query("alchemy")
    qtbot.waitUntil(
        lambda: results and results[-1][1] == len(SEARCH_PAGES) and not results[-1][2]
    )

    overlay = _viewer(window).findChild(SearchHighlightOverlay)
    assert overlay.isVisible()
    image = overlay.grab().toImage()
    painted = any(
        image.pixelColor(x, y).alpha() > 0
        for x in range(0, image.width(), 2)
        for y in range(0, image.height(), 2)
    )
    assert painted
