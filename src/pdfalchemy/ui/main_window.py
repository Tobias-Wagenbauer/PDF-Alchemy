"""Main application window: menu bar, document tabs, and the sidebar.

Each open PDF gets its own tab (see ``ui/tabs/``), and so does each merge in
progress (see ``ui/merge/``); the sidebar always reflects the current tab.
The File menu saves the current tab's document (Save / Save As / Save a
Copy) and prints it (Print, Ctrl+P); the tab menu prints all selected tabs,
one print dialog and job per document. The Edit menu's "Merge with..."
merges the current document with other open ones, like the tab menu's.
"Compress..." (Edit menu: the current document; tab menu: the selected ones)
saves a smaller copy of each document and opens it.
Closing a tab or the window asks
what to do with unsaved changes. The Help menu lists the keyboard shortcuts
(F1) and shows the About dialog (see ``ui/help/``).
Toolbar, thumbnail panel, and more editing actions (rotate/split/sign) will
be added later.
"""

from __future__ import annotations

import os
import weakref
from pathlib import Path

from pypdf.errors import PyPdfError
from PySide6.QtCore import QByteArray, QCoreApplication, QSettings, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QKeySequence,
)
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QMainWindow, QMessageBox, QSplitter

from pdfalchemy.core.compress import (
    CompressionError,
    CompressionResult,
    CompressionSettings,
    ImageLevel,
)
from pdfalchemy.core.document import PdfDocument
from pdfalchemy.core.info import (
    DocumentInfo,
    format_size,
    read_document_info,
    read_file_status,
    read_signatures,
)
from pdfalchemy.services.compress_service import run_compression
from pdfalchemy.services.file_service import (
    compressed_path_suggestion,
    copy_path_suggestion,
    in_directory,
    prompt_open_pdf_paths,
    prompt_save_pdf_path,
    show_in_explorer,
)
from pdfalchemy.services.print_service import (
    PrintError,
    create_printer,
    print_document,
)
from pdfalchemy.ui.compress_dialog import CompressChoice, ask_compression_settings
from pdfalchemy.ui.drop_overlay import DropOverlay, dropped_files
from pdfalchemy.ui.help import AboutDialog, ShortcutsDialog, shortcut_sections
from pdfalchemy.ui.icons import compress_icon
from pdfalchemy.ui.merge import MergeView
from pdfalchemy.ui.sidebar import DEFAULT_WIDTH as SIDEBAR_DEFAULT_WIDTH
from pdfalchemy.ui.sidebar import SidebarPanel
from pdfalchemy.ui.sidebar.details_section import detail_rows
from pdfalchemy.ui.tabs import DocumentTabWidget
from pdfalchemy.ui.tabs.document_tabs import TabContent
from pdfalchemy.ui.tabs.tab_menu import MergeWithMenu
from pdfalchemy.ui.viewer import PdfViewerWidget

_DEFAULT_TITLE = "PDF Alchemy"
_GEOMETRY_KEY = "mainWindow/geometry"
_LAST_DIRECTORY_KEY = "fileDialogs/lastDirectory"
_DETAILS_GROUPS_KEY = "sidebar/expandedDetailsGroups"
_COMPRESS_LOSSLESS_KEY = "compress/lossless"
_COMPRESS_IMAGES_KEY = "compress/imageLevel"


