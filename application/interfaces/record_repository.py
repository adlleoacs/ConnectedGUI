"""Repository protocol for local data record persistence."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from application.dto.record_dto import RecordQuery
from domain.entities.data_record import DataRecord


class RecordRepository(Protocol):
    """Persistence port for local DataRecord entities."""

    def get_by_id(self, record_id: int) -> DataRecord | None:
        """Fetch a record by its primary key, or None if not found."""
        ...

    def get_by_code(self, code: str) -> DataRecord | None:
        """Fetch a record by its unique normalized code, or None if not found."""
        ...

    def list_records(self, query: RecordQuery) -> tuple[list[DataRecord], int]:
        """Return a page of matching records and the total matching count."""
        ...

    def create(self, record: DataRecord) -> DataRecord:
        """Persist a new record and return the saved entity with assigned id."""
        ...

    def update(self, record: DataRecord) -> DataRecord:
        """Persist updates to an existing record and return the updated entity."""
        ...

    def delete(self, record_id: int) -> bool:
        """Delete a record by id; return True if deleted or False if missing."""
        ...

    def bulk_create(self, records: Sequence[DataRecord]) -> int:
        """Insert multiple records in a batch and return the count inserted."""
        ...

    def count(self) -> int:
        """Return total number of stored records."""
        ...

    def list_categories(self) -> list[str]:
        """Return sorted distinct record categories."""
        ...
