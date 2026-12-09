# Architecture

This document describes the planned layered architecture for PDF Alchemy, and
the reasoning behind it. No implementation exists yet — this is the blueprint
the codebase will follow as features are built.

## Goals

- **Keep PDF logic testable without a UI.** Merge/split/rotate/sign
  operations should be verifiable with plain `pytest`, with no Qt event loop
  required.
- **Keep the UI framework swappable in theory.** PySide6 is the chosen UI
  framework, but business logic should not leak Qt types, so a future port
  (e.g. to a web UI or another toolkit) would only require rewriting the `ui/`
  layer.
- **Keep the PDF engine swappable.** `pypdf` is the default editing library,
  but if a feature needs a capability it lacks (e.g. advanced forms), another
  library can be introduced behind the same `core/` interfaces without
  rewriting the UI.

## Layers

```
┌─────────────────────────────────────────────┐
│  ui/            Qt widgets, windows, dialogs │
│                 (PySide6, signals/slots)     │
└───────────────────────┬───────────────────────┘
                         │ calls into
┌───────────────────────▼───────────────────────┐
│  services/      Cross-cutting application      │
│                 services (printing, file I/O,  │
│                 recent files, settings)         │
└───────────────────────┬───────────────────────┘
                         │ calls into
┌───────────────────────▼───────────────────────┐
│  core/          Qt-free PDF domain logic:       │
│                 document model, page            │
│                 operations, signing, export     │
└─────────────────────────────────────────────────┘
```

### `core/` — Qt-free PDF domain logic

Contains all PDF manipulation logic, with **no imports from `PySide6` or any
UI library**. This is the layer unit tests target directly.

- `document.py` — `PdfDocument`: the PDF held in memory (its bytes, file
  path and unsaved-changes flag). Edits run on a `pypdf` writer via
  `apply()`; `save()` / `save_copy()` write atomically (temporary file, then
  `os.replace`). The file isn't kept open, so it can be overwritten while
  shown.
- `operations.py` — page-level operations: rotate, merge/combine, split,
  remove, reorder pages.
- `merge.py` — `MergeModel`: page-by-page merging. Holds snapshots of the
  source documents (`MergeSource`: name, bytes, displayed page sizes) and
  the ordered entries of the merged document (`SourcePage` or `BlankPage`).
  Each change (insert, move, add blank, remove) is one method call, so
  undo/redo can later be a history of these calls; `build()` writes the
  result with `pypdf`. Up to `MAX_MERGE_SOURCES` (10) documents.
- `signing.py` — visual signature stamping (`reportlab` overlay merged onto a
  page) and cryptographic PAdES signing (`pyHanko`).
- `export.py` — render pages to images, extract text.
- `info.py` — read-only details for the sidebar: `read_document_info()`
  (PDF version, page sizes, text layer, metadata, encryption, digital
  signatures — detected and their byte ranges checked against the file,
  not cryptographically verified), `read_signatures()` (just the
  signatures, quicker) and `read_file_status()` (size, modification time,
  read-only).
- `compress.py` — `compress_pdf()`: a lossless cleanup (`pikepdf`/qpdf
  rewrite with object streams, duplicates stored once) and/or image
  downsampling to an `ImageLevel`'s resolution at the images' shown size,
  re-encoded as JPEG with Pillow. Reports progress per step through a
  callback, which may raise to cancel.

### `services/` — cross-cutting application services

Thin layer connecting `core/` logic to OS/Qt facilities that aren't pure PDF
logic.

- `print_service.py` — wraps `QPrinter`/`QPrintDialog` for the Windows print
  pipeline: `print_document()` asks for the settings with the native dialog
  and prints one document (PDF bytes) as one job, rendering its pages via
  `QPdfDocument` and fitting them to the paper.
- `compress_service.py` — `run_compression()`: runs `compress_pdf()` on a
  worker thread behind a cancellable progress dialog.
- `file_service.py` — open/save dialogs, file association handling, path
  utilities, and `show_in_explorer()` (the file selected in its folder).
- `recent_files.py` — tracks recently opened files, persisted between
  sessions.
- `settings.py` — application preferences storage (e.g. theme, default
  export folder).

### `ui/` — Qt widgets and windows

All PySide6-specific code lives here. Widgets call into `services/` and
`core/`, but `core/` and `services/` never import from `ui/`.

