"""Merge tab through ``MainWindow``: tab menu entries, drag and drop, saving."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader
from PySide6.QtCore import QModelIndex, QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QMessageBox, QToolButton
from reportlab.pdfgen import canvas

from pdfalchemy.ui import main_window
from pdfalchemy.ui.main_window import MainWindow
from pdfalchemy.ui.merge import MergeView
from pdfalchemy.ui.merge.drag import PageDrag
from pdfalchemy.ui.merge.merge_view import (
    CENTER_MARGINS,
    CENTER_SCALE,
    DROP_ZONE_HEIGHT,
    PAGES_PER_SIDE_VIEW,
)
from pdfalchemy.ui.merge.page_widgets import ADD_EMPTY_TEXT
from pdfalchemy.ui.sidebar.merge_sections import (
    APPEND_TOOLTIP,
    INTERLEAVE_TOOLTIP,
    NO_ROOM_TOOLTIP,
    count_text,
)
from pdfalchemy.ui.tabs.tab_menu import MERGE_LIMIT_TOOLTIP, TabContextMenu

PAGE_COUNT = 3


@pytest.fixture
def pdf_paths(tmp_path):
    paths = []
    for name in ("alpha", "beta", "gamma"):
        path = tmp_path / f"{name}.pdf"
        pdf = canvas.Canvas(str(path))
        for index in range(PAGE_COUNT):
            pdf.drawString(100, 700, f"{name}-{index + 1}")
            pdf.showPage()
        pdf.save()
        paths.append(str(path))
    return paths


@pytest.fixture
def window(qtbot):
    win = MainWindow()
    win.prompted = []

    def ask(content):
        win.prompted.append(content.title)
        return QMessageBox.StandardButton.Discard

    win._ask_save_changes = ask
    qtbot.addWidget(win)
    win.resize(1200, 800)
    win.show()
    qtbot.waitExposed(win)
    return win


def _open(window, paths):
    for path in paths:
        window.open_path(path)


def _merge_first_two(window) -> MergeView:
    menu = window._tabs.tab_bar.context_menu_for(0)
    menu.merge_with_actions[0].setChecked(True)
    menu.merge_confirm_action.trigger()
    view = window._tabs.current_content()
    assert isinstance(view, MergeView)
    return view


def _drop(zone, payload: PageDrag) -> bool:
    zone = zone.drop_area
    mime = payload.to_mime()
    pos = QPointF(zone.rect().center())
    buttons, modifiers = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(pos, Qt.DropAction.MoveAction, mime, buttons, modifiers)
    QApplication.sendEvent(zone, enter)
    if not enter.isAccepted():
        return False
    QApplication.sendEvent(
        zone, QDropEvent(pos, Qt.DropAction.MoveAction, mime, buttons, modifiers)
    )
    return True


def _texts(path) -> list[str]:
    reader = PdfReader(BytesIO(Path(path).read_bytes()))
    return [page.extract_text().strip() for page in reader.pages]


def test_merge_with_opens_a_merge_tab(window, pdf_paths):
    _open(window, pdf_paths)
    bar = window._tabs.tab_bar
    menu = bar.context_menu_for(0)
    assert [a.text() for a in menu.merge_with_actions] == ["beta.pdf", "gamma.pdf"]
    assert not menu.merge_confirm_action.isEnabled()
    menu.merge_with_actions[0].setChecked(True)
    assert menu.merge_confirm_action.isEnabled()
    menu.merge_with_actions[1].setChecked(True)
    menu.merge_with_actions[0].setChecked(False)
    menu.merge_confirm_action.trigger()

    view = window._tabs.current_content()
    assert isinstance(view, MergeView)
    assert [s.name for s in view.model.sources] == ["alpha.pdf", "gamma.pdf"]
    assert bar.tabText(3) == "*Merging"
    assert bar.currentIndex() == 3
    # No "..." button or menu, but the pop-out and close buttons.
    buttons = bar.tabButton(3, bar.ButtonPosition.RightSide)
    assert not buttons.menu_button.isVisibleTo(buttons)
    assert buttons.popout_button.isVisibleTo(buttons)
    assert bar.context_menu_for(3) is None

    # Sidebar shows the merge sections; nothing to save or search yet.
    sections = window._sidebar._merge_sections
    assert sections.isVisibleTo(window._sidebar)
    assert not window._sidebar._document_sections.isVisibleTo(window._sidebar)
    quick = sections.findChildren(QToolButton, "quickMergeButton")
    assert [b.toolTip() for b in quick] == [APPEND_TOOLTIP, INTERLEAVE_TOOLTIP]
    assert not window.save_action.isEnabled()
    assert not window.find_action.isEnabled()
    assert window.windowTitle().endswith("*Merging")

    # The merge tab isn't offered as a document to merge with.
    menu = bar.context_menu_for(0)
    assert [a.text() for a in menu.merge_with_actions] == ["beta.pdf", "gamma.pdf"]
    assert window._sidebar._document_sections.isVisibleTo(window._sidebar)
    assert window.find_action.isEnabled()


def test_edit_menu_merges_the_current_tab_with(window, pdf_paths):
    menu = window.merge_with_menu
    window._update_merge_with_menu()
    assert not menu.isEnabled()

    _open(window, pdf_paths)
    bar = window._tabs.tab_bar
    bar.setCurrentIndex(1)
    edit_menu = window.menuBar().actions()[1].menu()
    edit_menu.aboutToShow.emit()
    assert menu.isEnabled()
    assert [a.text() for a in menu.candidate_actions] == ["alpha.pdf", "gamma.pdf"]
    menu.candidate_actions[1].setChecked(True)
    menu.confirm_action.trigger()

    view = window._tabs.current_content()
    assert isinstance(view, MergeView)
    assert [s.name for s in view.model.sources] == ["beta.pdf", "gamma.pdf"]
    # Nothing to merge a merge tab with.
    window._update_merge_with_menu()
    assert not menu.isEnabled()


def test_merge_with_menu_stays_open_while_checking(qtbot, window, pdf_paths):
    _open(window, pdf_paths)
    menu = window._tabs.tab_bar.context_menu_for(0)
    submenu = menu.merge_with_menu
    submenu.popup(window.mapToGlobal(window.rect().center()))
    qtbot.waitExposed(submenu)
    action = menu.merge_with_actions[1]
    qtbot.mouseClick(
        submenu, Qt.MouseButton.LeftButton, pos=submenu.actionGeometry(action).center()
    )
    assert action.isChecked()
    assert submenu.isVisible()
    submenu.close()


def test_merge_all_files_follows_the_selection(qtbot, window, pdf_paths):
    _open(window, pdf_paths)
    bar = window._tabs.tab_bar
    bar._select([0, 2])
    menu = bar.context_menu_for(2)
    assert menu.merge_with_menu is None
    menu.merge_all_action.trigger()
    view = window._tabs.current_content()
    assert [s.name for s in view.model.sources] == ["alpha.pdf", "gamma.pdf"]

    # The second merge tab gets its own name.
    bar._select([0, 1])
    bar.context_menu_for(0).merge_all_action.trigger()
    assert bar.tabText(bar.currentIndex()) == "*Merging 2"

    bar._select([0, 1, 2])
    bar.context_menu_for(0).merge_all_action.trigger()
    view = window._tabs.current_content()
    assert [s.name for s in view.model.sources] == [
        "alpha.pdf",
        "beta.pdf",
        "gamma.pdf",
    ]
    # A selection including a merge tab can't be merged.
    bar._select([0, 3])
    assert not bar.context_menu_for(0).merge_all_action.isEnabled()


def test_merging_is_limited_to_ten_documents(qtbot):
    names = [f"{index}.pdf" for index in range(11)]
    menu = TabContextMenu(names)
    qtbot.addWidget(menu)
    assert not menu.merge_all_action.isEnabled()
    assert menu.merge_all_action.toolTip() == MERGE_LIMIT_TOOLTIP

    menu = TabContextMenu(names[:1], merge_candidates=names[1:])
    qtbot.addWidget(menu)
    for action in menu.merge_with_actions[:9]:
        action.setChecked(True)
    assert menu.merge_confirm_action.isEnabled()
    menu.merge_with_actions[9].setChecked(True)
    assert not menu.merge_confirm_action.isEnabled()
    assert menu.merge_confirm_action.toolTip() == MERGE_LIMIT_TOOLTIP


def test_dropping_moving_and_removing_pages(window, pdf_paths):
    _open(window, pdf_paths[:2])
    view = _merge_first_two(window)
    merged = view.merged_column
    left = view.source_column(0)

    # Initially one page-sized placeholder: 4/5 drop area, 1/5 add button.
    (zone,) = merged.zones()
    assert zone.height() > 3 * DROP_ZONE_HEIGHT
    assert zone.drop_area.width() == pytest.approx(4 * zone.add_button.width(), abs=8)
    assert zone.add_button.height() == zone.height()
    assert _drop(zone, PageDrag(view.drag_id, source=0, pages=(1,)))
    assert left.slot(1).is_used
    assert window.save_action.isEnabled()

    # Then small drop zones before and after each page.
    zones = merged.zones()
    assert len(zones) == 2
    assert zones[0].height() < merged.cards()[0].height() / 3
    assert _drop(zones[0], PageDrag(view.drag_id, source=1, pages=(2,)))
    assert _drop(merged.zones()[1], PageDrag(view.drag_id, source=0, pages=(0,)))
    assert [c.entry for c in merged.cards()] == list(view.model.entries)
    assert [(e.source, e.page) for e in view.model.entries] == [(1, 2), (0, 0), (0, 1)]

    # Move the first page to the end.
    assert _drop(merged.zones()[3], PageDrag(view.drag_id, index=0))
    assert [(e.source, e.page) for e in view.model.entries] == [(0, 0), (0, 1), (1, 2)]

    # Pages from another merge view are refused.
    assert not _drop(
        merged.zones()[0], PageDrag(view.drag_id + 1, source=1, pages=(0,))
    )

    merged.zones()[1].add_button.click()
    assert len(view.model) == 4
    assert view.model.entries[1].width > 0

    # The "x" puts the page back into its source column.
    merged.cards()[0].remove_button.click()
    assert not left.slot(0).is_used
    assert [getattr(e, "page", None) for e in view.model.entries] == [None, 1, 2]


def test_double_clicking_a_source_page_appends_it(qtbot, window, pdf_paths):
    _open(window, pdf_paths[:2])
    view = _merge_first_two(window)
    view.place_page(0, 0, 0)
    for source, page in ((1, 2), (0, 1)):
        page_view = view.source_column(source).slot(page).page_view
        qtbot.mouseDClick(page_view, Qt.MouseButton.LeftButton)
    assert [(e.source, e.page) for e in view.model.entries] == [(0, 0), (1, 2), (0, 1)]
    assert view.source_column(1).slot(2).is_used


def test_selected_source_pages_are_dragged_in_together(
    qtbot, monkeypatch, window, pdf_paths
):
    _open(window, pdf_paths[:2])
    view = _merge_first_two(window)
    left, right = view.source_column(0), view.source_column(1)
    ctrl, shift = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier

    def click(column, page, modifier=Qt.KeyboardModifier.NoModifier):
        page_view = column.slot(page).page_view
        qtbot.mouseClick(page_view, Qt.MouseButton.LeftButton, modifier)

    click(left, 2)
    click(left, 0, ctrl)
    assert left.selected_pages() == [0, 2]
    assert left.slot(2).is_selected and not left.slot(1).is_selected
    click(left, 2, ctrl)
    assert left.selected_pages() == [0]
    # Shift+click selects from the last clicked page.
    click(left, 0)
    click(left, 2, shift)
    assert left.selected_pages() == [0, 1, 2]
    # A plain click on a selected page makes it the only selected one.
    click(left, 1)
    assert left.selected_pages() == [1]
    # The selection stays within one source.
    click(right, 0)
    assert (left.selected_pages(), right.selected_pages()) == ([], [0])
    qtbot.mouseClick(right.content, Qt.MouseButton.LeftButton, pos=QPoint(1, 1))
    assert right.selected_pages() == []

    # Dragging a selected page drags the whole selection, in page order.
    payloads = []
    monkeypatch.setattr(
        view, "_run_drag", lambda _widget, payload, _count=1: payloads.append(payload)
    )
    view.place_page(0, 1, 0)
    click(left, 2)
    click(left, 0, shift)
    left.slot(1).page_view.drag_requested.emit()
    assert payloads == [PageDrag(view.drag_id, source=0, pages=(0, 1, 2))]
    assert _drop(view.merged_column.zones()[0], payloads[0])
    entries = [(e.source, e.page) for e in view.model.entries]
    assert entries == [(0, 0), (0, 1), (0, 2), (1, 0)]
    assert left.selected_pages() == []

    # An unselected page is dragged alone; pages already placed are skipped.
    click(right, 1)
    right.slot(2).page_view.drag_requested.emit()
    assert payloads[-1] == PageDrag(view.drag_id, source=1, pages=(2,))
    assert _drop(view.merged_column.zones()[4], PageDrag(view.drag_id, 1, (0, 2, 1)))
    entries = [(e.source, e.page) for e in view.model.entries]
    assert entries == [(0, 0), (0, 1), (0, 2), (1, 0), (1, 2), (1, 1)]


def test_source_columns_fit_the_width_and_follow_the_sidebar(window, pdf_paths):
    window.resize(1500, 800)
    _open(window, pdf_paths)
    bar = window._tabs.tab_bar
    bar._select([0, 1, 2])
    bar.context_menu_for(0).merge_all_action.trigger()
    QApplication.processEvents()
    view = window._tabs.current_content()
    section = window._sidebar._merge_documents
    columns = [view.source_column(source) for source in range(3)]
    merged_x = view.merged_column.x()

    assert view.arrangement.capacity >= 3
    assert section.rows() == [0, 1, None, 2]
    assert columns[0].x() < columns[1].x() < merged_x < columns[2].x()

    # Dragging gamma's row to the top moves its column to the far left.
    section.list.model().moveRow(QModelIndex(), 3, QModelIndex(), 0)
    assert view.arrangement.rows() == [2, 0, 1, None]
    QApplication.processEvents()
    assert columns[2].x() < columns[0].x() < columns[1].x() < view.merged_column.x()

    # Unchecking a row hides its column.
    section.list.item(1).setCheckState(Qt.CheckState.Unchecked)
    assert not columns[0].isVisible()
    assert section.count_label.text() == count_text(2, 3, view.arrangement.capacity)
    assert "room for" in section.count_label.text()

    # Narrower: fewer columns fit (pages keep their size), the rest is hidden
    # and the empty checkboxes are disabled.
    page_height = columns[1].slot(0).page_view.height()
    window.resize(700, 800)
    QApplication.processEvents()
    capacity = view.arrangement.capacity
    assert capacity < 2
    assert view.arrangement.visible_count == capacity
    assert columns[1].slot(0).page_view.height() == page_height
    shown = [column for column in columns if column.isVisible()]
    assert len(shown) == capacity
    unchecked = [
        section.list.item(row)
        for row in range(section.list.count())
        if section.rows()[row] is not None
        and section.list.item(row).checkState() == Qt.CheckState.Unchecked
    ]
    assert all(
        not item.flags() & Qt.ItemFlag.ItemIsUserCheckable
        and item.toolTip() == NO_ROOM_TOOLTIP
        for item in unchecked
    )

    # Wider again: hidden columns stay hidden until checked.
    window.resize(1500, 800)
    QApplication.processEvents()
    assert view.arrangement.visible_count == capacity
    unchecked[0].setCheckState(Qt.CheckState.Checked)
    assert view.arrangement.visible_count == capacity + 1


def test_append_adds_checked_documents_in_listed_order(qtbot, window, pdf_paths):
    _open(window, pdf_paths)
    bar = window._tabs.tab_bar
    bar._select([0, 1, 2])
    bar.context_menu_for(0).merge_all_action.trigger()
    view = window._tabs.current_content()
    quick = window._sidebar._quick_merge

    qtbot.mouseClick(quick.append_button, Qt.MouseButton.LeftButton)
    assert quick.panel.isVisible()
    # Nothing merged yet: no confirmation needed.
    assert not quick.replace_check.isVisibleTo(quick)
    assert quick.run_button.isEnabled()

    # gamma first, then alpha; beta's pages are left to place by hand.
    quick.source_list.model().moveRow(QModelIndex(), 2, QModelIndex(), 0)
    quick.source_list.item(2).setCheckState(Qt.CheckState.Unchecked)
    assert quick.selected_sources() == [2, 0]
    qtbot.mouseClick(quick.run_button, Qt.MouseButton.LeftButton)

    expected = [(2, p) for p in range(PAGE_COUNT)] + [(0, p) for p in range(PAGE_COUNT)]
    assert [(e.source, e.page) for e in view.model.entries] == expected
    assert not quick.panel.isVisible()
    assert not view.source_column(1).slot(0).is_used
    view.append_page(1, 0)

    # Appending again would replace the merged pages: needs confirming.
    qtbot.mouseClick(quick.append_button, Qt.MouseButton.LeftButton)
    assert quick.replace_check.isVisible()
    assert not quick.run_button.isEnabled()
    quick.replace_check.setChecked(True)
    qtbot.mouseClick(quick.run_button, Qt.MouseButton.LeftButton)
    assert [(e.source, e.page) for e in view.model.entries] == expected


def test_header_menu_appends_remaining_pages_to_top_or_bottom(window, pdf_paths):
    _open(window, pdf_paths[:2])
    view = _merge_first_two(window)
    left, right = view.source_column(0), view.source_column(1)
    view.place_page(0, 0, 1)

    left.append_top_action.trigger()
    assert [(e.source, e.page) for e in view.model.entries] == [(0, 0), (0, 2), (0, 1)]
    left.update_menu()
    assert not left.append_top_action.isEnabled()

    right.append_bottom_action.trigger()
    assert [(e.source, e.page) for e in view.model.entries][3:] == [
        (1, p) for p in range(PAGE_COUNT)
    ]
    assert not right.append_bottom_action.isEnabled()
    view.remove_page(0)
    assert left.append_bottom_action.isEnabled()


def test_add_empty_button_shows_its_text_only_with_room(window, pdf_paths):
    _open(window, pdf_paths[:2])
    view = _merge_first_two(window)
    zone = view.merged_column.zones()[0]
    button = zone.add_button
    assert button.toolTip() == "Add empty page"
    assert button.text() == ADD_EMPTY_TEXT

    zone.setFixedSize(1500, DROP_ZONE_HEIGHT)
    QApplication.processEvents()
    assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    zone.setFixedSize(150, DROP_ZONE_HEIGHT)
    QApplication.processEvents()
    assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    zone.add_button.click()
    assert len(view.model) == 1


def test_interleave_takes_one_page_of_each_checked_document_in_turn(
    qtbot, window, pdf_paths
):
    _open(window, pdf_paths)
    bar = window._tabs.tab_bar
    bar._select([0, 1, 2])
    bar.context_menu_for(0).merge_all_action.trigger()
    view = window._tabs.current_content()
    quick = window._sidebar._quick_merge
    view.place_page(0, 1, 0)

    qtbot.mouseClick(quick.append_button, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(quick.interleave_button, Qt.MouseButton.LeftButton)
    # The buttons switch the shared panel between the two modes.
    assert not quick.append_button.isChecked()
    assert quick.panel.isVisible()
    assert quick.run_button.text() == "Interleave now"
    assert not quick.run_button.isEnabled()  # replacing must be confirmed

    # beta, then alpha; gamma stays available for placing by hand.
    quick.source_list.model().moveRow(QModelIndex(), 1, QModelIndex(), 0)
    quick.source_list.item(2).setCheckState(Qt.CheckState.Unchecked)
    quick.replace_check.setChecked(True)
    qtbot.mouseClick(quick.run_button, Qt.MouseButton.LeftButton)

    expected = [(s, p) for p in range(PAGE_COUNT) for s in (1, 0)]
    assert [(e.source, e.page) for e in view.model.entries] == expected
    assert not quick.panel.isVisible()
    assert not view.source_column(2).slot(0).is_used

    qtbot.mouseClick(quick.interleave_button, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(quick.interleave_button, Qt.MouseButton.LeftButton)
    assert not quick.panel.isVisible()


@pytest.mark.parametrize("width", [900, 1300, 1900, 2600])
def test_page_sizes_and_columns_fit_the_view(window, pdf_paths, width):
    window.resize(width, 900)
    _open(window, pdf_paths)
    bar = window._tabs.tab_bar
    bar._select([0, 1, 2])
    bar.context_menu_for(0).merge_all_action.trigger()
    QApplication.processEvents()
    view = window._tabs.current_content()
    view.place_page(0, 0, 0)
    QApplication.processEvents()

    column = view.source_column(0)
    viewport = column.scroll_area.viewport().height()
    page_height = column.slot(0).page_view.height()
    # About 2.5 source pages per column height (with their page numbers).
    assert viewport / 3 < page_height <= viewport / PAGES_PER_SIDE_VIEW
    merged = view.merged_column
    assert merged.cards()[0].page_view.height() == round(page_height * CENTER_SCALE)

    # The shown columns and the merged pages fit; one more column wouldn't.
    shown = [view.source_column(s) for s in range(3)]
    shown = [c for c in shown if c.isVisible()]
    assert len(shown) == min(view.arrangement.capacity, 3)
    page_width = merged.cards()[0].page_view.width()
    room = merged.width() - CENTER_MARGINS
    assert room >= page_width
    if len(shown) < 3:
        assert room - shown[0].width() < page_width


def test_merge_uses_a_snapshot_and_saving_turns_it_into_a_document_tab(
    monkeypatch, window, pdf_paths, tmp_path
):
    _open(window, pdf_paths[:2])
    # Unsaved edits of a source are included.
    window._tabs.viewer_at(0).apply_edit(lambda writer: writer.pages[0].rotate(90))
    view = _merge_first_two(window)
    view.place_page(0, 1, 0)
    view.place_page(1, 0, 0)
    view.add_blank_page(2)
    # Later edits of a source don't change the merge.
    window._tabs.viewer_at(0).apply_edit(lambda writer: writer.pages[0].rotate(90))

    target = str(tmp_path / "result.pdf")
    monkeypatch.setattr(main_window, "prompt_save_pdf_path", lambda *_args: target)
    window.save_action.trigger()

    assert _texts(target) == ["beta-1", "alpha-1", ""]
    assert PdfReader(target).pages[1].rotation == 90
    bar = window._tabs.tab_bar
    viewer = window._tabs.current_viewer()
    assert viewer is not None and viewer.file_path == target
    assert bar.tabText(2) == "result.pdf"
    assert bar.is_document_tab(2)
    assert window._sidebar._document_sections.isVisibleTo(window._sidebar)
    assert not window.save_action.isEnabled()
    # Fitted to the real viewport, like the file opened in a new tab.
    base_scale = viewer._zoom.base_scale
    window._tabs.close_current()
    window.open_path(target)
    assert viewer is not window._tabs.current_viewer()
    assert base_scale == pytest.approx(window._tabs.current_viewer()._zoom.base_scale)


def test_sidebar_save_button_suggests_merged_pdf_next_to_the_first_document(
    qtbot, monkeypatch, window, pdf_paths, tmp_path
):
    _open(window, pdf_paths[:2])
    view = _merge_first_two(window)
    button = window._sidebar._merge_save_button
    assert button.isVisible()
    assert not button.isEnabled()  # nothing to save yet

    view.place_page(0, 0, 0)
    assert button.isEnabled()
    (tmp_path / "Merged.pdf").write_bytes(b"taken")
    suggestions = []

    def prompt(_parent, _title, suggestion):
        suggestions.append(suggestion)
        return ""  # cancelled

    monkeypatch.setattr(main_window, "prompt_save_pdf_path", prompt)
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    window.save_copy_action.trigger()
    assert suggestions == [str(tmp_path / "Merged (2).pdf")] * 2

    window._tabs.tab_bar.setCurrentIndex(0)
    assert not button.isVisible()


def test_closing_a_merge_tab_always_asks(window, pdf_paths):
    _open(window, pdf_paths[:2])
    _merge_first_two(window)
    window.close_action.trigger()
    assert window.prompted == ["Merging"]
    assert window._tabs.count() == 2
