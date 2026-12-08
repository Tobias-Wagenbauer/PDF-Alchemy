"""Main application window: menu bar, document tabs, and the sidebar.

Each open PDF gets its own tab (see ``ui/tabs/``); the sidebar always
reflects the current tab. The File menu saves the current tab's document
(Save / Save As / Save a Copy), and closing a tab or the window asks what to
do with unsaved changes. Toolbar, thumbnail panel, and editing actions
(rotate/merge/split/sign) will be added once this baseline is reviewed.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QByteArray, QCoreApplication, QSettings, Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QMainWindow, QMessageBox, QSplitter

from pdfalchemy.services.file_service import (
    copy_path_suggestion,
    prompt_open_pdf_paths,
    prompt_save_pdf_path,
)
from pdfalchemy.ui.sidebar import DEFAULT_WIDTH as SIDEBAR_DEFAULT_WIDTH
from pdfalchemy.ui.sidebar import SidebarPanel
from pdfalchemy.ui.tabs import DocumentTabWidget
from pdfalchemy.ui.viewer import PdfViewerWidget

_DEFAULT_TITLE = "PDF Alchemy"
_GEOMETRY_KEY = "mainWindow/geometry"


def _same_file(first: str, second: str) -> bool:
    return os.path.normcase(os.path.abspath(first)) == os.path.normcase(
        os.path.abspath(second)
    )


def _save_error_reason(error: OSError) -> str:
    if isinstance(error, PermissionError):
        return (
            "Access was denied. The file may be read-only or open in another "
            "program."
        )
    return error.strerror or str(error)


class MainWindow(QMainWindow):
    """Top-level application window."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(_DEFAULT_TITLE)
        self.resize(900, 1000)

        self._tabs = DocumentTabWidget(self)
        self._sidebar = SidebarPanel(self)
        self._tabs.current_viewer_changed.connect(self._on_current_viewer_changed)
        self._tabs.page_position_changed.connect(self._update_sidebar)
        self._tabs.open_requested.connect(self._handle_open)
        self._tabs.close_requested.connect(self._close_tabs)
        self._tabs.current_document_state_changed.connect(self._update_document_state)
        self._tabs.search_results_changed.connect(self._sidebar.update_search_results)
        self._sidebar.page_jump_requested.connect(self._jump_to_page)
        self._sidebar.search_query_changed.connect(self._set_search_query)
        self._sidebar.search_next_requested.connect(self._search_next)
        self._sidebar.search_prev_requested.connect(self._search_prev)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.addWidget(self._tabs)
        splitter.addWidget(self._sidebar)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([900 - SIDEBAR_DEFAULT_WIDTH, SIDEBAR_DEFAULT_WIDTH])
        splitter.setChildrenCollapsible(False)
        self.setCentralWidget(splitter)

        self._create_actions()
        self._create_menu()
        self._update_document_state()
        self._restore_window_geometry()

    def _settings(self) -> QSettings | None:
        # Without an organization name Qt has no place to store settings
        # (e.g. in tests), so persistence is skipped.
        if not QCoreApplication.organizationName():
            return None
        return QSettings()

    def _restore_window_geometry(self) -> None:
        settings = self._settings()
        if settings is None:
            return
        geometry = settings.value(_GEOMETRY_KEY)
        if isinstance(geometry, QByteArray):
            # Qt keeps a restored window on a screen that still exists.
            self.restoreGeometry(geometry)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._resolve_unsaved_changes(self._tabs.viewers()):
            event.ignore()
            return
        if (settings := self._settings()) is not None:
            settings.setValue(_GEOMETRY_KEY, self.saveGeometry())
        super().closeEvent(event)

    def _create_actions(self) -> None:
        self.open_action = QAction("&Open...", self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self._handle_open)

        self.save_action = QAction("&Save", self)
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_action.triggered.connect(self._handle_save)

        self.save_as_action = QAction("Save &As...", self)
        # QKeySequence.StandardKey.SaveAs has no binding on Windows.
        self.save_as_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.save_as_action.triggered.connect(self._handle_save_as)

        self.save_copy_action = QAction("Save a Cop&y...", self)
        self.save_copy_action.triggered.connect(self._handle_save_copy)

        self.close_action = QAction("&Close", self)
        self.close_action.setShortcut(QKeySequence.StandardKey.Close)
        self.close_action.triggered.connect(self._handle_close)

        self.exit_action = QAction("E&xit", self)
        self.exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.exit_action.triggered.connect(self.close)

        self.find_action = QAction("&Find...", self)
        self.find_action.setShortcut(QKeySequence.StandardKey.Find)
        self.find_action.triggered.connect(self._sidebar.focus_search)

        # Window-level shortcuts (Ctrl+Tab / Ctrl+Shift+Tab), not in a menu.
        self.next_tab_action = QAction("Next Tab", self)
        self.next_tab_action.setShortcuts(QKeySequence.StandardKey.NextChild)
        self.next_tab_action.triggered.connect(self._tabs.next_tab)
        self.previous_tab_action = QAction("Previous Tab", self)
        self.previous_tab_action.setShortcuts(QKeySequence.StandardKey.PreviousChild)
        self.previous_tab_action.triggered.connect(self._tabs.previous_tab)
        self.addAction(self.next_tab_action)
        self.addAction(self.previous_tab_action)

    def _create_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(self.open_action)
        file_menu.addSeparator()
        file_menu.addAction(self.save_action)
        file_menu.addAction(self.save_as_action)
        file_menu.addAction(self.save_copy_action)
        file_menu.addSeparator()
        file_menu.addAction(self.close_action)
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

        edit_menu = self.menuBar().addMenu("&Edit")
        edit_menu.addAction(self.find_action)

    def _handle_open(self) -> None:
        for file_path in prompt_open_pdf_paths(self):
            self.open_path(file_path)

    def open_path(self, file_path: str) -> None:
        """Open the PDF at ``file_path`` in a new tab (or switch to its tab).

        Used by the Open dialog and the command line.
        """
        error = self._tabs.open_file(file_path)
        if error != QPdfDocument.Error.None_:
            QMessageBox.warning(
                self,
                "Could not open PDF",
                f"Failed to open:\n{file_path}\n\nReason: {error.name}",
            )

    def _handle_close(self) -> None:
        index = self._tabs.tab_bar.currentIndex()
        if index >= 0:
            self._close_tabs([index])

    def _close_tabs(self, indices: list[int]) -> None:
        viewers = [self._tabs.viewer_at(index) for index in indices]
        if self._resolve_unsaved_changes([v for v in viewers if v is not None]):
            self._tabs.close_tabs(indices)

    # -- Saving ----------------------------------------------------------------

    def _handle_save(self) -> None:
        if (viewer := self._tabs.current_viewer()) is not None:
            self._save(viewer)

    def _handle_save_as(self) -> None:
        if (viewer := self._tabs.current_viewer()) is not None:
            self._save_as(viewer)

    def _handle_save_copy(self) -> None:
        viewer = self._tabs.current_viewer()
        if viewer is None:
            return
        file_path = prompt_save_pdf_path(
            self, "Save a Copy", copy_path_suggestion(viewer.file_path)
        )
        if not file_path:
            return
        if viewer.file_path and _same_file(file_path, viewer.file_path):
            # A copy over the document's own file is simply a save.
            self._save(viewer)
            return
        if self._is_open_in_other_tab(file_path, viewer):
            return
        try:
            viewer.save_copy(file_path)
        except OSError as error:
            self._show_save_error(file_path, error)

    def _save(self, viewer: PdfViewerWidget) -> bool:
        """Save ``viewer``'s document to its file; ``False`` if not saved."""
        if viewer.file_path is None:
            return self._save_as(viewer)
        return self._write(viewer, viewer.file_path)

    def _save_as(self, viewer: PdfViewerWidget) -> bool:
        """Ask for a path and save ``viewer``'s document there; ``False`` if not saved."""
        file_path = prompt_save_pdf_path(self, "Save As", viewer.file_path or "")
        if not file_path or self._is_open_in_other_tab(file_path, viewer):
            return False
        return self._write(viewer, file_path)

    def _write(self, viewer: PdfViewerWidget, file_path: str) -> bool:
        try:
            viewer.save(file_path)
        except OSError as error:
            self._show_save_error(file_path, error)
            return False
        return True

    def _is_open_in_other_tab(self, file_path: str, viewer: PdfViewerWidget) -> bool:
        """Refuse (with a message) to overwrite a file shown in another tab."""
        index = self._tabs.index_of_path(file_path)
        if index < 0 or self._tabs.viewer_at(index) is viewer:
            return False
        QMessageBox.warning(
            self,
            "File is open",
            f"{Path(file_path).name} is open in another tab.\n\n"
            "Close that tab first, or choose a different name.",
        )
        return True

    def _show_save_error(self, file_path: str, error: OSError) -> None:
        QMessageBox.warning(
            self,
            "Could not save PDF",
            f"Failed to save:\n{file_path}\n\nReason: {_save_error_reason(error)}",
        )

    # -- Unsaved changes ------------------------------------------------------

    def _resolve_unsaved_changes(self, viewers: list[PdfViewerWidget]) -> bool:
        """Ask to save each modified document; ``False`` if closing should stop.

        Stops at the first Cancel, or when a save fails or is cancelled.
        """
        for viewer in viewers:
            if not viewer.is_modified:
                continue
            if viewer is not self._tabs.current_viewer():
                self._tabs.set_current_viewer(viewer)
            answer = self._ask_save_changes(viewer)
            if answer == QMessageBox.StandardButton.Save:
                if not self._save(viewer):
                    return False
            elif answer != QMessageBox.StandardButton.Discard:
                return False
        return True

    def _ask_save_changes(self, viewer: PdfViewerWidget) -> QMessageBox.StandardButton:
        """Save / Don't Save / Cancel prompt for a document with unsaved changes."""
        name = Path(viewer.file_path).name if viewer.file_path else "Untitled"
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Unsaved changes",
            f'Do you want to save the changes to "{name}"?',
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            self,
        )
        box.setInformativeText("Your changes will be lost if you don't save them.")
        box.button(QMessageBox.StandardButton.Discard).setText("Don't Save")
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        box.setEscapeButton(QMessageBox.StandardButton.Cancel)
        return QMessageBox.StandardButton(box.exec())

    # -- Current document ------------------------------------------------------

    def _on_current_viewer_changed(self, viewer: PdfViewerWidget | None) -> None:
        # Restored before the tab's search results arrive, which the result
        # label's "No matches" text depends on.
        self._sidebar.set_search_text(viewer.search_query if viewer else "")
        self._update_document_state()

    def _update_document_state(self) -> None:
        """Update the window title and File/Edit actions for the current tab."""
        viewer = self._tabs.current_viewer()
        if viewer is None:
            self.setWindowTitle(_DEFAULT_TITLE)
        else:
            marker = "*" if viewer.is_modified else ""
            self.setWindowTitle(
                f"{_DEFAULT_TITLE} — {marker}{viewer.file_path or 'Untitled'}"
            )
        document_open = viewer is not None
        self.close_action.setEnabled(document_open)
        self.find_action.setEnabled(document_open)
        self.save_as_action.setEnabled(document_open)
        self.save_copy_action.setEnabled(document_open)
        self.save_action.setEnabled(
            document_open and (viewer.is_modified or viewer.file_path is None)
        )

    def _update_sidebar(self, current_page: int, page_count: int) -> None:
        if page_count <= 0:
            self._sidebar.clear()
        else:
            self._sidebar.set_page_position(current_page, page_count)

    def _jump_to_page(self, page_number: int) -> None:
        if (viewer := self._tabs.current_viewer()) is not None:
            viewer.jump_to_page(page_number)

    def _set_search_query(self, text: str) -> None:
        if (viewer := self._tabs.current_viewer()) is not None:
            viewer.set_search_query(text)

    def _search_next(self) -> None:
        if (viewer := self._tabs.current_viewer()) is not None:
            viewer.search_next()

    def _search_prev(self) -> None:
        if (viewer := self._tabs.current_viewer()) is not None:
            viewer.search_prev()
