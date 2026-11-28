"""Integration tests for SQLite connection management, migrations, and repository."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3

import pytest

from application.dto.record_dto import CreateRecordRequest, RecordQuery
from application.exceptions import DatabaseError, ValidationError
from application.services.record_service import RecordService
from application.workflows.data_sync_workflow import DataSyncWorkflow
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import Migration, SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    SqliteRecordRepository,
)
from domain.entities.data_record import DataRecord
from domain.exceptions.domain_errors import DuplicateEntityError, EntityNotFoundError
from domain.value_objects.record_status import RecordPriority, RecordStatus


def _make_record(
    code: str,
    *,
    title: str = "Sample Title",
    category: str = "Engineering",
    status: RecordStatus = RecordStatus.ACTIVE,
    priority: RecordPriority = RecordPriority.MEDIUM,
    description: str = "Sample description",
    tags: tuple[str, ...] = ("core",),
    record_id: int | None = None,
) -> DataRecord:
    """Create a valid DataRecord domain entity for integration testing."""
    return DataRecord(
        id=record_id,
        code=code,
        title=title,
        category=category,
        status=status,
        priority=priority,
        description=description,
        tags=tags,
    )


def test_sqlite_migrator_applies_v1_and_v2_idempotently(tmp_path: Path) -> None:
    """SqliteMigrator applies v1 and v2 once, tracks schema_migrations, and is idempotent."""
    db_path = tmp_path / "db" / "migrations.db"
    manager = SqliteConnectionManager(db_path)
    try:
        migrator = SqliteMigrator(manager)
        assert migrator.current_version() == 0

        first_run = migrator.migrate()
        assert first_run == [1, 2]
        assert migrator.current_version() == 2

        second_run = migrator.migrate()
        assert second_run == []
        assert migrator.current_version() == 2

        with manager.connect() as conn:
            migration_rows = conn.execute(
                "SELECT version, description, applied_at FROM schema_migrations ORDER BY version ASC;"
            ).fetchall()
            assert [int(row["version"]) for row in migration_rows] == [1, 2]
            assert all(str(row["applied_at"]).strip() for row in migration_rows)

            index_rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'data_records';"
            ).fetchall()
            index_names = {str(row["name"]) for row in index_rows}
            assert {
                "idx_data_records_code",
                "idx_data_records_category",
                "idx_data_records_status",
                "idx_data_records_updated_at",
                "idx_data_records_title",
            }.issubset(index_names)
    finally:
        manager.close()


def test_sqlite_migrator_rolls_back_failed_migration_and_raises_database_error(
    tmp_path: Path,
) -> None:
    """A failing migration rolls back partial DDL/DML and raises DatabaseError."""
    db_path = tmp_path / "db" / "failed_migration.db"
    manager = SqliteConnectionManager(db_path)

    def apply_v1(conn: sqlite3.Connection) -> None:
        conn.execute("CREATE TABLE sample_items (id INTEGER PRIMARY KEY, name TEXT NOT NULL);")

    def apply_failing_v2(conn: sqlite3.Connection) -> None:
        conn.execute("CREATE TABLE partial_table (id INTEGER PRIMARY KEY);")
        conn.execute("INSERT INTO sample_items (name) VALUES ('should_rollback');")
        conn.execute("INVALID SQL STATEMENT THAT FAILS;")

    migrations = (
        Migration(version=1, description="Create sample_items", apply=apply_v1),
        Migration(version=2, description="Broken migration", apply=apply_failing_v2),
    )

    try:
        migrator = SqliteMigrator(manager, migrations=migrations)
        with pytest.raises(DatabaseError, match="SQLite transaction failed"):
            migrator.migrate()

        assert migrator.current_version() == 1

        with manager.connect() as conn:
            partial = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'partial_table';"
            ).fetchone()
            assert partial is None

            rows = conn.execute("SELECT name FROM sample_items;").fetchall()
            assert rows == []
    finally:
        manager.close()


def test_connection_manager_file_wal_and_memory_databases(tmp_path: Path) -> None:
    """SqliteConnectionManager configures WAL on file DBs and persists :memory: DBs."""
    file_db = tmp_path / "storage" / "app.db"
    file_manager = SqliteConnectionManager(file_db)
    try:
        with file_manager.connect() as conn:
            journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
            foreign_keys = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
            assert str(journal_mode).lower() == "wal"
            assert int(foreign_keys) == 1
            conn.execute("CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);")

        with file_manager.transaction() as conn:
            conn.execute("INSERT INTO kv (k, v) VALUES ('alpha', 'one');")

        with file_manager.connect() as conn:
            row = conn.execute("SELECT v FROM kv WHERE k = 'alpha';").fetchone()
            assert row is not None and row["v"] == "one"
    finally:
        file_manager.close()

    mem_manager = SqliteConnectionManager(":memory:")
    try:
        assert mem_manager.db_path == ":memory:"
        with mem_manager.transaction() as conn:
            conn.execute("CREATE TABLE mem_kv (k TEXT PRIMARY KEY, v INTEGER NOT NULL);")
            conn.execute("INSERT INTO mem_kv (k, v) VALUES ('count', 42);")

        with mem_manager.connect() as conn:
            row = conn.execute("SELECT v FROM mem_kv WHERE k = 'count';").fetchone()
            assert row is not None and int(row["v"]) == 42
    finally:
        mem_manager.close()


def test_connection_manager_transaction_rollback_and_invalid_path(tmp_path: Path) -> None:
    """transaction() rolls back on exceptions and invalid paths raise DatabaseError."""
    db_path = tmp_path / "tx.db"
    manager = SqliteConnectionManager(db_path)
    try:
        with manager.transaction() as conn:
            conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT NOT NULL);")
            conn.execute("INSERT INTO items (label) VALUES ('committed');")

        with pytest.raises(RuntimeError, match="forced failure"):
            with manager.transaction() as conn:
                conn.execute("INSERT INTO items (label) VALUES ('rolled_back');")
                raise RuntimeError("forced failure")

        with manager.connect() as conn:
            labels = [
                str(row["label"])
                for row in conn.execute("SELECT label FROM items ORDER BY id ASC;").fetchall()
            ]
            assert labels == ["committed"]
    finally:
        manager.close()

    directory_as_db = tmp_path / "existing_dir"
    directory_as_db.mkdir()
    bad_manager = SqliteConnectionManager(directory_as_db)
    try:
        with pytest.raises(DatabaseError, match="Failed to connect"):
            with bad_manager.connect():
                pass
    finally:
        bad_manager.close()


@pytest.fixture
def sqlite_repo(tmp_path: Path) -> SqliteRecordRepository:
    """Provide a migrated SqliteRecordRepository backed by a temporary SQLite file."""
    manager = SqliteConnectionManager(tmp_path / "records.db")
    SqliteMigrator(manager).migrate()
    repo = SqliteRecordRepository(manager)
    yield repo
    manager.close()


def test_sqlite_repository_crud_and_error_cases(
    sqlite_repo: SqliteRecordRepository,
) -> None:
    """SqliteRecordRepository supports CRUD and raises expected domain/validation errors."""
    created = sqlite_repo.create(
        _make_record(
            "rec-01",
            title="Primary Turbine",
            category="Energy",
            status=RecordStatus.ACTIVE,
            priority=RecordPriority.HIGH,
            description="Main unit",
            tags=("critical", "telemetry"),
        )
    )
    assert created.id is not None
    assert created.code == "REC-01"
    assert created.tags == ("critical", "telemetry")

    by_id = sqlite_repo.get_by_id(created.id)
    assert by_id is not None
    assert by_id.title == "Primary Turbine"

    by_code = sqlite_repo.get_by_code("  rec-01 ")
    assert by_code is not None
    assert by_code.id == created.id

    with pytest.raises(DuplicateEntityError):
        sqlite_repo.create(_make_record("REC-01", title="Duplicate"))

    updated = sqlite_repo.update(
        _make_record(
            "REC-01",
            record_id=created.id,
            title="Updated Turbine",
            category="Energy",
            status=RecordStatus.FLAGGED,
            priority=RecordPriority.CRITICAL,
            description="Updated description",
            tags=("verified",),
        )
    )
    assert updated.title == "Updated Turbine"
    assert updated.status == RecordStatus.FLAGGED
    assert updated.priority == RecordPriority.CRITICAL
    assert updated.tags == ("verified",)

    second = sqlite_repo.create(_make_record("REC-02", title="Secondary Unit"))
    with pytest.raises(DuplicateEntityError):
        sqlite_repo.update(
            _make_record("REC-01", record_id=second.id, title="Colliding Code")
        )

    with pytest.raises(EntityNotFoundError):
        sqlite_repo.update(_make_record("MISSING-1", record_id=999999))

    with pytest.raises(EntityNotFoundError):
        sqlite_repo.update(_make_record("MISSING-2", record_id=None))

    with pytest.raises(ValidationError) as exc_info:
        sqlite_repo.list_records(RecordQuery(sort_by="nonexistent_column"))
    assert "sort_by" in exc_info.value.field_errors

    assert sqlite_repo.delete(created.id) is True
    assert sqlite_repo.delete(created.id) is False
    assert sqlite_repo.get_by_id(created.id) is None


def test_sqlite_repository_list_filtering_sorting_pagination_and_aggregates(
    sqlite_repo: SqliteRecordRepository,
) -> None:
    """list_records handles search, category/status filters, sorting, and pagination."""
    seed_records = [
        _make_record(
            "ENG-001",
            title="Alpha Sensor 100% Check",
            category="Engineering",
            status=RecordStatus.ACTIVE,
            priority=RecordPriority.LOW,
            description="Calibrated probe",
        ),
        _make_record(
            "ENG-002",
            title="Beta Valve",
            category="Engineering",
            status=RecordStatus.DRAFT,
            priority=RecordPriority.HIGH,
            description="Pending 100% inspection",
        ),
        _make_record(
            "OPS-001",
            title="Gamma Relay",
            category="Operations",
            status=RecordStatus.ACTIVE,
            priority=RecordPriority.CRITICAL,
            description="Substation relay",
        ),
        _make_record(
            "FIN-001",
            title="Delta Ledger",
            category="Finance",
            status=RecordStatus.ARCHIVED,
            priority=RecordPriority.MEDIUM,
            description="Quarterly archive",
        ),
        _make_record(
            "ENG-003",
            title="Epsilon Sensor",
            category="Engineering",
            status=RecordStatus.ACTIVE,
            priority=RecordPriority.HIGH,
            description="Field monitor",
        ),
    ]
    for record in seed_records:
        sqlite_repo.create(record)

    assert sqlite_repo.count() == 5
    assert sqlite_repo.list_categories() == ["Engineering", "Finance", "Operations"]

    # Wildcard '%' in search_text must be escaped and match literally.
    percent_items, percent_total = sqlite_repo.list_records(
        RecordQuery(search_text="100%")
    )
    assert percent_total == 2
    assert {item.code for item in percent_items} == {"ENG-001", "ENG-002"}

    # Category + status filtering + descending sort by priority.
    filtered, filtered_total = sqlite_repo.list_records(
        RecordQuery(
            category="Engineering",
            status="ACTIVE",
            sort_by="priority",
            sort_descending=True,
        )
    )
    assert filtered_total == 2
    assert [item.code for item in filtered] == ["ENG-003", "ENG-001"]

    # Ascending sort by code + pagination (LIMIT / OFFSET + accurate total_count).
    page_1, total_p1 = sqlite_repo.list_records(
        RecordQuery(sort_by="code", sort_descending=False, page=1, page_size=2)
    )
    page_2, total_p2 = sqlite_repo.list_records(
        RecordQuery(sort_by="code", sort_descending=False, page=2, page_size=2)
    )
    page_3, total_p3 = sqlite_repo.list_records(
        RecordQuery(sort_by="code", sort_descending=False, page=3, page_size=2)
    )
    assert total_p1 == total_p2 == total_p3 == 5
    assert [r.code for r in page_1] == ["ENG-001", "ENG-002"]
    assert [r.code for r in page_2] == ["ENG-003", "FIN-001"]
    assert [r.code for r in page_3] == ["OPS-001"]


def test_sqlite_repository_bulk_create_and_atomic_rollback(
    sqlite_repo: SqliteRecordRepository,
) -> None:
    """bulk_create inserts 2,000 records cleanly and rolls back whole batch on duplicate."""
    batch = [
        _make_record(
            f"BLK-{index:05d}",
            title=f"Bulk Record {index}",
            category="Inventory",
        )
        for index in range(1, 2001)
    ]

    inserted = sqlite_repo.bulk_create(batch)
    assert inserted == 2000
    assert sqlite_repo.count() == 2000

    failing_batch = [
        _make_record("FAIL-00001", title="First Valid"),
        _make_record("FAIL-00002", title="Second Valid"),
        _make_record("BLK-01000", title="Collides With Existing"),
    ]
    with pytest.raises(DuplicateEntityError):
        sqlite_repo.bulk_create(failing_batch)

    assert sqlite_repo.count() == 2000
    assert sqlite_repo.get_by_code("FAIL-00001") is None
    assert sqlite_repo.get_by_code("FAIL-00002") is None


def test_end_to_end_record_service_and_data_sync_workflow_with_sqlite(
    tmp_path: Path,
) -> None:
    """RecordService + DataSyncWorkflow + SqliteRecordRepository generate and export 1,000 records."""
    manager = SqliteConnectionManager(tmp_path / "workflow.db")
    try:
        SqliteMigrator(manager).migrate()
        repo = SqliteRecordRepository(manager)
        service = RecordService(repo)
        workflow = DataSyncWorkflow(service)

        gen_progress: list[tuple[int, int, str]] = []
        created_count = workflow.generate_sample_records(
            1000,
            chunk_size=250,
            on_progress=lambda cur, tot, msg: gen_progress.append((cur, tot, msg)),
        )
        assert created_count == 1000
        assert service.get_total_count() == 1000
        assert len(gen_progress) == 4
        assert gen_progress[-1][:2] == (1000, 1000)

        manual = service.create_record(
            CreateRecordRequest(
                code="MANUAL-01",
                title="Manual Verification Entry",
                category="Audit",
                status="active",
                priority=3,
                tags=("manual", "qa"),
            )
        )
        assert manual.id > 0
        assert service.get_total_count() == 1001

        export_path = tmp_path / "exports" / "records.json"
        export_progress: list[tuple[int, int, str]] = []
        exported_count = workflow.export_records_to_json(
            export_path,
            page_size=300,
            on_progress=lambda cur, tot, msg: export_progress.append((cur, tot, msg)),
        )
        assert exported_count == 1001
        assert export_progress[-1][:2] == (1001, 1001)

        exported_payload = json.loads(export_path.read_text(encoding="utf-8"))
        assert isinstance(exported_payload, list)
        assert len(exported_payload) == 1001
        assert any(entry["code"] == "MANUAL-01" for entry in exported_payload)
    finally:
        manager.close()
