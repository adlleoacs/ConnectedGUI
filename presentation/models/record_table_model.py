"""Qt table model for local data records with incremental loading and granular updates."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, QPersistentModelIndex, Qt

from application.dto.record_dto import RecordDto

_PRIORITY_LABELS: dict[int, str] = {
    1: "Low",
    2: "Medium",
    3: "High",
    4: "Critical",
}
_ROOT_INDEX = QModelIndex()


class RecordTableModel(QAbstractTableModel):
    """Table model exposing RecordDto entries with incremental batch loading."""

    COLUMNS: tuple[str, ...] = (
        "ID",
        "Code",
        "Title",
        "Category",
        "Status",
        "Priority",
        "Updated",
    )

    RECORD_ROLE: int = int(Qt.ItemDataRole.UserRole)
    SORT_ROLE: int = int(Qt.ItemDataRole.UserRole) + 1

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._all_records: list[RecordDto] = []
        self._loaded_records: list[RecordDto] = []
        self._batch_size: int = 200

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX,
    ) -> int:
        """Return the number of currently loaded rows."""
        if parent.isValid():
            return 0
        return len(self._loaded_records)

    def columnCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX,
    ) -> int:
        """Return the fixed number of record columns."""
        if parent.isValid():
            return 0
        return len(self.COLUMNS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        """Return column header labels for horizontal orientation."""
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
        """Return display, edit, sort, tooltip, or full DTO data for an index."""
        if not index.isValid():
            return None

        row = index.row()
        column = index.column()
        if not (0 <= row < len(self._loaded_records)) or not (0 <= column < len(self.COLUMNS)):
            return None

        record = self._loaded_records[row]

        if role == self.RECORD_ROLE:
            return record

        if role == self.SORT_ROLE:
            return self._sort_value(record, column)

        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return self._display_value(record, column)

        if role == Qt.ItemDataRole.ToolTipRole:
            return record.description or record.title

        return None

    def canFetchMore(
        self,
        parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX,
    ) -> bool:
        """Return True when additional buffered records remain to be loaded."""
        if parent.isValid():
            return False
        return len(self._loaded_records) < len(self._all_records)

    def fetchMore(
        self,
        parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX,
    ) -> None:
        """Append the next batch of buffered records into the visible model."""
        if parent.isValid():
            return

        remaining = len(self._all_records) - len(self._loaded_records)
        if remaining <= 0:
            return

        items_to_fetch = min(remaining, self._batch_size)
        start = len(self._loaded_records)
        end = start + items_to_fetch - 1

        self.beginInsertRows(QModelIndex(), start, end)
        self._loaded_records.extend(self._all_records[start : start + items_to_fetch])
        self.endInsertRows()

    def set_records(self, records: Sequence[RecordDto], batch_size: int = 200) -> None:
        """Replace model contents and load either all records or the initial batch."""
        effective_batch = max(1, int(batch_size))
        self.beginResetModel()
        self._batch_size = effective_batch
        self._all_records = list(records)
        if len(self._all_records) <= effective_batch:
            self._loaded_records = list(self._all_records)
        else:
            self._loaded_records = list(self._all_records[:effective_batch])
        self.endResetModel()

    def loaded_count(self) -> int:
        """Return the number of rows currently loaded into the view."""
        return len(self._loaded_records)

    def total_buffered_count(self) -> int:
        """Return the total number of records buffered in the model."""
        return len(self._all_records)

    def record_at(self, row: int) -> RecordDto | None:
        """Return the RecordDto at the given loaded row index, or None."""
        if 0 <= row < len(self._loaded_records):
            return self._loaded_records[row]
        return None

    def insert_record(self, record: RecordDto) -> None:
        """Insert a single record into the loaded slice without resetting the model."""
        row = len(self._loaded_records)
        self.beginInsertRows(QModelIndex(), row, row)
        self._loaded_records.append(record)
        self._all_records.insert(row, record)
        self.endInsertRows()

    def update_record(self, record: RecordDto) -> bool:
        """Update an existing record in place and emit dataChanged if loaded."""
        for row, existing in enumerate(self._loaded_records):
            if existing.id == record.id:
                self._loaded_records[row] = record
                self._replace_in_buffer(record)
                top_left = self.index(row, 0)
                bottom_right = self.index(row, len(self.COLUMNS) - 1)
                self.dataChanged.emit(
                    top_left,
                    bottom_right,
                    [
                        int(Qt.ItemDataRole.DisplayRole),
                        int(Qt.ItemDataRole.EditRole),
                        int(Qt.ItemDataRole.ToolTipRole),
                        self.RECORD_ROLE,
                        self.SORT_ROLE,
                    ],
                )
                return True

        return self._replace_in_buffer(record)

    def remove_record_by_id(self, record_id: int) -> bool:
        """Remove a record by ID using granular row removal signals."""
        for row, existing in enumerate(self._loaded_records):
            if existing.id == record_id:
                self.beginRemoveRows(QModelIndex(), row, row)
                self._loaded_records.pop(row)
                self._remove_from_buffer(record_id)
                self.endRemoveRows()
                return True

        return self._remove_from_buffer(record_id)

    def _replace_in_buffer(self, record: RecordDto) -> bool:
        for idx, existing in enumerate(self._all_records):
            if existing.id == record.id:
                self._all_records[idx] = record
                return True
        return False

    def _remove_from_buffer(self, record_id: int) -> bool:
        for idx, existing in enumerate(self._all_records):
            if existing.id == record_id:
                self._all_records.pop(idx)
                return True
        return False

    @staticmethod
    def _display_value(record: RecordDto, column: int) -> str:
        if column == 0:
            return str(record.id)
        if column == 1:
            return record.code
        if column == 2:
            return record.title
        if column == 3:
            return record.category
        if column == 4:
            return record.status
        if column == 5:
            label = _PRIORITY_LABELS.get(record.priority)
            return f"{record.priority} - {label}" if label else str(record.priority)
        if column == 6:
            return record.updated_at
        return ""

    @staticmethod
    def _sort_value(record: RecordDto, column: int) -> int | str:
        if column == 0:
            return int(record.id)
        if column == 1:
            return record.code
        if column == 2:
            return record.title
        if column == 3:
            return record.category
        if column == 4:
            return record.status
        if column == 5:
            return int(record.priority)
        if column == 6:
            return record.updated_at
        return ""
