# Design System

This document defines the visual language for PDF Alchemy: a modern, dark,
native-feeling Windows desktop UI built around **black/near-black surfaces**
with a **deep purple accent**. It is the single source of truth for colors,
typography, spacing, and component styling — implemented in practice as a
Qt stylesheet (QSS) plus a small Python token module, both described below.

Keep this document and the implementation (`resources/styles/dark.qss`,
`ui/theme.py`) in sync whenever either changes.

## Principles

1. **Dark-first, high contrast.** Black/near-black surfaces with
   near-white text, layered in a small number of flat "elevation" steps
   (no drop shadows — shadows read poorly on dark backgrounds; we use thin
   borders instead).
2. **One accent, used deliberately.** Deep purple is reserved for
   primary actions, selection/focus states, and the current-page
   indicator — not scattered everywhere. Everything else stays
   grayscale.
3. **Flat and minimal.** Subtle rounded corners, thin 1px borders/dividers,
   no gradients or skeuomorphism.
4. **Native where it matters.** Windows file/print dialogs and system
   chrome stay native; only in-app widgets (menus, panels, scrollbars,
   buttons) are themed.
5. **Consistent spacing.** All padding/margins come from the 4px spacing
   scale below — no arbitrary pixel values in new components.

## Color palette

### Surfaces (black & shades)

| Token | Hex | Usage |
|---|---|---|
| `surface.0` | `#121214` | App/window background, main PDF viewer background |
| `surface.1` | `#1A1A1D` | Panels: sidebar, menu bar, toolbar |
| `surface.2` | `#242428` | Hover state on panel rows/menu items |
| `surface.3` | `#2D2D33` | Pressed/selected state, input field backgrounds |
| `border` | `#302F36` | 1px dividers between panels, panel outlines |

### Text

| Token | Hex | Usage |
|---|---|---|
| `text.primary` | `#F2F1F5` | Default text, headings |
| `text.secondary` | `#A4A3AD` | Secondary/supporting text, inactive labels |
| `text.disabled` | `#5A5960` | Disabled menu items/buttons |

### Accent — deep purple

| Token | Hex | Usage |
|---|---|---|
| `accent.default` | `#7C3AED` | Primary buttons, current-page number, active/selected state, focus outline |
| `accent.hover` | `#8B5CF6` | Hover state of accent elements |
| `accent.pressed` | `#6D28D9` | Pressed state of accent elements |
| `accent.muted` | `rgba(124, 58, 237, 0.16)` | Subtle accent-tinted background (e.g. selected row highlight) |

### Semantic (reserved for alerts/validation, used sparingly)

| Token | Hex | Usage |
|---|---|---|
| `status.success` | `#22C55E` | Success confirmations |
| `status.warning` | `#F59E0B` | Warnings (e.g. unsaved changes) |
| `status.danger` | `#EF4444` | Errors (e.g. failed to open a PDF) |
| `status.info` | `#38BDF8` | Informational hints |

All tokens are defined once in [`ui/theme.py`](../src/pdfalchemy/ui/theme.py)
(`Colors` class) and in [`resources/styles/dark.qss`](../src/pdfalchemy/resources/styles/dark.qss).
When a color needs to change, update both.

## Typography

- **Font family:** `"Segoe UI Variable", "Segoe UI", sans-serif` — native
  Windows UI font, no bundled custom font for v1.
- **Scale:**

  | Role | Size | Weight | Usage |
  |---|---|---|---|
  | Heading | 13pt | Semibold (600) | Panel section titles (e.g. "Pages") |
  | Body | 10pt | Regular (400) | Menus, labels, default UI text |
  | Caption | 9pt | Regular (400) | Secondary/muted text |
  | Display | 20pt | Semibold (600) | Large status numbers (currently unused) |

## Spacing scale

Base unit: **4px**. Only use multiples of this unit for padding, margins,
and gaps: `4, 8, 12, 16, 24, 32px`.

| Token | Value | Typical usage |
|---|---|---|
| `space.xs` | 4px | Tight gaps between icon and label |
| `space.sm` | 8px | Default padding inside compact controls |
| `space.md` | 16px | Panel content padding |
| `space.lg` | 24px | Section spacing within a panel |
| `space.xl` | 32px | Major layout gaps |

## Shape

| Token | Value | Usage |
|---|---|---|
| `radius.sm` | 4px | Small controls (buttons, inputs) |
| `radius.md` | 6px | Panels, menus, cards |
| `radius.lg` | 10px | Dialogs (reserved for future use) |

