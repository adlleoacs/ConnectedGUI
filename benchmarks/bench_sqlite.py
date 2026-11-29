"""Performance benchmarks for SQLite-backed RecordService operations at 1k and 10k scale."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from application.dto.record_dto import RecordQuery
from application.services.record_service import RecordService
from benchmarks.conftest import make_record_requests
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    SqliteRecordRepository,
)


def _create_sqlite_service(db_path: Path) -> tuple[SqliteConnectionManager, RecordService]:
    manager = SqliteConnectionManager(db_path)
    SqliteMigrator(manager).migrate()
    repo = SqliteRecordRepository(manager)
    return manager, RecordService(repo)


def test_bench_sqlite_bulk_insert_1k(benchmark: Any, tmp_path: Path) -> None:
    """Measure bulk_create_records throughput for 1,000 records."""
    requests = make_record_requests(1000, prefix="INS")
    counter = 0

    def _run() -> int:
        nonlocal counter
        counter += 1
        manager, service = _create_sqlite_service(tmp_path / f"bulk_{counter}.db")
        try:
            return service.bulk_create_records(requests)
        finally:
            manager.close()

    inserted = benchmark.pedantic(_run, rounds=5, iterations=1)
    assert inserted == 1000


@pytest.fixture(params=[1000, 10000], ids=["1k", "10k"])
def seeded_record_service(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
) -> Any:
    """Provide a RecordService seeded with 1k or 10k records."""
    size = int(request.param)
    db_path = tmp_path_factory.mktemp(f"sqlite_{size}") / "bench.db"
    manager, service = _create_sqlite_service(db_path)
    service.bulk_create_records(make_record_requests(size, prefix="SEED"))
    try:
        yield size, service
    finally:
        manager.close()


def test_bench_sqlite_list_first_page(benchmark: Any, seeded_record_service: Any) -> None:
    """Measure paginated query latency on page 1."""
    size, service = seeded_record_service
    query = RecordQuery(page=1, page_size=50, sort_by="id")
    result = benchmark(service.list_records, query)
    assert result.total_count == size


def test_bench_sqlite_list_last_page(benchmark: Any, seeded_record_service: Any) -> None:
    """Measure paginated query latency on the final page."""
    size, service = seeded_record_service
    last_page = max(1, size // 50)
    query = RecordQuery(page=last_page, page_size=50, sort_by="id")
    result = benchmark(service.list_records, query)
    assert len(result.items) == 50


def test_bench_sqlite_search_term(benchmark: Any, seeded_record_service: Any) -> None:
    """Measure multi-column LIKE search query latency."""
    _size, service = seeded_record_service
    query = RecordQuery(search_text="Item 42", page=1, page_size=50)
    result = benchmark(service.list_records, query)
    assert result.total_count >= 1


def test_bench_sqlite_category_filter_sort(benchmark: Any, seeded_record_service: Any) -> None:
    """Measure indexed category filter with updated_at descending sort."""
    _size, service = seeded_record_service
    query = RecordQuery(
        category="Group-3",
        sort_by="updated_at",
        sort_descending=True,
        page=1,
        page_size=50,
    )
    result = benchmark(service.list_records, query)
    assert result.total_count > 0


def test_bench_sqlite_total_count(benchmark: Any, seeded_record_service: Any) -> None:
    """Measure COUNT(*) query latency."""
    size, service = seeded_record_service
    total = benchmark(service.get_total_count)
    assert total == size