- `main_window.py` — top-level window: menu bar, toolbar, docking panels.
  Composes the document tabs and sidebar panel side by side in a
  `QSplitter`; the sidebar always follows the current tab. Owns the
  Save / Save As / Save a Copy and Print actions (File menu: current tab
  only; the tab menu prints the selection, one dialog and job per
  document), the Edit menu's "Merge with..." (the current document with
  the other open documents), Compress (Edit menu: current document; tab
  menu: the selected ones — settings dialog per document, progress,
  save dialog per copy, then a summary) and asks about unsaved changes before tabs or
  the window close. Accepts PDF files dropped anywhere on the window.
- `compress_dialog.py` — `CompressDialog`: lossless cleanup and image
  level for one document, with a signature warning, and "Skip" / "Apply to
  all remaining documents" when compressing several.
- `drop_overlay.py` — `dropped_files()` (the PDFs a drag carries) and
  `DropOverlay`, shown over the window while PDFs are dragged over it.
- `tabs/` — document tabs package:
  - `document_tabs.py` — `DocumentTabWidget`: the tab bar plus a stack with
    one tab content per tab (or the empty-state card). A tab content is a
    `PdfViewerWidget` or a `MergeView`; both offer `title`, `file_path`,
    `is_modified`, `can_save`, `suggested_path`, `save()`, `save_copy()`,
    `pdf_data()` and `document_state_changed`, which is all `MainWindow`
    needs for saving, printing and closing. Only the current viewer's
    signals are forwarded, and switching
    tabs re-emits the new viewer's page position and search results.
    `open_merge()` opens a merge tab for the documents of some tabs; once
    the merge is saved, its tab is replaced by a viewer of the saved file.
  - `tab_bar.py` — `DocumentTabBar` (a `QTabBar`): per-tab close button
    (left of the name), "..." and pop-out (placeholder) buttons (right), Ctrl/Shift multi-selection
    (tracked per tab, so it survives reordering) and the context menu.
    Tabs not showing a document (merge tabs) have no "..." button or menu.
  - `tab_menu.py` — `TabContextMenu`, headed by the target tab name(s), with
    "Print..." ("Print N documents..." for several), "Compress..."
    ("Compress N documents..."), "Merge with..." (a
    checklist of the other documents) for one tab or "Merge all files" for
    several, and Close. `MergeWithMenu` (the "Merge with..." checklist) is
    also used by the Edit menu.
- `merge/` — the merge tab package:
  - `merge_view.py` — `MergeView`: one column per source document around
    the merged document's column, sized so about 2.5 source pages fit a
    column. The merged document always gets the width its larger pages
    need (`CENTER_MARGINS` plus a portrait page); only as many source
    columns as fit next to it are shown, never scaled down. Each source
    column's header has a "..." menu to append its remaining pages to the
    top or bottom. Every edit goes through `core.merge.MergeModel` and the
    widgets are then synced to it (reusing page widgets).
  - `arrangement.py` — `SourceArrangement` (no Qt): the left-to-right order
    of the source columns, which side of the merged document each is on,
    which are shown, and how many fit (hiding the outermost when fewer fit,
    and initially showing the first sources split evenly left and right).
    Edited from the sidebar's Documents section via `MainWindow`.
  - `page_widgets.py` — page images (drag sources), source page slots (or
    the short outline of a used page), merged pages with their remove
    button, and drop zones (a drop area and an "Add empty" button, 4:1).
  - `page_renderer.py` — renders source pages from the snapshots via
    `QPdfDocument`, with a small cache.
  - `drag.py` — `PageDrag`, the drag-and-drop payload (selected pages of
    one source, in page order, or a merged page, tagged with the view it
    belongs to). The page selection lives in each `SourceColumn`.
