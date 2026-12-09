# Changelog

All notable changes to this project will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Compress: Edit → Compress... (current document) and the tab menu's
  "Compress..." / "Compress N documents..." (selected tabs) save a smaller
  copy of each document. Choose a lossless cleanup (pages look the same)
  and/or image compression (Low 300 DPI, Medium 150 DPI, High 96 DPI, as
  JPEG); the last settings are remembered. For several documents the
  dialog comes before each one, with "Skip" and "Apply to all remaining
  documents". Signed documents get a warning that the copy's signature
  won't be valid; unsaved edits are saved first or left out. A progress
  dialog shows each step (cancellable). Each copy is saved as
  `<name>_compressed.pdf` (suggested next to the original) and opened; a
  summary shows how much smaller each one got. New dependency: `pikepdf`.
- Sidebar file details: for document tabs, the bottom of the sidebar shows
  details of the document in four collapsible groups — File (name, folder,
  size, last modified, saved / unsaved / read-only; clicking the folder
  shows the file in Explorer), Document (PDF version, page size, whether
  the pages have a text layer or look scanned), Metadata (title, author,
  subject, keywords, creator, producer, dates) and Security (digital
  signatures with signer and time, encryption and its restrictions).
  Signatures are detected, not verified. A signed document with unsaved
  edits gets a warning that saving breaks the signatures. The expanded
  groups are shared by all tabs and remembered across restarts.
- Merge tab: several pages of one source document can be selected
  (Ctrl+click adds or removes a page, Shift+click selects the pages from
  the last clicked one; a plain click selects just one page, clicking next
  to the pages clears the selection) and dragged into the merged document
  together, where they're placed in page order. Selected pages get an
  accent border and tint; the drag image shows how many pages are dragged.
- Drag & drop: PDF files dropped anywhere on the window open in their own
  tabs. While they're dragged over the window, an overlay says what the
  drop will open (and how many non-PDF items will be skipped).

## [1.0.0] - 2026-12-08

First stable release.

### Added

- Help menu: "Keyboard Shortcuts" (F1) opens a list of all shortcuts,
  grouped by topic, with where each one works ("Available in": anywhere,
  document tab, merge tab, search field, ...); it can stay open while using
  the app. "About PDF Alchemy" shows the version, description, copyright,
  MIT license, links to the website and bug reports, a note on AI-assisted
  development, and the versions of Python, Qt, PySide6, pypdf and the OS,
  which "Copy system info" copies for bug reports.

- Printing: File → Print... (Ctrl+P) prints the current tab; the tab menu's
  "Print..." ("Print N documents..." for a multi-selection) prints the
  selected tabs. Each document gets its own native print dialog (page
  range, current page, copies; the printer and settings carry over to the
  next document) and its own print job, with its tab shown behind the
  dialog. Cancelling a dialog skips the remaining documents. Unsaved edits
  and merge tabs print as shown; pages are fit to the paper and landscape
  pages are turned to fit portrait paper (and vice versa).
- File dialogs remember the folder last used (persisted in `QSettings`, so
  also across restarts): File → Open starts there, and Save As / Save a Copy
  use it when the suggested file name has no folder of its own.
