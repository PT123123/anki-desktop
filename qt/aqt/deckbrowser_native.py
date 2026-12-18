# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Anki Plus fork
#
# fork feature: native (QTreeWidget) replacement for the HTML deck browser.
#
# Data arrives from the same QueryOp that feeds the HTML path
# (deckbrowser.RenderData); interaction is delegated back to the DeckBrowser
# controller so the semantics of open/select/collapse/opts/drag stay identical
# to the HTML version (incl. the shift-click = select-only quirk).

from __future__ import annotations

from typing import TYPE_CHECKING

from anki.decks import DeckId
from aqt.deckbrowser import _human_size
from aqt.operations.deck import set_deck_collapsed
from aqt.qt import *

if TYPE_CHECKING:
    from anki.decks import DeckTreeNode

    from aqt.AnkiQt import AnkiQt
    from aqt.deckbrowser import DeckBrowser, RenderData

# count column colors, matching the Android fork's series palette
_COLOR_NEW = "#1976d2"
_COLOR_LEARN = "#e53935"
_COLOR_REVIEW = "#43a047"


class DeckTreeWidget(QTreeWidget):
    """QTreeWidget that reports drop targets back to the owner on drop."""

    owner: "NativeDeckBrowser"

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        target = self.itemAt(event.position().toPoint())
        super().dropEvent(event)
        self.owner._handle_drop(target, self.dropIndicatorPosition())


class NativeDeckBrowser(QWidget):
    """Native deck tree, fed by DeckBrowser's QueryOp render data."""

    def __init__(self, mw: AnkiQt) -> None:
        super().__init__()
        self.mw = mw
        self.browser: DeckBrowser | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tree = DeckTreeWidget()
        self.tree.owner = self
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["牌组", "新", "学习中", "待复习", "大小"])
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setAlternatingRowColors(False)
        self.tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.itemClicked.connect(self._on_click)
        self.tree.itemExpanded.connect(lambda item: self._set_collapsed(item, False))
        self.tree.itemCollapsed.connect(lambda item: self._set_collapsed(item, True))
        layout.addWidget(self.tree)

    # population ##########################################################

    def update_contents(self, data: RenderData) -> None:
        assert self.browser is not None
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        self._dim = self.palette().color(QPalette.ColorRole.PlaceholderText)
        for child in data.tree.children:
            self._add_node(self.tree.invisibleRootItem(), child, data)
        self.tree.setUpdatesEnabled(True)
        # pick the fallback if the current deck disappeared mid-refresh
        current = data.current_deck_id
        self._current_item: QTreeWidgetItem | None = None
        self._mark_current(self.tree.invisibleRootItem(), current)
        if self._current_item is not None:
            self.tree.setCurrentItem(self._current_item)
            self.tree.scrollToItem(self._current_item)

    def _add_node(
        self,
        parent_item: QTreeWidgetItem,
        node: DeckTreeNode,
        data: RenderData,
    ) -> QTreeWidgetItem:
        item = QTreeWidgetItem(
            [
                node.name,
                str(node.new_count),
                str(node.learn_count),
                str(node.review_count),
                _human_size(data.deck_sizes.get(node.deck_id, 0)),
            ]
        )
        item.setData(0, Qt.ItemDataRole.UserRole, int(node.deck_id))
        dim = QBrush(self._dim)
        item.setForeground(1, QBrush(QColor(_COLOR_NEW)) if node.new_count else dim)
        item.setForeground(2, QBrush(QColor(_COLOR_LEARN)) if node.learn_count else dim)
        item.setForeground(
            3, QBrush(QColor(_COLOR_REVIEW)) if node.review_count else dim
        )
        item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        item.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        item.setTextAlignment(4, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if node.filtered:
            font = item.font(0)
            font.setItalic(True)
            item.setFont(0, font)
        if node.children:
            parent_item.addChild(item)
            for child in node.children:
                self._add_node(item, child, data)
            item.setExpanded(not node.collapsed)
        else:
            parent_item.addChild(item)
        return item

    def _mark_current(self, parent_item: QTreeWidgetItem, current: DeckId) -> None:
        for i in range(parent_item.childCount()):
            item = parent_item.child(i)
            if item.data(0, Qt.ItemDataRole.UserRole) == int(current):
                font = item.font(0)
                font.setBold(True)
                item.setFont(0, font)
                self._current_item = item
            if item.childCount():
                self._mark_current(item, current)

    # interaction ##########################################################

    def _on_click(self, item: QTreeWidgetItem, _col: int) -> None:
        assert self.browser is not None
        did = DeckId(item.data(0, Qt.ItemDataRole.UserRole))
        if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
            # parity with the HTML row: shift+click only selects
            self.browser._select_deck(did)
        else:
            self.browser.set_current_deck(did)

    def _set_collapsed(self, item: QTreeWidgetItem, collapsed: bool) -> None:
        assert self.browser is not None
        did = DeckId(item.data(0, Qt.ItemDataRole.UserRole))
        self.browser.set_deck_collapsed(did, collapsed)

    def _context_menu(self, pos: QPoint) -> None:
        assert self.browser is not None
        item = self.tree.itemAt(pos)
        if item is None:
            return
        did = item.data(0, Qt.ItemDataRole.UserRole)
        self.browser._showOptions(str(did))

    def _handle_drop(
        self, target_item: QTreeWidgetItem | None, position: QAbstractItemView.DropIndicatorPosition
    ) -> None:
        assert self.browser is not None
        source_item = self.tree.currentItem()
        if source_item is None:
            return
        source = DeckId(source_item.data(0, Qt.ItemDataRole.UserRole))
        if position == QAbstractItemView.DropIndicatorPosition.OnItem:
            if target_item is None:
                return
            target = DeckId(target_item.data(0, Qt.ItemDataRole.UserRole))
        else:
            # above/below a row: reparent to that row's parent
            parent_item = target_item.parent() if target_item is not None else None
            if parent_item is None:
                target = DeckId(0)
            else:
                target = DeckId(parent_item.data(0, Qt.ItemDataRole.UserRole))
        if target == source:
            return
        # the tree already shows the move; the op refreshes it to real state
        self.browser._handle_drag_and_drop(source, target)