Borders are always **1px**, using the `border` token above — no shadows.

## Layout

- **Sidebar panel:** fixed-ish width of **240px** (user-resizable via
  splitter, minimum 180px), `surface.1` background, 1px `border` on its
  left edge separating it from the PDF viewer.
- **Main viewer:** takes remaining horizontal space, `surface.0`
  background.
- **Menu bar:** `surface.1` background, `border` bottom divider.

## Components

- **Menus/menu bar items:** transparent by default, `surface.2` on hover,
  `accent.muted` background with `accent.default` text when checked/active.
- **Scrollbars:** slim (10px), `surface.1` track, `surface.3` thumb,
  `accent.default` thumb on hover — replaces the default Windows scrollbar
  chrome to keep the dark theme consistent.
- **Splitter handle:** 1px `border`-colored hairline; highlights
  `accent.default` on hover.
- **Page indicator (sidebar):** section heading "Pages" in `text.secondary`
  caption style, then one row `[←] [3] of N [→]`. The current page is an
  **editable field** (not plain text) styled to always read as an input —
  `surface.2` background and a `border`-colored outline are visible by
  default (not just on hover), getting a lighter neutral border on hover and
  an `accent.default` border on focus — shown at heading size (13pt,
  semibold) in `accent.default`, followed by "of N" in `text.secondary`.
  Committing a value (Enter or focus loss) jumps the viewer to the start of
  that page. The ← / → buttons (styled like the search ↑ / ↓ buttons) step
  one page and are disabled on the first / last page.
- **Buttons (reserved for future toolbar/dialogs):** primary buttons use
  `accent.default` fill with `text.primary` label, `accent.hover` /
  `accent.pressed` on interaction; secondary buttons are outlined with
  `border` and transparent fill.
- **Document tab bar:** a strip above the viewer, shown only while at least
  one PDF is open, with `surface.1` background and a `border` bottom
  divider. Tabs show the file name in `text.secondary`, elided to a max
  width of 260px, with the full path as a tooltip. A 1px `border` separates
  neighbouring tabs. Hover uses `surface.2`. The current tab uses
  `surface.0`, so it joins the viewer below, plus `text.primary` text and a
  2px `accent.default` top border. Other selected tabs (Ctrl/Shift+click)
  get an `accent.muted` tint. Each tab starts with a 20x20 close button
  (left of the name, away from the other buttons so it isn't clicked by
  accident) and ends with two more: "..." (opens the tab menu) and pop-out
  (placeholder). All are transparent, with `surface.3` on hover and
  `accent.muted` when pressed.
- **Tab menu:** a standard menu with a non-interactive header naming the
  target tab (`text.secondary`, caption size, semibold), or
  "name.pdf + N more" for a multi-selection, followed by a separator and
  the actions with icons: "Print..." ("Print N documents..." for a
  multi-selection), then "Merge with..." (a submenu listing the other
  documents as checkable entries plus "Merge"; it stays open while
  checking) or "Merge all files", then Close. Merge tabs have no menu.
  The Edit menu has the same "Merge with..." submenu for the current
  document (disabled on merge tabs or without other documents).
- **Merge tab:** `surface.0` background. The source columns (as many as
  fit next to the merged document, never scaled down) use
  `surface.1`, each headed by the file name (`text.secondary`, caption,
  semibold) and a 20x20 "..." menu button (styled like the tab buttons;
  "Append remaining pages to top / to bottom"), with a `border` divider
  below the header. They list their pages with the
  page number below each (caption, `text.secondary`), sized so about 2.5
  pages fit the column height. A selected page (Ctrl/Shift+click) gets a
  3px `accent.default` border and an `accent.muted` tint, and its number
  turns `accent.hover` (semibold); dragging several pages shows a second
  page behind the first and an `accent.default` badge with the count. A
  page already used in the merged document
  leaves a 28px dashed `border` outline with "Page N" (`text.disabled`).
  The centre column ("Merged document") shows pages 1.5x the size of the
  source pages, each with a 20x20 "x" button above its top-right corner
  (styled like the tab buttons). A drop zone is split 4:1 (8px gap): the
  drop area has a dashed 1px outline (`#45444D`, `radius.md`) with
  "Drag page here" (`text.secondary`); the "Add empty" button next to it
  has the same dashed outline (solid with `surface.2` fill on hover,
  `accent.muted` / `accent.default` border when pressed) and shows the add
  page icon with "Add empty" beside or under it when there's room, else
  the icon only (tooltip "Add empty page"). While a page is dragged over
  the drop area it gets an `accent.muted` fill and a solid
  `accent.default` border. An empty
  merge shows a single page-sized drop zone; otherwise zones are 48px high
  and as wide as the widest page.
