"""Inspect SQLite EXPLAIN QUERY PLAN and timings for representative repository queries."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from application.dto.record_dto import CreateRecordRequest
from application.services.record_service import RecordService
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    _RECORD_COLUMNS,
    SqliteRecordRepository,
)


def _seed_database(db_path: Path, count: int = 10000) -> SqliteConnectionManager:
    manager = SqliteConnectionManager(db_path)
    SqliteMigrator(manager).migrate()
    service = RecordService(SqliteRecordRepository(manager))
    statuses = ("active", "draft", "archived", "flagged")
    requests = [
        CreateRecordRequest(
            code=f"QP-{idx:05d}",
            title=f"Query Plan Record {idx}",
            category=f"Category-{idx % 8}",
            status=statuses[idx % len(statuses)],
            priority=(idx % 4) + 1,
            description=f"Representative SQLite query plan row {idx}",
            tags=("qp", f"cat{idx % 8}"),
        )
        for idx in range(count)
    ]
    service.bulk_create_records(requests)
    return manager


def main() -> int:
    """Seed a 10k-row SQLite DB and print EXPLAIN QUERY PLAN for repository queries."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "query_plan.db"
        manager = _seed_database(db_path, count=10000)
        try:
            queries: list[tuple[str, str, tuple[object, ...]]] = [
                (
                    "get_by_id",
                    f"SELECT {_RECORD_COLUMNS} FROM data_records WHERE id = ?;",
                    (5000,),
                ),
                (
                    "get_by_code",
                    f"SELECT {_RECORD_COLUMNS} FROM data_records WHERE code = ?;",
                    ("QP-05000",),
                ),
                (
                    "list_records_default_page",
                    f"SELECT {_RECORD_COLUMNS} FROM data_records ORDER BY id ASC LIMIT ? OFFSET ?;",
                    (50, 0),
                ),
                (
                    "list_records_category_updated_at",
                    f"SELECT {_RECORD_COLUMNS} FROM data_records "
                    "WHERE category = ? ORDER BY updated_at DESC, id ASC LIMIT ? OFFSET ?;",
                    ("Category-3", 50, 0),
                ),
                (
                    "list_records_status_title",
                    f"SELECT {_RECORD_COLUMNS} FROM data_records "
                    "WHERE status = ? ORDER BY title ASC, id ASC LIMIT ? OFFSET ?;",
                    ("active", 50, 0),
                ),
                (
                    "list_records_like_search",
                    f"SELECT {_RECORD_COLUMNS} FROM data_records "
                    "WHERE (code LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\' "
                    "OR category LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\') "
                    "ORDER BY id ASC LIMIT ? OFFSET ?;",
                    ("%Record 42%", "%Record 42%", "%Record 42%", "%Record 42%", 50, 0),
                ),
                (
                    "count_all",
                    "SELECT COUNT(*) AS total FROM data_records;",
                    (),
                ),
                (
                    "list_categories",
                    "SELECT DISTINCT category FROM data_records ORDER BY category ASC;",
                    (),
                ),
            ]

            with manager.connect() as conn:
                print("SQLite Query Plans (10,000 rows, SQLite WAL mode)")
                print("=" * 72)
                for name, sql, params in queries:
                    plan_rows = conn.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
                    plan_lines = [str(row["detail"]) for row in plan_rows]
                    start = time.perf_counter()
                    conn.execute(sql, params).fetchall()
                    elapsed_ms = (time.perf_counter() - start) * 1000.0
                    kind = (
                        "INDEX/SEARCH"
                        if any("SEARCH" in line or "INDEX" in line for line in plan_lines)
                        else "SCAN"
                    )
                    print(f"[{name}] ({kind}, {elapsed_ms:.3f} ms)")
                    for line in plan_lines:
                        print(f"  - {line}")
        finally:
            manager.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
