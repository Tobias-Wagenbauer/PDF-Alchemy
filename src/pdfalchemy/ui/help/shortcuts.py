"""The shortcuts listed in Help → Keyboard Shortcuts.

Keys of the window's actions are read from the actions themselves, so the
list always shows what is actually bound. Keys handled in widget event code
(arrow keys in the viewer, Enter in the search field, ...) are listed by
hand: keep them in sync when changing that code. Every new shortcut must be
added here (see "Coding conventions" in docs/DEVELOPMENT.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence

if TYPE_CHECKING:
    from pdfalchemy.ui.main_window import MainWindow

# Dedicated keys of some keyboards and mice that Qt adds to standard
# shortcuts (e.g. "Open" next to Ctrl+O); not worth listing.
_DEVICE_KEYS = frozenset(
    {
        Qt.Key.Key_Back,
        Qt.Key.Key_Close,
        Qt.Key.Key_Find,
        Qt.Key.Key_Forward,
        Qt.Key.Key_Help,
        Qt.Key.Key_Open,
        Qt.Key.Key_Save,
    }
)


class Context(StrEnum):
    """Where a shortcut works (shown in the "Available in" column)."""

    ANYWHERE = "Anywhere"
    DOCUMENT = "Document tab"
    MERGE = "Merge tab"
    DOCUMENT_OR_MERGE = "Document or merge tab"
    SEARCH_FIELD = "Search field (document tab)"
    TAB_BAR = "Tab bar"
    MERGE_WITH_MENU = '"Merge with..." menu (tab menu or Edit menu)'


@dataclass(frozen=True)
class Shortcut:
    keys: tuple[str, ...]
    """Alternative key combinations, any of which triggers the shortcut."""
    description: str
    context: Context


@dataclass(frozen=True)
class ShortcutSection:
    title: str
    shortcuts: tuple[Shortcut, ...]


def action_keys(action: QAction) -> tuple[str, ...]:
    """The keyboard shortcuts of ``action`` as display text (e.g. ``"Ctrl+O"``)."""
    keys = []
    for sequence in action.shortcuts():
        if sequence.count() == 1 and sequence[0].key() in _DEVICE_KEYS:
            continue
        text = sequence.toString(QKeySequence.SequenceFormat.NativeText)
        # Qt names Shift+Tab "Backtab".
        keys.append(text.replace("Backtab", "Tab"))
    return tuple(keys)


def shortcut_sections(window: MainWindow) -> list[ShortcutSection]:
    """All shortcuts of ``window``, grouped into sections."""

    def action(qaction: QAction, description: str, context: Context) -> Shortcut:
        return Shortcut(action_keys(qaction), description, context)

    return [
        ShortcutSection(
            "File",
            (
                action(window.open_action, "Open PDF files", Context.ANYWHERE),
                action(window.save_action, "Save the document", Context.DOCUMENT),
                action(
                    window.save_as_action,
                    "Save the document under a new name",
                    Context.DOCUMENT_OR_MERGE,
                ),
                action(
                    window.print_action,
                    "Print the current tab",
                    Context.DOCUMENT_OR_MERGE,
                ),
                action(
                    window.close_action,
                    "Close the current tab",
                    Context.DOCUMENT_OR_MERGE,
                ),
                Shortcut(
                    action_keys(window.exit_action) or ("Alt+F4",),
                    "Exit PDF Alchemy",
                    Context.ANYWHERE,
                ),
            ),
        ),
        ShortcutSection(
            "Tabs",
            (
                action(window.next_tab_action, "Go to the next tab", Context.ANYWHERE),
                action(
                    window.previous_tab_action,
                    "Go to the previous tab",
                    Context.ANYWHERE,
                ),
                Shortcut(
                    ("Ctrl+Click",),
                    "Add a tab to the selection, or remove it",
                    Context.TAB_BAR,
                ),
                Shortcut(
                    ("Shift+Click",),
                    "Select all tabs from the last clicked one to this one",
                    Context.TAB_BAR,
                ),
                Shortcut(
                    ("Space", "Enter"),
                    "Check or uncheck a document (the menu stays open)",
                    Context.MERGE_WITH_MENU,
                ),
            ),
        ),
        ShortcutSection(
            "Viewing",
            (
                Shortcut(("Left Arrow",), "Previous page", Context.DOCUMENT),
                Shortcut(("Right Arrow",), "Next page", Context.DOCUMENT),
                Shortcut(("Up Arrow", "Down Arrow"), "Scroll", Context.DOCUMENT),
                Shortcut(
                    ("Page Up", "Page Down"), "Scroll by one screen", Context.DOCUMENT
                ),
                Shortcut(
                    ("Ctrl+Mouse Wheel",),
                    "Zoom in or out at the mouse pointer",
                    Context.DOCUMENT,
                ),
            ),
        ),
        ShortcutSection(
            "Search",
            (
                action(window.find_action, "Go to the search field", Context.DOCUMENT),
                Shortcut(("Enter",), "Next match", Context.SEARCH_FIELD),
                Shortcut(("Shift+Enter",), "Previous match", Context.SEARCH_FIELD),
                Shortcut(("Esc",), "Clear the search", Context.SEARCH_FIELD),
            ),
        ),
        ShortcutSection(
            "Merging",
            (
                action(
                    window.save_action,
                    "Save the merged document as a new PDF file",
                    Context.MERGE,
                ),
                Shortcut(
                    ("Double-Click",),
                    "Add a source page to the end of the merge",
                    Context.MERGE,
                ),
                Shortcut(
                    ("Ctrl+Click",),
                    "Add a source page to the selection, or remove it",
                    Context.MERGE,
                ),
                Shortcut(
                    ("Shift+Click",),
                    "Select the source pages from the last clicked one to this one",
                    Context.MERGE,
                ),
            ),
        ),
        ShortcutSection(
            "Help",
            (
                action(
                    window.shortcuts_action,
                    "Show this list of shortcuts",
                    Context.ANYWHERE,
                ),
            ),
        ),
    ]