- Document tabs: several PDFs can be open at once, each in its own tab
  (`ui/tabs/`). File → Open allows selecting several files, each opening in a
  new tab; opening a file that is already open switches to its tab. Each tab
  keeps its own viewer, so scroll position, zoom and search (including the
  sidebar's search text) are restored when switching back.
- Tabs can be reordered by dragging and switched with Ctrl+Tab /
  Ctrl+Shift+Tab. Ctrl+click toggles a tab in the selection, Shift+click
  selects a range.
- Each tab has a close button (X) on its left, and a "..." button and a
  placeholder "open in new window" button (tooltip only, not implemented
  yet) on its right. The "..." button
  and right-click open a menu headed by the file name ("name.pdf + N more"
  for a multi-selection) with a Close action that closes all selected tabs.
- Small painted line icons (`ui/icons.py`: close, pop-out, more, fit to
  width/height).
- "Fit page to width" and "Fit page to height" buttons in a second row of
  the floating zoom control, with tooltips. Each fits the current page once,
  scrolling sideways to it when pages of different widths share the view;
  fit to height also scrolls the page fully into view.
- Previous / next page: ← / → buttons around the sidebar's page field and
  the Left/Right arrow keys while the page view has focus (they no longer
  scroll sideways). Each step puts the page's start at the top of the view
  and stops at the first/last page. The page view gets keyboard focus when
  a document opens, and keeps it across tab switches.
- Saving: File → Save (Ctrl+S), Save As... (Ctrl+Shift+S) and Save a
  Copy... (keeps the tab on the original file). A tab with unsaved changes
  shows `*` before its name (also in the window title), and Save is only
  enabled then. Closing such tabs or the window asks Save / Don't Save /
  Cancel for each one. Saving writes a temporary file and replaces the
  target, so a failed save (read-only file, file open in another program)
  leaves the original intact and reports the reason; saving over a file
  that is open in another tab is refused.
- `core/document.py`: `PdfDocument`, the in-memory editable model (bytes,
  file path, unsaved-changes flag). Edits go through `PdfDocument.apply()` /
  `PdfViewerWidget.apply_edit()`, which re-renders the page view keeping
  zoom, scroll position and search. Saving rewrites the whole file, so it
  invalidates existing digital signatures.
- Merging (first draft, up to 10 documents): the tab menu has "Merge
  with..." for a single tab (a checklist of the other open documents that
  stays open while checking, then "Merge") and "Merge all files" for
  several selected tabs (disabled with a tooltip beyond 10). Either opens a
  "Merging" tab, marked unsaved from the start, with pop-out and close
  buttons but no "..." menu. Each document gets a column of its pages
  (about 2.5 per column height) left or right of the merged document in
  the centre; by default the first half go left and the rest right, in tab
  order. As many columns are shown as fit next to the merged document
  (pages are never scaled down); if there are more documents than that,
  the first ones in tab order are shown, split evenly left and right, and
  the hidden ones sit at the outer ends. When the window gets narrower, the
  outermost columns are hidden, keeping both sides balanced. The sidebar's
  "Documents" list shows the
  documents top to bottom in their left-to-right order, split by a "Merged
  document" row: dragging a row rearranges the columns (also across
  sides), and its checkbox shows or hides the column (the count reads e.g.
  "3 of 6 shown · room for 4";
  without room, empty checkboxes are disabled). Pages are dragged into
  "Drag page here" drop zones (one page-sized
  placeholder at first, then short zones before, between and after the
  pages), or double-clicked to add them at the end. Each drop zone is
  split 4:1 into the drop area and an "Add empty" button styled like it
  (text shown when there's room, otherwise just the icon with a tooltip);
  the empty page is sized like the neighbouring page, A4 if empty. Each
  source column's header has a "..." menu to "Append remaining pages to
  top" or "to bottom" of the merged document (in page order).
  A used page leaves a short outline with its page
  number in its column; the "x" above a merged page puts it back. Merged
  pages can be dragged to another drop zone to reorder them. The merge
  works on a snapshot of the documents (including unsaved edits). Saving
  (Ctrl+S, File → Save / Save As..., or the "Save merged document..."
  button at the bottom of the merge sidebar, enabled once there are pages)
  asks for a file name, suggesting "Merged.pdf" ("Merged (2).pdf", ... if
  taken) in the first document's folder, and turns the tab into a normal
  document tab; Save a Copy... writes the file and keeps the merge tab;
  closing an unsaved merge tab always asks first. Below "Documents", the
  sidebar shows "Quick merge" and "Detailed merge" (empty) instead of the
  page and search sections. Quick merge has two buttons, "Append" and
  "Interleave", which open the same panel: a list of the documents (drag
  to reorder, uncheck to leave one out) and an "Append now" / "Interleave
  now" button. Append fills the merged document with all pages of the
  checked documents, one document after another; Interleave takes one page
  of each checked document in turn (all first pages in list order, then
  all second pages, ...; a document out of pages is skipped). The result is
  exactly as if placed by hand; the unchecked documents' pages stay in
  their columns. If the merged document already has pages, "Replace
  current merge" must be checked first.
  `core/merge.py` (`MergeModel`) holds the merge state and builds the PDF;
  the UI is in `ui/merge/`.

### Changed

- Tabs can show other content than a document viewer (a merge in
  progress): `DocumentTabWidget` emits `current_content_changed` (was
  `current_viewer_changed`) and offers `content_at()` / `current_content()`
  / `contents()`; `current_viewer()` / `viewer_at()` return only viewers.
  `PdfViewerWidget` gained `title` and `can_save`.
- The viewer renders the document from memory instead of from the file, so
  an open PDF is no longer locked on disk (Windows would refuse to overwrite
  it). `DocumentTabWidget` now emits `close_requested` instead of closing
  tabs itself, so `MainWindow` can ask about unsaved changes first.
- A newly opened document now shows its whole first page (fit to page,
  `ZoomController.fit_to_page`, formerly `fit_to_width`); this view is 100%.
- The sidebar's page indicator is a single row (`[←] [3] of 12 [→]`) with a
  smaller page field (13pt instead of 20pt).
- File → Close closes the current tab. `PdfViewerWidget` now exposes
  `file_path`, `page_position()`, `search_query` and `search_results` so a
  tab's state can be restored. `services/file_service.prompt_open_pdf_path`
  was replaced by `prompt_open_pdf_paths` (multi-select).

## [0.2.0] - 2026-10-16

### Added

- The main window's size and position are remembered between sessions
  (`QSettings`, restored with `restoreGeometry`; skipped when no organization
  name is set, e.g. in tests).

### Fixed

- Search navigation at high zoom: `QPdfPageNavigator.jump()` ignores the
  target location in multi-page mode, so a match low on a zoomed page could
  stay out of view. The viewer now scrolls itself (`PageLayout.scroll_to_reveal`):
  the view stays put while the match lies in the central 70% of the viewport
  and otherwise centres on it (per axis). `match_activated` now carries the
  match's bounding rectangle.
- The search highlight overlay was not resized together with the page view,
  so highlights (including the active match marker) were clipped below roughly
  half of the viewport height. The overlay now follows the viewport's real
  geometry via an event filter.

## [0.1.0]

### Added

- Initial project scaffolding: folder structure, documentation
  (`README.md`, `docs/ARCHITECTURE.md`, `docs/FEATURES.md`,
  `docs/TECH_STACK.md`, `docs/DEVELOPMENT.md`), `pyproject.toml`,
  `.gitignore`, and MIT `LICENSE`.
- Development environment: conda environment `pdf_alchemy` (Python 3.14)
  created, with runtime dependencies (`PySide6`, `pypdf`, `reportlab`,
  `pyhanko`) and dev dependencies (`pytest`, `pytest-qt`, `pyinstaller`,
  `black`, `ruff`) installed and smoke-tested, including `PySide6`'s
  `QtPdf`/`QtPdfWidgets` modules.
- `requirements.txt` — pinned snapshot of the full environment via
  `pip freeze`, for reproducible setup.
- Bare-minimum PDF viewer: open a PDF via the native Windows file dialog,
  view it (scrollable, fit-to-width rendering via `QPdfView`/`QPdfDocument`),
  and close it. Implemented across the planned architecture layers:
  - `services/file_service.py` — native open-file dialog, filtered to PDFs
  - `ui/viewer_widget.py` — `PdfViewerWidget` wrapping `QPdfView`/`QPdfDocument`
  - `ui/main_window.py` — `MainWindow` with File → Open/Close/Exit menu
  - `app.py` / `__main__.py` — `QApplication` bootstrap, runnable via
    `python -m pdfalchemy`
  - Package installed in editable mode (`pip install -e .`) in `pdf_alchemy`
- Design system: [`docs/DESIGN.md`](DESIGN.md) defines the visual language
  (dark/black surfaces, deep purple accent, typography, spacing, shape,
  component rules), implemented as:
  - `resources/styles/dark.qss` — the Qt stylesheet applying the palette to
    the menu bar, menus, sidebar, splitter, scrollbars, buttons, tooltips
  - `ui/theme.py` — `Colors` token constants and `apply_theme(app)`, called
    once at startup from `app.py`
- Page position sidebar: a right-hand panel (`ui/sidebar_panel.py`,
  `SidebarPanel`) showing the current/total page, placed next to the PDF
  viewer in a `QSplitter` (`ui/main_window.py`). `PdfViewerWidget` now emits
  `page_position_changed(current_page, page_count)`, sourced from
  `QPdfDocument.pageCountChanged` and `QPdfPageNavigator.currentPageChanged`,
  so the sidebar stays in sync without `ui/main_window.py` touching Qt's PDF
  internals directly.
- Editable current-page field: the sidebar's current-page display is now a
  `QLineEdit` (`ui/sidebar_panel.py`). Committing an edit (Enter or focus
  loss) clamps the typed value to the valid page range and emits
  `page_jump_requested(page_number)`, which `ui/main_window.py` connects to
  `PdfViewerWidget.jump_to_page()` — using
  `QPdfPageNavigator.jump(page_index, QPointF(0, 0))` to scroll to the start
  (top-left) of that page. In-progress typing is preserved even if a
  scroll-driven update arrives while the field has focus.
- Zoom: Ctrl (Strg) + mouse wheel zooms around the cursor, and a floating
  control at the top-right of the viewer (`ZoomControl` in
  `ui/viewer_widget.py`) shows the current zoom (100% = fit-to-width on
  load), updates live while zooming, steps through fixed levels with its
  `+`/`-` buttons (10%–500%), and resets to 100% when the percentage is
  clicked.
- Empty-state card: when no document is open (on startup and after
  File → Close), the viewer now shows a centered card (`EmptyStateView` in
  `ui/viewer_widget.py`) with the app icon, a "No PDF open" heading, and an
  "Open PDF..." button (wired to `PdfViewerWidget.open_requested`, which
  `ui/main_window.py` connects to the same handler as File → Open), instead
  of the previous blank scroll area.
- Find in document: a "Search" field in the sidebar (`ui/sidebar_panel.py`)
  auto-searches (debounced, 3-character minimum) using Qt's built-in
  `QPdfSearchModel`, which extracts and matches text off the UI thread so
  results stream in live even on large PDFs. `PdfViewerWidget` jumps to the
  first match as soon as any are found, shows "x of y" (with "..." while
  still searching) via `search_results_changed`, and highlights every match
  on the visible pages with a custom-painted overlay
  (`SearchHighlightOverlay`) — all matches in amber, the current one in the
  accent purple — since `QPdfView` only highlights a single match natively.
  Next/previous (wrapping) via the sidebar's ▲/▼ buttons or Enter/Shift+Enter
  in the field; Ctrl+F (Edit → Find...) focuses the field; closing or
  reloading the document clears the search.

### Changed

- The page indicator no longer relies on `QPdfPageNavigator.currentPage()`,
  which is inaccurate when several pages are visible (zoomed out).
  `PdfViewerWidget` now derives the current page from the scroll position
  (page with the largest visible area; last page at the bottom) and reports
  the requested page right after a sidebar jump.

- The current-page field's "it's an input" affordance (background tint +
  border) is now always visible, not just on hover — the previous
  transparent/invisible default made it easy to miss that the number was
  editable. Hover and focus states remain as progressively stronger
  highlights on top of that base styling.

- UI code structure: the monolithic `ui/viewer_widget.py` and
  `ui/sidebar_panel.py` were split into packages, with no behaviour change.
  `ui/viewer/` now holds `viewer_widget.py` (thin coordinator), `zoom.py`
  (`ZoomController` + `ZoomControl`), `search.py` (`SearchController`),
  `overlays.py` (`SearchHighlightOverlay`), `empty_state.py`, and
  `page_layout.py` (`PageLayout`, a Qt-free page-geometry model that is
  rebuilt automatically when zoom/viewport change). `ui/sidebar/` holds
  `sidebar_panel.py` plus `page_nav_section.py` and `search_section.py`.

### Tests

- Added `tests/test_page_layout.py` (pure unit tests for `PageLayout`) and
  `tests/test_viewer_smoke.py` (headless `pytest-qt` test of open, jump, zoom,
  search, and highlight painting through `MainWindow`).

### Fixed

- Closing a document used to leave the last-viewed page and its scrollbar
  stuck on screen: `QPdfView` doesn't recompute its scroll range on its own
  when the document closes. `PdfViewerWidget` now forces a re-layout (by
  toggling the view's zoom mode) whenever the page count drops to zero, and
  hides the scroll area entirely in favor of the empty-state card.

