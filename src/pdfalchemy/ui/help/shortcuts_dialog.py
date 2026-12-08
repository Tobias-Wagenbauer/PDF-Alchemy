"""Help → Keyboard Shortcuts: a table of all shortcuts, grouped by topic."""

from __future__ import annotations

from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pdfalchemy.ui.help.shortcuts import Context, ShortcutSection
from pdfalchemy.ui.theme import Colors

KEYS_COLUMN, DESCRIPTION_COLUMN, CONTEXT_COLUMN = range(3)


class ShortcutsDialog(QDialog):
    """Lists ``sections`` in a three-column table: keys, action, where it works."""

    def __init__(
        self, sections: list[ShortcutSection], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("shortcutsDialog")
        self.setWindowTitle("Keyboard Shortcuts")
        self.resize(760, 640)

        intro = QLabel(
            'Some shortcuts only work in certain places, see "Available in".',
            self,
        )
        intro.setObjectName("helpCaption")
        intro.setWordWrap(True)

        self.tree = QTreeWidget(self)
        self.tree.setObjectName("shortcutsTree")
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["Shortcut", "Action", "Available in"])
        self.tree.setRootIsDecorated(False)
        self.tree.setItemsExpandable(False)
        self.tree.setIndentation(0)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._fill(sections)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(
            KEYS_COLUMN, QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(DESCRIPTION_COLUMN, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(
            CONTEXT_COLUMN, QHeaderView.ResizeMode.ResizeToContents
        )

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        layout.addWidget(intro)
        layout.addWidget(self.tree, 1)
        layout.addWidget(buttons)

    def _fill(self, sections: list[ShortcutSection]) -> None:
        heading_font = QFont(self.tree.font())
        heading_font.setWeight(QFont.Weight.DemiBold)
        secondary = QBrush(QColor(Colors.TEXT_SECONDARY))
        accent = QBrush(QColor(Colors.ACCENT_HOVER))
        for section in sections:
            heading = QTreeWidgetItem(self.tree, [section.title])
            heading.setFirstColumnSpanned(True)
            heading.setFont(KEYS_COLUMN, heading_font)
            heading.setForeground(KEYS_COLUMN, accent)
            for shortcut in section.shortcuts:
                row = QTreeWidgetItem(
                    heading,
                    [
                        ", ".join(shortcut.keys),
                        shortcut.description,
                        shortcut.context.value,
                    ],
                )
                row.setFont(KEYS_COLUMN, heading_font)
                row.setToolTip(DESCRIPTION_COLUMN, shortcut.description)
                # Merge-only shortcuts stand out, the rest stays muted.
                row.setForeground(
                    CONTEXT_COLUMN,
                    accent if shortcut.context is Context.MERGE else secondary,
                )
        self.tree.expandAll()
