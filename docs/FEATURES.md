# Features

Detailed breakdown of planned features, their implementation approach, and
status. Update the **Status** column as work progresses.

Status legend: 📋 Planned · 🔨 In progress · ✅ Done

## UI & design system

| Feature | Description | Implementation approach | Status |
|---|---|---|---|
| Dark theme (black + deep purple accent) | App-wide visual theme per the design system | `resources/styles/dark.qss` applied via `ui/theme.apply_theme()`; tokens documented in [`docs/DESIGN.md`](DESIGN.md) | ✅ |

## Core PDF operations

| Feature | Description | Implementation approach | Status |
|---|---|---|---|
| Open & view | Open a PDF (via native file dialog) and render pages for viewing | `QPdfDocument` + `QPdfView`, wired through `services/file_service.py` → `ui/viewer/viewer_widget.py` → `ui/main_window.py` | ✅ (bare minimum: open, view, close) |
| Document tabs | Several PDFs open at once, one per tab; switch, reorder (drag), multi-select (Ctrl/Shift+click) and close tabs (X button, or "..." / right-click menu for the selection) | `ui/tabs/`: `DocumentTabWidget` keeps one `PdfViewerWidget` per tab (scroll, zoom and search are per tab); `DocumentTabBar` subclasses `QTabBar`. The per-tab "open in new window" button is a placeholder | ✅ |
| Page position indicator | Right-hand sidebar showing current/total page | `ui/sidebar/page_nav_section.py`, driven by `PdfViewerWidget.page_position_changed` (from `QPdfPageNavigator`/`QPdfDocument`) | ✅ |
| Jump to page | Type a page number in the sidebar and jump the view to its start | Editable `QLineEdit` in `ui/sidebar/page_nav_section.py` emits `page_jump_requested`; `PdfViewerWidget.jump_to_page()` calls `QPdfPageNavigator.jump(page_index, QPointF(0, 0))` | ✅ |
| Previous / next page | Step one page, with the page's start at the top of the view; stops at the first/last page | ← / → buttons around the page field in `ui/sidebar/page_nav_section.py` (via `page_jump_requested`), and the Left/Right arrow keys while the page view has focus (`PdfViewerWidget.next_page()` / `previous_page()`; they replace sideways scrolling). The page view is focused when a document opens | ✅ |
| Page thumbnails | Sidebar list of page previews for navigation | Low-res renders via `QPdfDocument.render()` | 📋 |
| Zoom & pan | Zoom in/out and pan around a page | `QPdfView` in `MultiPage` mode; Ctrl+wheel and a floating `-`/`100%`/`+` control zoom 10%–500% (100% = whole first page visible on load). A second row of the control has "fit page to width" and "fit page to height" buttons, which fit the current page once (fit to height also scrolls that page fully into view). Panning is via scrolling | ✅ |
| Find in document | Auto-search (debounced, 3+ chars) for text, "x of y" counter, next/prev navigation, all matches highlighted on the page | `QPdfSearchModel` (Qt's built-in async text search) + a custom-painted overlay in `ui/viewer/overlays.py` (state in `ui/viewer/search.py`); search UI lives in `ui/sidebar/search_section.py`; Ctrl+F / Edit → Find... focuses it | ✅ |
| File details | Bottom of the sidebar (document tabs only), in four collapsible groups: **File** (name, folder — click to show the file in Explorer — size, last modified on disk, saved / unsaved changes / read-only), **Document** (PDF version, page size or "Mixed sizes", text layer: yes / "No — looks scanned" / on N of M pages), **Metadata** (title, author, subject, keywords, creator, producer, created, modified), **Security** (signatures with signer and time, encryption and what it forbids). A warning (and ⚠ on the Security header) when a signed document has unsaved edits, since saving rewrites the file and breaks the signatures. The expanded groups are the same for all tabs and remembered across restarts. Long values are elided (full text as tooltip, right-click → Copy) | `core/info.py` (no Qt): `read_document_info()` via `pypdf` (text layer from the content streams' text operators; signer/time from the signature's CMS data via `asn1crypto`; signatures are detected, not verified — only their byte range is checked against the file), `read_file_status()`. UI in `ui/sidebar/details_section.py`; `MainWindow` caches the details per document until it's edited and keeps the expanded groups in `QSettings` | ✅ |
| Rotate pages | Rotate one or more selected pages (90/180/270°) | `pypdf` `PageObject.rotate()` | 📋 |
| Combine PDFs | Merge up to 10 open documents page by page: tab menu "Merge with..." (check the other documents; also in the Edit menu for the current tab) or "Merge all files" (selected tabs) opens a "Merging" tab (unsaved from the start; pop-out and close but no "..." menu). Each source document gets a column (about 2.5 pages per column height), left or right of the larger centre column; as many columns are shown as fit next to the merged document, never scaled down. Each column header has a "..." menu to append its remaining (unused) pages to the top or bottom of the merged document. The sidebar's Documents list (top to bottom = left to right, split by a "Merged document" row) rearranges them by drag and shows/hides them by checkbox. Drag pages into drop zones in the centre ("Drag page here", with an "Add empty" button taking the last fifth that adds an empty page sized like its neighbour), or double-click one to add it at the end. Ctrl+click / Shift+click (range from the last clicked page) select several unused pages of one source; dragging one of them drops them all, in page order (a plain click selects one page, clicking next to the pages clears the selection). Used pages leave a short outline with their page number; the "x" above a merged page puts it back. Merged pages can be dragged to another drop zone to reorder. Quick merge "Append" / "Interleave" (sidebar) list the documents to reorder by drag and check/uncheck; "Append now" puts all pages of the checked ones into the merged document one document after another, "Interleave now" one page of each in turn (all first pages, then all second pages, ...; documents out of pages are skipped). The unchecked ones stay available for placing pages by hand; if the merged document already has pages, "Replace current merge" must be checked first. Saving (Ctrl+S, File menu, or the "Save merged document..." button at the bottom of the merge sidebar) asks for a file name, suggesting "Merged.pdf" in the first document's folder, and the tab becomes a normal document tab; Save a Copy keeps the merge tab | `core/merge.py` `MergeModel` over snapshots of the sources (incl. unsaved edits), built with `pypdf` `PdfWriter.add_page()` / `add_blank_page()`; `MergeModel.append_sources()` / `interleave_sources()` for the quick merges; UI in `ui/merge/` (`SourceArrangement` for the column layout), sidebar sections in `ui/sidebar/merge_sections.py`. Undo/redo 📋 | 🔨 |
| Remove pages | Delete selected pages from a document | Build new `PdfWriter`, skip removed indices | 📋 |
| Split PDF | Cut a document into multiple PDFs by page ranges | Iterate ranges, write each as a separate `PdfWriter` output | 📋 |
| Compress | Save a smaller copy of a document: Edit → Compress... (current document) or the tab menu's "Compress..." / "Compress N documents..." (selected document tabs; not merge tabs). A dialog offers a **lossless cleanup** (pages look exactly the same) and/or **image compression**: Low (max. 300 DPI, JPEG quality 85), Medium (150 DPI, 75) or High (96 DPI, 60), at the size each image is shown. The last settings are prefilled (remembered across restarts). For several documents the dialog comes before each one ("Skip" leaves one out, "Apply to all remaining documents" stops asking, except for signed documents). Signed documents get a warning that the copy's signature won't be valid. A document with unsaved edits asks first: save them, or compress the version last saved. A progress dialog says what's happening (cancellable). Each copy is saved via the save dialog, suggested as `<name>_compressed.pdf` next to the original, and opened in a new tab; copies that aren't smaller aren't saved. A summary shows the size reduction in % per document | `core/compress.py` (no Qt): `pikepdf` (qpdf) rewrites the file (Flate level 9, object streams, unused resources/thumbnails/old revisions dropped, identical images and forms stored once); images are found by following the pages' drawing operators (their shown size gives the effective DPI), downsampled and re-encoded with Pillow (1-bit, 16-bit, CMYK, JPEG 2000 images and masks are kept, as are images that wouldn't get clearly smaller). Runs on a worker thread (`services/compress_service.py`); dialog in `ui/compress_dialog.py`; flow in `ui/main_window.py` | ✅ |
| Reorder pages | Drag-and-drop page reordering in the thumbnail panel | Reorder page list, rebuild `PdfWriter` output | 📋 |