- `viewer/` — the PDF page viewer package:
  - `viewer_widget.py` — `PdfViewerWidget`, a thin coordinator built on
    `QPdfView` / `QPdfDocument`. Renders its `core.document.PdfDocument`
    from memory and exposes `apply_edit()`, `save()` and `save_copy()`
    (emitting `document_state_changed`). Emits `page_position_changed(current_page,
    page_count)` so other widgets (e.g. the sidebar) can react without
    reaching into Qt's PDF internals, and exposes `jump_to_page(page_number)`.
  - `page_layout.py` — `PageLayout`, a Qt-free model of where each page sits
    at the current zoom/viewport. Shared by anything that maps page
    coordinates to the screen (current-page detection, search highlights,
    later signature placement). Unit tested without Qt.
  - `zoom.py` — `ZoomController` (zoom state, Ctrl+wheel, fitting a page to
    the viewport) and the floating `ZoomControl` widget.
  - `search.py` — `SearchController` (debounced query, match navigation) over
    `QPdfSearchModel`; it emits signals and never scrolls or paints itself.
  - `overlays.py` — `SearchHighlightOverlay`; future page overlays (e.g.
    signature placement) belong here.
  - `empty_state.py` — the "no document" card.
- `sidebar/` — right-hand panel package. `sidebar_panel.py` composes
  self-contained sections: `page_nav_section.py` (current/total page with
  previous/next buttons; the current-page field is editable; both emit
  `page_jump_requested`) and
  `search_section.py` (find field, "x of y", previous/next). For a merge
  tab, these are swapped for `merge_sections.py` (Documents: the source
  documents in left-to-right order around a "Merged document" row, dragged
  to rearrange and checked to show; Quick merge: Append and Interleave,
  which share a panel with a reorderable checklist of the documents and an
  "Append now" / "Interleave now" button;
  Detailed merge: empty for now). `details_section.py` holds the file
  details shown at the bottom for document tabs (File / Document /
  Metadata / Security, each collapsible; `detail_rows()` turns
  `core.info`'s facts into rows), in a scroll area that is as tall as its
  content when there's room. New sidebar
  content such as page thumbnails is added as another section here without
  growing `SidebarPanel`.
- `help/` — Help menu dialogs: `shortcuts.py` (the shortcut list shown in
  Help → Keyboard Shortcuts, grouped into sections, each shortcut with the
  context it works in; keys of `MainWindow`'s actions are read from the
  actions, keys handled in widget event code are written out, so new
  shortcuts must be added here), `shortcuts_dialog.py` (the modeless table)
  and `about_dialog.py` (version, links, license and system info).
- `thumbnail_panel.py` — (planned) page thumbnail list for navigation,
  reordering, and multi-select (used for remove/rotate/split operations) —
  to be built as a section inside `sidebar/`.
- `sign_dialog.py` — dialog for drawing/typing/uploading a signature and
  placing it on a page.
- `theme.py` — design-token constants (`Colors`) and `apply_theme(app)`,
  which loads `resources/styles/dark.qss` and applies it to the whole
  application at startup. See [`docs/DESIGN.md`](DESIGN.md) for the full
  design system.
- `icons.py` — small line icons (close, pop-out, "...") painted with
  `QPainter` in the theme's text colors, so no image files need shipping.

## Data flow example: "Rotate selected pages"

1. User selects pages in `thumbnail_panel.py` and clicks **Rotate** in
   `main_window.py`.
2. The UI layer calls `viewer.apply_edit(lambda writer: rotate_pages(writer, indices, angle))`.
3. `PdfDocument.apply()` runs the `operations.py` function on a `pypdf`
   writer cloned from the in-memory document and keeps the result (marking
   the document modified).
4. The viewer re-renders from the new bytes (keeping zoom and scroll), and
   the tab shows `*` for unsaved changes.
5. **Save** writes the bytes to disk (`file_service.py` provides the Save As
   dialog).

No Qt types cross into `core/` at any point in this flow — the operation
could be unit tested by constructing a document in memory and asserting the
resulting page rotation values.

## Why this split?

- **Testability:** `core/` has no GUI dependency, so CI can run fast,
  headless unit tests on every PDF operation.
- **Library independence:** PDF libraries (`pypdf`, `pyHanko`, rendering via
  `QtPdf`) are only referenced inside `core/`/`services/` implementations, not
  scattered through UI code — easier to swap or add libraries later.
- **Small, focused modules:** each file in `core/` maps to one feature area
  (rotate/merge/split, signing, export), keeping changes localized.

## Open questions / future decisions

- Whether to introduce an explicit ViewModel layer (MVVM) between `ui/` and
  `core/`/`services/`, or rely on Qt's signal/slot model directly — to be
  decided once the first UI screens are built.
- Whether page thumbnails are cached to disk or regenerated on open, once
  performance on large PDFs is measured.