- **Sidebar (merge tab):** "Documents" heading with a caption line below
  it (`text.secondary`), e.g. "3 of 6 shown · room for 4", then a list (`surface.1`, 1px
  `border`, `radius.sm`) of the documents in their left-to-right screen
  order. Each row has a checkbox (12px, `#45444D` outline; filled
  `accent.default` when checked; `border` outline when there's no room to
  show it), a grip icon (≡) and the file name; rows are dragged to reorder.
  An italic, centred "— Merged document —" row (`text.secondary`) separates
  the left from the right columns. Hover `surface.2`, selection
  `accent.muted`. Then "Quick merge" with two 32x32 icon buttons, Append
  and Interleave (`surface.2` fill, `border` outline, `surface.3` on hover;
  the active one shows `accent.muted` with an `accent.default` border while
  the panel is open; only one can be active). The shared panel below them:
  a caption hint (`text.secondary`) explaining the active mode, a document
  list styled like the Documents list (grip, checkbox, name), and, only if
  the merged document already has pages, a caption warning plus a
  "Replace current merge" checkbox; then a primary "Append now" /
  "Interleave now" button, disabled until something is checked (and the
  replacement confirmed). Then "Detailed merge". At the bottom of the panel
  (above the logo), a full-width primary button "Save merged document..."
  (semibold, 8px/12px padding), disabled while the merge has no pages.
- **Sidebar file details (document tab):** at the bottom of the panel,
  above the logo, four collapsible groups — File, Document, Metadata,
  Security. Each header is a flat, full-width button "▸ Title" ("▾" when
  expanded) in the heading style (`text.secondary`, caption, semibold),
  `surface.2` with `text.primary` on hover; it turns `status.warning` with
  a trailing "⚠" (and the warning as tooltip) when the group contains a
  warning. Rows are indented 12px: the label (`text.secondary`, caption,
  76px column) and the value (`text.primary`, caption), elided to one line
  (in the middle for names and paths) with the full text as tooltip and a
  right-click "Copy". Value tones: `text.disabled` "—" for unset values,
  `accent.hover` for things to notice (unsaved changes, missing text
  layer) and for the clickable folder (`text.primary` on hover),
  `status.warning` for full-width wrapped warnings (e.g. unsaved edits to
  a signed document). The groups sit at the bottom of the free space and
  scroll when the window is too short.
- **Drop overlay:** while PDF files are dragged over the window, it is
  covered by a `surface.0` scrim (92% opaque) with a 16px inset frame:
  `accent.muted` fill, 2px dashed `accent.default` border, `radius.md`.
  Centred in it: "Drop to open name.pdf" / "Drop to open N PDFs" (13pt,
  semibold, `text.primary`) and, only if the drag carries other items,
  "N items that aren't PDFs will be skipped" (`text.secondary`).

## Iconography

- Outline/line-style icons (not filled), designed on a 16x16px grid
  (20x20px planned for toolbar icons).
- Single color: `text.secondary` normally, `text.primary` on hover, and
  `accent.default` when representing an active/selected tool.
- Currently painted in code by [`ui/icons.py`](../src/pdfalchemy/ui/icons.py)
  (close "X", pop-out, "...", fit to width/height, merge, add empty page,
  grip, append and interleave), so no image files have
  to be shipped. The fit icons sit next to the zoom control's text buttons
  and therefore use `text.primary` as their normal color.

## Implementation

- **`resources/styles/dark.qss`** — the actual Qt stylesheet applying this
  palette to `QMainWindow`, `QMenuBar`, `QMenu`, `QScrollBar`, `QSplitter`,
  panel widgets, etc. Loaded once at startup.
- **`ui/theme.py`** — `Colors` class mirroring the hex values above (for any
  code that needs a color value directly, e.g. custom-painted widgets) and
  `apply_theme(app)`, which reads `dark.qss` and calls
  `app.setStyleSheet(...)`.
- Widgets that need targeted styling set a Qt `objectName` (e.g.
  `sidebarPanel`) so the QSS can target them with an ID selector
  (`#sidebarPanel`) without affecting other widgets of the same class.