## Signing

| Feature | Description | Implementation approach | Status |
|---|---|---|---|
| Visual signature stamp | Draw, type, or upload a signature image and place it on a page | `reportlab` overlay merged onto the target page via `pypdf` | 📋 |
| Cryptographic signature | Apply a PAdES-compliant digital signature using a certificate | `pyHanko` signing with a PKCS#12/PEM certificate | 📋 |
| Signature placement UI | Drag/resize/position the signature before applying | Custom `sign_dialog.py` widget | 📋 |

## Windows integration

| Feature | Description | Implementation approach | Status |
|---|---|---|---|
| Print | Print the current tab (File → Print..., Ctrl+P), or the selected tabs ("..." / right-click menu: "Print..." / "Print N documents..."). Each document gets its own native print dialog (page range, current page, copies, printer; settings carry over to the next one) and its own print job; its tab is shown behind the dialog, and the previously current tab is restored afterwards. Cancelling skips the remaining documents. Unsaved edits and merge tabs print as shown | `services/print_service.py`: `QPrinter` + `QPrintDialog`; pages rendered from the tab's `pdf_data()` via `QPdfDocument.render()` (max 300 dpi), fit to the printable area and turned 90° when that fits them larger; copies/collation left to the driver. Wiring in `ui/main_window.py`. On Windows 11 the unified print dialog shows "This app doesn't support print preview" (it can't preview for apps using the classic print API; the legacy dialog has no preview at all) | ✅ |
| Print center | Own print dialog with page previews and finer control (e.g. scaling, pages per sheet, which documents and pages of a multi-selection to print, all in one place), handing only the printer's own settings to the native dialog | Qt widgets rendering the pages as they'll be printed (`services/print_service.py` fitting logic), possibly built on `QPrintPreviewWidget` | 📋 |
| Save / Save As | Save (Ctrl+S), Save As (Ctrl+Shift+S) and Save a Copy; `*` marks unsaved changes on the tab and window title; closing a modified tab or the window asks Save / Don't Save / Cancel | `core/document.py` `PdfDocument` holds the PDF in memory (the viewer renders it from a `QBuffer`, so the file isn't locked) and writes atomically (temp file + `os.replace`); dialogs via `QFileDialog` in `services/file_service.py`; wiring in `ui/main_window.py`. Saving rewrites the whole file, invalidating digital signatures | ✅ (autosave/recovery 📋) |
| Recent files | Quick access to recently opened documents | Persisted list in `services/recent_files.py` | 📋 |
| File associations | "Open with PDF Alchemy" from Windows Explorer | Registered during installer setup (Inno Setup); the app opens a PDF passed as a command-line argument | ✅ |
| Drag & drop | Drop PDF files anywhere on the app window to open them, each in its own tab (an already open file switches to its tab). While PDFs are dragged over the window, an overlay says "Drop to open name.pdf" / "Drop to open N PDFs" and how many other items will be skipped; drags without PDFs are refused | `ui/drop_overlay.py` (`dropped_files()`, `DropOverlay`); `MainWindow` accepts drops (drag-enter events its children ignore are passed up to it), always as a copy (a "move" would let Explorer delete the files), and opens the files after the drop returns | ✅ |
| Help menu | "Keyboard Shortcuts" (F1): all shortcuts grouped by topic, with where each works (anywhere, document tab, merge tab, search field, ...); modeless. "About PDF Alchemy": version, description, copyright, MIT license, website and bug-report links, AI-assisted development note, and Python/Qt/PySide6/pypdf/OS versions with "Copy system info" | `ui/help/`: `shortcuts.py` is the shortcut list (keys of `QAction`s read from the actions; keys handled in event code written out, so every new shortcut must be added there), `shortcuts_dialog.py`, `about_dialog.py`; the version comes from `pdfalchemy.__version__` | ✅ |

## Export

| Feature | Description | Implementation approach | Status |
|---|---|---|---|
| Export to images | Save pages as PNG/JPEG | `QPdfDocument.render()` → `QImage.save()` | 📋 |
| Export to text | Extract plain text from a PDF | `pypdf` `page.extract_text()` | 📋 |
| Export to other formats (stretch) | PDF → Word/other formats | No solid free library identified yet; may require an external tool or remain out of scope | 📋 (low priority / under research) |

## Packaging & distribution

| Feature | Description | Implementation approach | Status |
|---|---|---|---|
| Standalone executable | Build a Windows `.exe` | PyInstaller (`pdfalchemy.spec`) | ✅ |
| Installer | Installer with shortcuts, file association, uninstaller | Inno Setup script in `installer/` | ✅ |
| Code signing | Sign `PDFAlchemy.exe` and the setup exe so SmartScreen/UAC show a verified publisher | Code-signing certificate (or Azure Trusted Signing / SignPath) + `signtool`; Inno Setup `SignTool` directive | 📋 |

## Non-goals (for now)

- Cloud sync / online storage integration
- Collaborative/multi-user editing
- Mobile or cross-platform builds (Windows-only for v1)
- Full PDF form-filling support (may be revisited later)
