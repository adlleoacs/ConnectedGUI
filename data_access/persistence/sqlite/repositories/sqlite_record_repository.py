"""SQLite implementation of the application RecordRepository protocol."""

from __future__ import annotations

from collections.abc import Sequence
import sqlite3

from application.dto.record_dto import RecordQuery
from application.exceptions import DatabaseError, ValidationError
from application.interfaces.record_repository import RecordRepository
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.mappers import (
    data_record_to_params,
    row_to_data_record,
)
from domain.entities.data_record import DataRecord
from domain.exceptions.domain_errors import DuplicateEntityError, EntityNotFoundError
from domain.rules.record_rules import normalize_code

_RECORD_COLUMNS = (
    "id, code, title, category, status, priority, "
    "description, tags_json, created_at, updated_at"
)


def _escape_like_pattern(value: str) -> str:
    """Escape LIKE wildcard characters using backslash as the escape char."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class SqliteRecordRepository(RecordRepository):
    """SQLite-backed repository for DataRecord entities."""

    SORT_COLUMNS: dict[str, str] = {
        "id": "id",
        "code": "code",
        "title": "title",
        "category": "category",
        "status": "status",
        "priority": "priority",
        "created_at": "created_at",
        "updated_at": "updated_at",
    }

    def __init__(self, connection_manager: SqliteConnectionManager) -> None:
        self._connection_manager = connection_manager

    def get_by_id(self, record_id: int) -> DataRecord | None:
        """Fetch a record by its primary key, or None if not found."""
        with self._connection_manager.connect() as conn:
            row = conn.execute(
                f"SELECT {_RECORD_COLUMNS} FROM data_records WHERE id = ?;",
                (record_id,),
            ).fetchone()
            return row_to_data_record(row) if row is not None else None

    def get_by_code(self, code: str) -> DataRecord | None:
        """Fetch a record by its unique normalized code, or None if not found."""
        normalized = normalize_code(code)
        with self._connection_manager.connect() as conn:
            row = conn.execute(
                f"SELECT {_RECORD_COLUMNS} FROM data_records WHERE code = ?;",
                (normalized,),
            ).fetchone()
            return row_to_data_record(row) if row is not None else None

    def list_records(self, query: RecordQuery) -> tuple[list[DataRecord], int]:
        """Return a page of matching records and the total matching count."""
        sort_column = self.SORT_COLUMNS.get(query.sort_by)
        if sort_column is None:
            raise ValidationError(
                f"Unsupported sort column: {query.sort_by}",
                {"sort_by": f"Unsupported sort column: {query.sort_by}"},
            )

        conditions: list[str] = []
        params: list[object] = []

        search = query.search_text.strip()
        if search:
            pattern = f"%{_escape_like_pattern(search)}%"
            conditions.append(
                "(code LIKE ? ESCAPE '\\' "
                "OR title LIKE ? ESCAPE '\\' "
                "OR category LIKE ? ESCAPE '\\' "
                "OR description LIKE ? ESCAPE '\\')"
            )
            params.extend((pattern, pattern, pattern, pattern))

        if query.category is not None and query.category.strip():
            conditions.append("category = ?")
            params.append(query.category.strip())

        if query.status is not None and query.status.strip():
            conditions.append("status = ?")
            params.append(query.status.strip().lower())

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        direction = "DESC" if query.sort_descending else "ASC"
        order_by = (
            f"{sort_column} {direction}"
            if sort_column == "id"
            else f"{sort_column} {direction}, id ASC"
        )

        page = max(1, query.page)
        page_size = max(1, query.page_size)
        offset = (page - 1) * page_size

        with self._connection_manager.connect() as conn:
            count_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM data_records {where_sql};",
                params,
            ).fetchone()
            total_count = int(count_row["total"]) if count_row is not None else 0

            rows = conn.execute(
                f"SELECT {_RECORD_COLUMNS} FROM data_records {where_sql} "
                f"ORDER BY {order_by} LIMIT ? OFFSET ?;",
                [*params, page_size, offset],
            ).fetchall()

            return [row_to_data_record(row) for row in rows], total_count

    def create(self, record: DataRecord) -> DataRecord:
        """Persist a new record and return the saved entity with assigned id."""
        params = data_record_to_params(record)
        with self._connection_manager.transaction() as conn:
            try:
                cursor = conn.execute(
                    """
                    INSERT INTO data_records (
                        code, title, category, status, priority,
                        description, tags_json, created_at, updated_at
                    )
                    VALUES (
                        :code, :title, :category, :status, :priority,
                        :description, :tags_json, :created_at, :updated_at
                    );
                    """,
                    params,
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateEntityError(
                    f"A record with code '{record.code}' already exists."
                ) from exc

            record_id = cursor.lastrowid
            if record_id is None:
                raise DatabaseError("SQLite insert did not produce a record id.")

            row = conn.execute(
                f"SELECT {_RECORD_COLUMNS} FROM data_records WHERE id = ?;",
                (record_id,),
            ).fetchone()
            if row is None:
                raise DatabaseError(
                    f"Inserted record with id {record_id} could not be retrieved."
                )
            return row_to_data_record(row)

    def update(self, record: DataRecord) -> DataRecord:
        """Persist updates to an existing record and return the updated entity."""
        if record.id is None:
            raise EntityNotFoundError("Cannot update a record without an id.")

        params = data_record_to_params(record)
        with self._connection_manager.transaction() as conn:
            try:
                cursor = conn.execute(
                    """
                    UPDATE data_records
                    SET code = :code,
                        title = :title,
                        category = :category,
                        status = :status,
                        priority = :priority,
                        description = :description,
                        tags_json = :tags_json,
                        created_at = :created_at,
                        updated_at = :updated_at
                    WHERE id = :id;
                    """,
                    params,
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateEntityError(
                    f"A record with code '{record.code}' already exists."
                ) from exc

            if cursor.rowcount == 0:
                raise EntityNotFoundError(
                    f"Record with id {record.id} was not found."
                )

            row = conn.execute(
                f"SELECT {_RECORD_COLUMNS} FROM data_records WHERE id = ?;",
                (record.id,),
            ).fetchone()
            if row is None:
                raise DatabaseError(
                    f"Updated record with id {record.id} could not be retrieved."
                )
            return row_to_data_record(row)

    def delete(self, record_id: int) -> bool:
        """Delete a record by id; return True if deleted or False if missing."""
        with self._connection_manager.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM data_records WHERE id = ?;",
                (record_id,),
            )
            return cursor.rowcount > 0

    def bulk_create(self, records: Sequence[DataRecord]) -> int:
        """Insert multiple records in a batch and return the count inserted."""
        if not records:
            return 0

        params_list = [data_record_to_params(record) for record in records]
        with self._connection_manager.transaction() as conn:
            try:
                cursor = conn.executemany(
                    """
                    INSERT INTO data_records (
                        code, title, category, status, priority,
                        description, tags_json, created_at, updated_at
                    )
                    VALUES (
                        :code, :title, :category, :status, :priority,
                        :description, :tags_json, :created_at, :updated_at
                    );
                    """,
                    params_list,
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateEntityError(
                    "Duplicate record code encountered during bulk insert."
                ) from exc

            return cursor.rowcount if cursor.rowcount >= 0 else len(params_list)

    def count(self) -> int:
        """Return total number of stored records."""
        with self._connection_manager.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total FROM data_records;"
            ).fetchone()
            return int(row["total"]) if row is not None else 0

    def list_categories(self) -> list[str]:
        """Return sorted distinct record categories."""
        with self._connection_manager.connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT category FROM data_records ORDER BY category ASC;"
            ).fetchall()
            return [str(row["category"]) for row in rows]