def compression_outcome(name: str, result: CompressionResult) -> str:
    """``"a.pdf: 4.2 MB → 1.1 MB (−74%)"`` for the summary after compressing."""
    sizes = (
        f"{format_size(result.original_size)} → {format_size(result.compressed_size)}"
    )
    if not result.is_smaller:
        return f"{name}: {sizes}, couldn't be made smaller"
    percent = round(result.saved_fraction * 100)
    return f"{name}: {sizes} ({f'−{percent}%' if percent >= 1 else '<1% smaller'})"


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
        # Created on first print (looking up the printers takes a moment)
        # and kept, so the chosen printer and settings carry over.
        self._printer: QPrinter | None = None
        self._shortcuts_dialog: ShortcutsDialog | None = None
        # The settings last chosen for compressing (read from QSettings first).
        self._compression: CompressionSettings | None = None
        # Document details by document, with the bytes they were read from
        # (they're only read again after an edit).
        self._document_infos: weakref.WeakKeyDictionary[
            PdfDocument, tuple[bytes, DocumentInfo | None]
        ] = weakref.WeakKeyDictionary()

        self._tabs = DocumentTabWidget(self)
        self._sidebar = SidebarPanel(self)
        self._tabs.current_content_changed.connect(self._on_current_content_changed)
        self._tabs.page_position_changed.connect(self._update_sidebar)
        self._tabs.open_requested.connect(self._handle_open)
        self._tabs.close_requested.connect(self._close_tabs)
        self._tabs.merge_requested.connect(self._open_merge)
        self._tabs.print_requested.connect(self._print_tabs)
        self._tabs.compress_requested.connect(self._compress_tabs)
        self._tabs.merge_arrangement_changed.connect(self._update_merge_documents)
        self._tabs.current_document_state_changed.connect(self._update_document_state)
        self._tabs.search_results_changed.connect(self._sidebar.update_search_results)
        self._sidebar.page_jump_requested.connect(self._jump_to_page)
        self._sidebar.search_query_changed.connect(self._set_search_query)
        self._sidebar.search_next_requested.connect(self._search_next)
        self._sidebar.search_prev_requested.connect(self._search_prev)
        self._sidebar.merge_documents_rearranged.connect(self._set_merge_rows)
        self._sidebar.merge_document_visibility_changed.connect(
            self._set_merge_document_visible
        )
        self._sidebar.merge_append_requested.connect(self._append_merge_sources)
        self._sidebar.merge_interleave_requested.connect(self._interleave_merge_sources)
        self._sidebar.merge_save_requested.connect(self._handle_save)
        self._sidebar.details_groups_changed.connect(self._remember_details_groups)
        self._sidebar.reveal_file_requested.connect(self._reveal_file)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.addWidget(self._tabs)
        splitter.addWidget(self._sidebar)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([900 - SIDEBAR_DEFAULT_WIDTH, SIDEBAR_DEFAULT_WIDTH])
        splitter.setChildrenCollapsible(False)
        self.setCentralWidget(splitter)

        # PDFs dropped anywhere on the window are opened. Drag-enter events
        # that child widgets ignore are passed up to the window.
        self.setAcceptDrops(True)
        self._drop_overlay = DropOverlay(self)

        self._create_actions()
        self._create_menu()
        self._restore_details_groups()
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

    def _last_directory(self) -> str:
        """Folder of the file last picked in a file dialog (``""`` if unknown or gone)."""
        settings = self._settings()
        if settings is None:
            return ""
        directory = settings.value(_LAST_DIRECTORY_KEY, "")
        if isinstance(directory, str) and os.path.isdir(directory):
            return directory
        return ""

    def _remember_directory(self, file_path: str) -> None:
        if (settings := self._settings()) is not None:
            settings.setValue(_LAST_DIRECTORY_KEY, str(Path(file_path).parent))

    def _restore_details_groups(self) -> None:
        settings = self._settings()
        if settings is None:
            return
        value = settings.value(_DETAILS_GROUPS_KEY)
        if isinstance(value, str):
            # Stored as one comma-separated string ("" if all collapsed).
            value = value.split(",")
        if isinstance(value, list):
            self._sidebar.set_expanded_details_groups(str(key) for key in value)

    def _remember_details_groups(self, keys: list[str]) -> None:
        if (settings := self._settings()) is not None:
            settings.setValue(_DETAILS_GROUPS_KEY, ",".join(keys))

    def _prompt_save_path(self, title: str, suggested_path: str) -> str:
        file_path = prompt_save_pdf_path(
            self, title, in_directory(suggested_path, self._last_directory())
        )
        if file_path:
            self._remember_directory(file_path)
        return file_path

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._resolve_unsaved_changes(self._tabs.contents()):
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

        self.print_action = QAction("&Print...", self)
        self.print_action.setShortcut(QKeySequence.StandardKey.Print)
        self.print_action.triggered.connect(self._handle_print)

        self.close_action = QAction("&Close", self)
        self.close_action.setShortcut(QKeySequence.StandardKey.Close)
        self.close_action.triggered.connect(self._handle_close)

        self.exit_action = QAction("E&xit", self)
        self.exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.exit_action.triggered.connect(self.close)

        self.find_action = QAction("&Find...", self)
        self.find_action.setShortcut(QKeySequence.StandardKey.Find)
        self.find_action.triggered.connect(self._sidebar.focus_search)

        self.compress_action = QAction(compress_icon(), "Co&mpress...", self)
        self.compress_action.triggered.connect(self._handle_compress)

        # Window-level shortcuts (Ctrl+Tab / Ctrl+Shift+Tab), not in a menu.
        self.next_tab_action = QAction("Next Tab", self)
        self.next_tab_action.setShortcuts(QKeySequence.StandardKey.NextChild)
        self.next_tab_action.triggered.connect(self._tabs.next_tab)
        self.previous_tab_action = QAction("Previous Tab", self)
        self.previous_tab_action.setShortcuts(QKeySequence.StandardKey.PreviousChild)
        self.previous_tab_action.triggered.connect(self._tabs.previous_tab)
        self.addAction(self.next_tab_action)
        self.addAction(self.previous_tab_action)

        self.shortcuts_action = QAction("&Keyboard Shortcuts", self)
        self.shortcuts_action.setShortcuts(QKeySequence.StandardKey.HelpContents)
        self.shortcuts_action.triggered.connect(self._show_shortcuts)

        self.about_action = QAction("&About PDF Alchemy", self)
        self.about_action.triggered.connect(self._show_about)

    def _create_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(self.open_action)
        file_menu.addSeparator()
        file_menu.addAction(self.save_action)
        file_menu.addAction(self.save_as_action)
        file_menu.addAction(self.save_copy_action)
        file_menu.addSeparator()
        file_menu.addAction(self.print_action)
        file_menu.addSeparator()
        file_menu.addAction(self.close_action)
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

        edit_menu = self.menuBar().addMenu("&Edit")
        edit_menu.addAction(self.find_action)
        edit_menu.addSeparator()
        # Lists the documents open when the Edit menu is opened.
        self.merge_with_menu = MergeWithMenu(edit_menu)
        self.merge_with_menu.merge_requested.connect(self._merge_current_with)
        self._merge_with_indices: list[int] = []
        edit_menu.addMenu(self.merge_with_menu)
        edit_menu.aboutToShow.connect(self._update_merge_with_menu)
        edit_menu.addAction(self.compress_action)

        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction(self.shortcuts_action)
        help_menu.addSeparator()
        help_menu.addAction(self.about_action)

    def _show_shortcuts(self) -> None:
        # Modeless, so the list can stay open while trying the shortcuts.
        if self._shortcuts_dialog is None:
            self._shortcuts_dialog = ShortcutsDialog(shortcut_sections(self), self)
        self._shortcuts_dialog.show()
        self._shortcuts_dialog.raise_()
        self._shortcuts_dialog.activateWindow()

    def _show_about(self) -> None:
        AboutDialog(self).exec()

    def _handle_open(self) -> None:
        file_paths = prompt_open_pdf_paths(self, self._last_directory())
        if file_paths:
            self._remember_directory(file_paths[0])
        for file_path in file_paths:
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
        contents = [self._tabs.content_at(index) for index in indices]
        if self._resolve_unsaved_changes([c for c in contents if c is not None]):
            self._tabs.close_tabs(indices)

    def _open_merge(self, indices: list[int]) -> None:
        try:
            self._tabs.open_merge(indices)
        except (ValueError, PyPdfError) as error:
            QMessageBox.warning(
                self,
                "Could not merge",
                f"The documents can't be merged.\n\nReason: {error}",
            )

    def _update_merge_with_menu(self) -> None:
        """Offer the other open documents to merge the current document with."""
        bar = self._tabs.tab_bar
        index = bar.currentIndex()
        candidates = (
            bar.merge_candidates(index)
            if index >= 0 and bar.is_document_tab(index)
            else []
        )
        self._merge_with_indices = [index, *candidates] if candidates else []
        self.merge_with_menu.set_candidates([bar.tabText(i) for i in candidates])

    def _merge_current_with(self, positions: list[int]) -> None:
        if not self._merge_with_indices:
            return
        current, *candidates = self._merge_with_indices
        self._open_merge([current, *(candidates[p] for p in positions)])

    # -- Saving ----------------------------------------------------------------

    def _handle_save(self) -> None:
        if (content := self._tabs.current_content()) is not None:
            self._save(content)

    def _handle_save_as(self) -> None:
        if (content := self._tabs.current_content()) is not None:
            self._save_as(content)

    def _handle_save_copy(self) -> None:
        content = self._tabs.current_content()
        if content is None or not content.can_save:
            return
        file_path = self._prompt_save_path(
            "Save a Copy",
            (
                copy_path_suggestion(content.file_path)
                if content.file_path
                else content.suggested_path
            ),
        )
        if not file_path:
            return
        if content.file_path and _same_file(file_path, content.file_path):
            # A copy over the document's own file is simply a save.
            self._save(content)
            return
        if self._is_open_in_other_tab(file_path, content):
            return
        try:
            content.save_copy(file_path)
        except OSError as error:
            self._show_save_error(file_path, error)

    def _save(self, content: TabContent) -> bool:
        """Save ``content``'s document to its file; ``False`` if not saved."""
        if not content.can_save:
            return False
        if content.file_path is None:
            return self._save_as(content)
        return self._write(content, content.file_path)

    def _save_as(self, content: TabContent) -> bool:
        """Ask for a path and save ``content``'s document there; ``False`` if not saved."""
        if not content.can_save:
            return False
        file_path = self._prompt_save_path("Save As", content.suggested_path)
        if not file_path or self._is_open_in_other_tab(file_path, content):
            return False
        return self._write(content, file_path)

    def _write(self, content: TabContent, file_path: str) -> bool:
        try:
            content.save(file_path)
        except OSError as error:
            self._show_save_error(file_path, error)
            return False
        return True

    def _is_open_in_other_tab(self, file_path: str, content: TabContent) -> bool:
        """Refuse (with a message) to overwrite a file shown in another tab."""
        index = self._tabs.index_of_path(file_path)
        if index < 0 or self._tabs.content_at(index) is content:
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

    # -- Printing --------------------------------------------------------------

    def _handle_print(self) -> None:
        if (content := self._tabs.current_content()) is not None:
            self._print([content])

    def _print_tabs(self, indices: list[int]) -> None:
        contents = [self._tabs.content_at(index) for index in indices]
        self._print([c for c in contents if c is not None])

    def _print(self, contents: list[TabContent]) -> None:
        """Print each document as its own job, with its own print dialog.

        The native dialog can't name the document, so its tab is shown behind
        the dialog. Stops at the first cancel or failure; the tab that was
        current before is current again afterwards.
        """
        printable = [content for content in contents if content.can_save]
        if not printable:
            return
        if self._printer is None:
            self._printer = create_printer()
        previous = self._tabs.current_content()
        try:
            for content in printable:
                self._tabs.set_current_content(content)
                if not self._print_one(content, self._printer):
                    return
        finally:
            if previous is not None:
                self._tabs.set_current_content(previous)

    def _print_one(self, content: TabContent, printer: QPrinter) -> bool:
        """Print ``content``; ``False`` if cancelled or it failed (reported)."""
        current_page = (
            content.page_position()[0] - 1
            if isinstance(content, PdfViewerWidget)
            else None
        )
        try:
            return print_document(
                self, printer, content.title, content.pdf_data(), current_page
            )
        except (PrintError, ValueError, PyPdfError) as error:
            QMessageBox.warning(
                self,
                "Could not print",
                f'Failed to print "{content.title}".\n\nReason: {error}',
            )
            return False

    # -- Compressing -------------------------------------------------------------

    def _handle_compress(self) -> None:
        if (viewer := self._tabs.current_viewer()) is not None:
            self._compress([viewer])

    def _compress_tabs(self, indices: list[int]) -> None:
        viewers = [self._tabs.viewer_at(index) for index in indices]
        self._compress([viewer for viewer in viewers if viewer is not None])

    def _compress(self, viewers: list[PdfViewerWidget]) -> None:
        """Save a compressed copy of each document, one after another.

        Before each document the settings dialog asks how (prefilled with
        the last settings), unless "Apply to all remaining documents" was
        checked and the document isn't signed. Each copy is saved where the
        user picks and opened; a summary of the size reductions follows.
        Cancel in the dialog or the progress stops; the remaining documents
        are left out.
        """
        viewers = [viewer for viewer in viewers if viewer.can_save]
        previous = self._tabs.current_content()
        settings = self._compression_settings()
        ask = True
        outcomes: list[str] = []
        opened = False
        for position, viewer in enumerate(viewers, start=1):
            self._tabs.set_current_content(viewer)
            name = viewer.title
            data = self._compression_source(viewer)
            if data is None:
                continue
            signed = bool(read_signatures(data))
            if ask or signed:
                answer = ask_compression_settings(
                    self,
                    name,
                    settings,
                    position=position,
                    count=len(viewers),
                    signed=signed,
                    # Asked again only because of the signature.
                    apply_to_remaining=not ask,
                )
                if answer.choice is CompressChoice.CANCEL:
                    break
                settings = answer.settings
                self._remember_compression_settings(settings)
                if answer.choice is CompressChoice.SKIP:
                    continue
                ask = not answer.apply_to_remaining
            title = (
                f"{name} ({position} of {len(viewers)})" if len(viewers) > 1 else name
            )
            try:
                result = run_compression(self, title, data, settings)
            except CompressionError as error:
                QMessageBox.warning(
                    self,
                    "Could not compress",
                    f'Failed to compress "{name}".\n\nReason: {error}',
                )
                outcomes.append(f"{name}: couldn't be compressed")
                continue
            if result is None:
                break
            outcome = compression_outcome(name, result)
            if result.is_smaller:
                saved_path = self._save_compressed(viewer, result.data)
                opened = opened or bool(saved_path)
                outcome += (
                    f", saved as {Path(saved_path).name}"
                    if saved_path
                    else ", not saved"
                )
            else:
                outcome += ", not saved"
            outcomes.append(outcome)
        if not opened and previous is not None:
            self._tabs.set_current_content(previous)
        if outcomes:
            self._show_compression_summary(outcomes)

    def _compression_source(self, viewer: PdfViewerWidget) -> bytes | None:
        """The PDF to compress; asks about unsaved edits first (``None``: skip)."""
        if not viewer.is_modified:
            return viewer.pdf_data()
        answer = self._ask_save_before_compressing(viewer)
        if answer == QMessageBox.StandardButton.Save:
            return viewer.pdf_data() if self._save(viewer) else None
        if answer != QMessageBox.StandardButton.Discard or not viewer.file_path:
            return None
        try:
            return Path(viewer.file_path).read_bytes()
        except OSError as error:
            QMessageBox.warning(
                self,
                "Could not compress",
                f"Failed to read:\n{viewer.file_path}\n\n"
                f"Reason: {_save_error_reason(error)}",
            )
            return None

    def _ask_save_before_compressing(
        self, viewer: PdfViewerWidget
    ) -> QMessageBox.StandardButton:
        """Save / Use Saved Version / Cancel for a document with unsaved changes."""
        box = QMessageBox(
            QMessageBox.Icon.Question,
            "Unsaved changes",
            f'"{viewer.title}" has unsaved changes.',
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            self,
        )
        box.setInformativeText(
            "Save them and compress the document, or compress the version "
            "last saved without them?"
        )
        use_saved = box.button(QMessageBox.StandardButton.Discard)
        use_saved.setText("Use Saved Version")
        use_saved.setEnabled(bool(viewer.file_path))
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        box.setEscapeButton(QMessageBox.StandardButton.Cancel)
        return QMessageBox.StandardButton(box.exec())

    def _save_compressed(self, viewer: PdfViewerWidget, data: bytes) -> str:
        """Ask where to save the compressed copy, save and open it ("" if not saved)."""
        suggestion = compressed_path_suggestion(viewer.file_path or viewer.title)
        while True:
            file_path = self._prompt_save_path("Save Compressed Copy", suggestion)
            if not file_path:
                return ""
            # The open document would no longer match its file.
            if self._tabs.index_of_path(file_path) < 0:
                break
            QMessageBox.warning(
                self,
                "File is open",
                f"{Path(file_path).name} is open in a tab.\n\n"
                "Close that tab first, or choose a different name.",
            )
            suggestion = file_path
        try:
            Path(file_path).write_bytes(data)
        except OSError as error:
            self._show_save_error(file_path, error)
            return ""
        self.open_path(file_path)
        return file_path

    def _show_compression_summary(self, outcomes: list[str]) -> None:
        QMessageBox.information(self, "Compression finished", "\n".join(outcomes))

    def _compression_settings(self) -> CompressionSettings:
        if self._compression is not None:
            return self._compression
        default = CompressionSettings()
        settings = self._settings()
        if settings is None:
            return default
        lossless = settings.value(_COMPRESS_LOSSLESS_KEY, default.lossless, type=bool)
        level = settings.value(_COMPRESS_IMAGES_KEY, default.image_level.name)
        return CompressionSettings(
            bool(lossless),
            ImageLevel.__members__.get(str(level), default.image_level),
        )

    def _remember_compression_settings(self, compression: CompressionSettings) -> None:
        self._compression = compression
        if (settings := self._settings()) is not None:
            settings.setValue(_COMPRESS_LOSSLESS_KEY, compression.lossless)
            settings.setValue(_COMPRESS_IMAGES_KEY, compression.image_level.name)

    # -- Unsaved changes ------------------------------------------------------

    def _resolve_unsaved_changes(self, contents: list[TabContent]) -> bool:
        """Ask to save each modified document; ``False`` if closing should stop.

        Stops at the first Cancel, or when a save fails or is cancelled.
        """
        for content in contents:
            if not content.is_modified:
                continue
            if content is not self._tabs.current_content():
                self._tabs.set_current_content(content)
            answer = self._ask_save_changes(content)
            if answer == QMessageBox.StandardButton.Save:
                if not self._save(content):
                    return False
            elif answer != QMessageBox.StandardButton.Discard:
                return False
        return True

    def _ask_save_changes(self, content: TabContent) -> QMessageBox.StandardButton:
        """Save / Don't Save / Cancel prompt for a document with unsaved changes.

        Save is disabled if there is nothing to save (an empty merge).
        """
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Unsaved changes",
            f'Do you want to save the changes to "{content.title}"?',
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            self,
        )
        box.setInformativeText("Your changes will be lost if you don't save them.")
        box.button(QMessageBox.StandardButton.Discard).setText("Don't Save")
        if content.can_save:
            box.setDefaultButton(QMessageBox.StandardButton.Save)
        else:
            box.button(QMessageBox.StandardButton.Save).setEnabled(False)
            box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.setEscapeButton(QMessageBox.StandardButton.Cancel)
        return QMessageBox.StandardButton(box.exec())

    # -- Current document ------------------------------------------------------

    def _on_current_content_changed(self, content: TabContent | None) -> None:
        self._sidebar.show_merge_sections(isinstance(content, MergeView))
        if isinstance(content, MergeView):
            self._sidebar.reset_quick_merge(content.source_names())
        self._update_merge_documents()
        # Restored before the tab's search results arrive, which the result
        # label's "No matches" text depends on.
        self._sidebar.set_search_text(
            content.search_query if isinstance(content, PdfViewerWidget) else ""
        )
        self._update_document_state()

    def _update_document_state(self) -> None:
        """Update the window title and File/Edit actions for the current tab."""
        content = self._tabs.current_content()
        if content is None:
            self.setWindowTitle(_DEFAULT_TITLE)
        else:
            marker = "*" if content.is_modified else ""
            self.setWindowTitle(
                f"{_DEFAULT_TITLE} — {marker}{content.file_path or content.title}"
            )
        can_save = content is not None and content.can_save
        if isinstance(content, MergeView):
            self._sidebar.set_merged_has_pages(can_save)
        self.close_action.setEnabled(content is not None)
        self.find_action.setEnabled(isinstance(content, PdfViewerWidget))
        self.save_as_action.setEnabled(can_save)
        self.save_copy_action.setEnabled(can_save)
        self.print_action.setEnabled(can_save)
        self.compress_action.setEnabled(
            can_save and isinstance(content, PdfViewerWidget)
        )
        self.save_action.setEnabled(
            can_save and (content.is_modified or content.file_path is None)
        )
        self._update_file_details()

    def _update_file_details(self) -> None:
        """Show the current document's details in the sidebar (none for merges)."""
        content = self._tabs.current_content()
        pdf = content.pdf if isinstance(content, PdfViewerWidget) else None
        if pdf is None or pdf.file_path is None:
            self._sidebar.clear_file_details()
            return
        self._sidebar.set_file_details(
            detail_rows(
                pdf.file_path,
                pdf.is_modified,
                read_file_status(pdf.file_path),
                self._document_info(pdf),
            )
        )

    def _document_info(self, pdf: PdfDocument) -> DocumentInfo | None:
        cached = self._document_infos.get(pdf)
        if cached is not None and cached[0] is pdf.data:
            return cached[1]
        try:
            info = read_document_info(pdf.data)
        except PyPdfError, ValueError:
            info = None
        self._document_infos[pdf] = (pdf.data, info)
        return info

    def _reveal_file(self, file_path: str) -> None:
        show_in_explorer(file_path)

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

    # -- Current merge -----------------------------------------------------------

    def _current_merge(self) -> MergeView | None:
        content = self._tabs.current_content()
        return content if isinstance(content, MergeView) else None

    def _update_merge_documents(self) -> None:
        if (view := self._current_merge()) is None:
            return
        arrangement = view.arrangement
        names = view.source_names()
        self._sidebar.set_merge_documents(
            names,
            arrangement.rows(),
            [arrangement.is_visible(source) for source in range(len(names))],
            arrangement.capacity,
        )

    def _set_merge_rows(self, rows: list[int | None]) -> None:
        if (view := self._current_merge()) is not None:
            view.set_source_rows(rows)

    def _set_merge_document_visible(self, source: int, visible: bool) -> None:
        if (view := self._current_merge()) is not None:
            view.set_source_visible(source, visible)

    def _append_merge_sources(self, sources: list[int]) -> None:
        if (view := self._current_merge()) is not None:
            view.append_sources(sources)

    def _interleave_merge_sources(self, sources: list[int]) -> None:
        if (view := self._current_merge()) is not None:
            view.interleave_sources(sources)

    # -- Drag and drop -------------------------------------------------------

    def _accept_pdf_drag(self, event: QDragMoveEvent) -> list[str]:
        """Accept a drag carrying PDFs (as a copy) and return them, or ignore it."""
        pdfs, skipped = dropped_files(event.mimeData())
        # A "move" would let Explorer delete the dropped files.
        if not pdfs or not event.possibleActions() & Qt.DropAction.CopyAction:
            event.ignore()
            self._drop_overlay.hide()
            return []
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if not self._drop_overlay.isVisible():
            self._drop_overlay.show_for(pdfs, skipped)
        return pdfs

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        self._accept_pdf_drag(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        self._accept_pdf_drag(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._drop_overlay.hide()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        pdfs = self._accept_pdf_drag(event)
        self._drop_overlay.hide()
        if pdfs:
            # Opened after the drop returns: an error message box shown
            # during the drop would block the app the files came from.
            QTimer.singleShot(0, lambda: self._open_dropped(pdfs))

    def _open_dropped(self, file_paths: list[str]) -> None:
        self.activateWindow()
        for file_path in file_paths:
            self.open_path(file_path)
