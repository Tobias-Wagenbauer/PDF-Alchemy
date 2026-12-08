"""Help menu: Keyboard Shortcuts list and About dialog."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from pdfalchemy import __version__
from pdfalchemy.ui.help import AboutDialog, shortcut_sections
from pdfalchemy.ui.help.shortcuts import Context
from pdfalchemy.ui.main_window import MainWindow


@pytest.fixture
def window(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    return win


def _shortcuts(window):
    return {
        (shortcut.description, shortcut.context): shortcut.keys
        for section in shortcut_sections(window)
        for shortcut in section.shortcuts
    }


def test_help_menu_has_shortcuts_and_about(window):
    help_menu = window.menuBar().actions()[-1].menu()
    assert help_menu.title() == "&Help"
    assert window.shortcuts_action in help_menu.actions()
    assert window.about_action in help_menu.actions()


def test_shortcuts_action_opens_one_modeless_dialog(window):
    window.shortcuts_action.trigger()
    dialog = window._shortcuts_dialog
    assert dialog.isVisible() and not dialog.isModal()

    dialog.close()
    window.shortcuts_action.trigger()
    assert window._shortcuts_dialog is dialog and dialog.isVisible()
    assert dialog.tree.topLevelItemCount() == len(shortcut_sections(window))


def test_action_keys_are_the_bound_keyboard_keys(window):
    shortcuts = _shortcuts(window)
    # Without the "Open" device key Qt adds to the standard binding.
    assert shortcuts["Open PDF files", Context.ANYWHERE] == ("Ctrl+O",)
    # Shown as Tab, not as Qt's "Backtab".
    assert "Ctrl+Shift+Tab" in shortcuts["Go to the previous tab", Context.ANYWHERE]
    assert shortcuts["Show this list of shortcuts", Context.ANYWHERE] == ("F1",)


def test_merge_tab_shortcuts_are_marked(window):
    shortcuts = _shortcuts(window)
    assert shortcuts["Save the document", Context.DOCUMENT] == ("Ctrl+S",)
    assert shortcuts["Save the merged document as a new PDF file", Context.MERGE] == (
        "Ctrl+S",
    )


def test_about_dialog_shows_version_and_copies_system_info(qtbot, window):
    dialog = AboutDialog(window)
    qtbot.addWidget(dialog)
    assert f"Version {__version__}" in [
        label.text() for label in dialog.findChildren(QLabel)
    ]

    dialog.copy_system_info()
    copied = QApplication.clipboard().text()
    assert f"PDF Alchemy: {__version__}" in copied
    assert "Python: " in copied and "Qt: " in copied
