"""Proxy model for filtering and sorting local RecordDto rows."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QObject, QPersistentModelIndex, QSortFilterProxyModel

from application.dto.record_dto import RecordDto
from presentation.models.record_table_model import RecordTableModel


class RecordFilterProxyModel(QSortFilterProxyModel):
    """Filters RecordTableModel rows by text, category, and status and sorts via SORT_ROLE."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._search_text: str = ""
        self._category_filter: str | None = None
        self._status_filter: str | None = None
        self.setSortRole(RecordTableModel.SORT_ROLE)

    @property
    def search_text(self) -> str:
        """Return the active case-insensitive search query."""
        return self._search_text

    @property
    def category_filter(self) -> str | None:
        """Return the active exact category filter, or None."""
        return self._category_filter

    @property
    def status_filter(self) -> str | None:
        """Return the active exact status filter, or None."""
        return self._status_filter

    def set_search_text(self, text: str) -> None:
        """Set free-text search filter across code, title, category, description, and tags."""
        normalized = text.strip()
        if normalized == self._search_text:
            return
        self.beginFilterChange()
        self._search_text = normalized
        self.endFilterChange()

    def set_category_filter(self, category: str | None) -> None:
        """Set exact category filter (or None for all categories)."""
        normalized = category.strip() if isinstance(category, str) and category.strip() else None
        if normalized == self._category_filter:
            return
        self.beginFilterChange()
        self._category_filter = normalized
        self.endFilterChange()

    def set_status_filter(self, status: str | None) -> None:
        """Set exact status filter (or None for all statuses)."""
        normalized = status.strip() if isinstance(status, str) and status.strip() else None
        if normalized == self._status_filter:
            return
        self.beginFilterChange()
        self._status_filter = normalized
        self.endFilterChange()

    def filterAcceptsRow(
        self,
        source_row: int,
        source_parent: QModelIndex | QPersistentModelIndex,
    ) -> bool:
        """Accept rows matching active category, status, and free-text filters."""
        source = self.sourceModel()
        if source is None:
            return False

        record = source.index(source_row, 0, source_parent).data(RecordTableModel.RECORD_ROLE)
        if not isinstance(record, RecordDto):
            return False

        if self._category_filter is not None and record.category != self._category_filter:
            return False

        if self._status_filter is not None and record.status != self._status_filter:
            return False

        if self._search_text:
            needle = self._search_text.lower()
            haystack_parts = (
                record.code,
                record.title,
                record.category,
                record.description,
                *record.tags,
            )
            if not any(needle in part.lower() for part in haystack_parts):
                return False

        return True

    def lessThan(
        self,
        source_left: QModelIndex | QPersistentModelIndex,
        source_right: QModelIndex | QPersistentModelIndex,
    ) -> bool:
        """Compare cells using typed SORT_ROLE values."""
        left_val = source_left.data(RecordTableModel.SORT_ROLE)
        right_val = source_right.data(RecordTableModel.SORT_ROLE)

        if left_val is None and right_val is None:
            return False
        if left_val is None:
            return True
        if right_val is None:
            return False

        if isinstance(left_val, int) and isinstance(right_val, int):
            return left_val < right_val

        return str(left_val).lower() < str(right_val).lower()
