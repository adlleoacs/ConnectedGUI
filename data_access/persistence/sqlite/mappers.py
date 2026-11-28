"""Mappers converting between sqlite3.Row objects and DataRecord entities."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import sqlite3
from typing import Any

from application.exceptions import DatabaseError
from domain.entities.data_record import DataRecord
from domain.value_objects.record_status import RecordPriority, RecordStatus


def row_to_data_record(row: sqlite3.Row) -> DataRecord:
    """Convert a SQLite row from data_records into a DataRecord entity."""
    try:
        raw_tags_json = row["tags_json"]
        decoded_tags = json.loads(raw_tags_json) if raw_tags_json else []
        if not isinstance(decoded_tags, list):
            raise ValueError("tags_json must decode to a JSON array.")

        created_raw = row["created_at"]
        updated_raw = row["updated_at"]
        created_at = datetime.fromisoformat(created_raw) if created_raw else None
        updated_at = datetime.fromisoformat(updated_raw) if updated_raw else None

        return DataRecord(
            id=int(row["id"]) if row["id"] is not None else None,
            code=str(row["code"]),
            title=str(row["title"]),
            category=str(row["category"]),
            status=RecordStatus(str(row["status"])),
            priority=RecordPriority(int(row["priority"])),
            description=str(row["description"]),
            tags=tuple(str(tag) for tag in decoded_tags),
            created_at=created_at,
            updated_at=updated_at,
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise DatabaseError(f"Failed to map SQLite row to DataRecord: {exc}") from exc


def data_record_to_params(record: DataRecord) -> dict[str, Any]:
    """Convert a DataRecord entity into a named-parameter dictionary for SQLite."""
    now = datetime.now(timezone.utc)
    created_at = record.created_at if record.created_at is not None else now
    updated_at = record.updated_at if record.updated_at is not None else now

    return {
        "id": record.id,
        "code": record.code,
        "title": record.title,
        "category": record.category,
        "status": record.status.value,
        "priority": int(record.priority.value),
        "description": record.description,
        "tags_json": json.dumps(list(record.tags)),
        "created_at": created_at.isoformat(),
        "updated_at": updated_at.isoformat(),
    }
