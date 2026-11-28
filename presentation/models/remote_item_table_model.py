"""Qt table model for remote REST items."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, QPersistentModelIndex, Qt

from application.dto.record_dto import RemoteItemDto

_ROOT_INDEX = QModelIndex()


class RemoteItemTableModel(QAbstractTableModel):
    """Table model exposing RemoteItemDto entries with granular CRUD helpers."""

    COLUMNS: tuple[str, ...] = ("ID", "Title", "Category", "Status", "Body")
    ITEM_ROLE: int = int(Qt.ItemDataRole.UserRole)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._items: list[RemoteItemDto] = []

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX,
    ) -> int:
        """Return the number of remote items in the model."""
        if parent.isValid():
            return 0
        return len(self._items)

    def columnCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX,
    ) -> int:
        """Return the fixed number of remote item columns."""
        if parent.isValid():
            return 0
        return len(self.COLUMNS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        """Return horizontal column names or vertical row numbers."""
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.COLUMNS):
            return self.COLUMNS[section]
        if orientation == Qt.Orientation.Vertical:
            return str(section + 1)
        return None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        """Return display, edit, tooltip, or RemoteItemDto data for a cell."""
        if not index.isValid():
            return None

        row = index.row()
        column = index.column()
        if not (0 <= row < len(self._items)) or not (0 <= column < len(self.COLUMNS)):
            return None

        item = self._items[row]

        if role == self.ITEM_ROLE:
            return item

        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return self._display_value(item, column)

        if role == Qt.ItemDataRole.ToolTipRole:
            return item.body or item.title

        return None

    def set_items(self, items: Sequence[RemoteItemDto]) -> None:
        """Replace all remote items in the model."""
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()

    def insert_item(self, item: RemoteItemDto) -> None:
        """Append a newly created remote item without resetting the model."""
        row = len(self._items)
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.append(item)
        self.endInsertRows()

    def update_item(self, item: RemoteItemDto) -> bool:
        """Update an existing remote item matched by ID."""
        for row, existing in enumerate(self._items):
            if existing.id == item.id:
                self._items[row] = item
                top_left = self.index(row, 0)
                bottom_right = self.index(row, len(self.COLUMNS) - 1)
                self.dataChanged.emit(
                    top_left,
                    bottom_right,
                    [
                        int(Qt.ItemDataRole.DisplayRole),
                        int(Qt.ItemDataRole.EditRole),
                        int(Qt.ItemDataRole.ToolTipRole),
                        self.ITEM_ROLE,
                    ],
                )
                return True
        return False

    def remove_item_by_id(self, item_id: str) -> bool:
        """Remove a remote item matched by ID."""
        for row, existing in enumerate(self._items):
            if existing.id == item_id:
                self.beginRemoveRows(QModelIndex(), row, row)
                self._items.pop(row)
                self.endRemoveRows()
                return True
        return False

    def item_at(self, row: int) -> RemoteItemDto | None:
        """Return the RemoteItemDto at the specified row, or None."""
        if 0 <= row < len(self._items):
            return self._items[row]
        return None

    @staticmethod
    def _display_value(item: RemoteItemDto, column: int) -> str:
        if column == 0:
            return item.id
        if column == 1:
            return item.title
        if column == 2:
            return item.category
        if column == 3:
            return item.status
        if column == 4:
            return item.body
        return ""
