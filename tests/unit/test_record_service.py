"""Unit tests for RecordService using a local in-memory RecordRepository."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest

from application.dto.record_dto import (
    CreateRecordRequest,
    PagedResult,
    RecordQuery,
    UpdateRecordRequest,
)
from application.exceptions import ConflictError, NotFoundError, ValidationError
from application.interfaces.record_repository import RecordRepository
from application.services.record_service import RecordService
from domain.entities.data_record import DataRecord


class InMemoryRecordRepository(RecordRepository):
    """In-memory implementation of RecordRepository for unit testing."""

    def __init__(self) -> None:
        self._records: dict[int, DataRecord] = {}
        self._next_id = 1

    def get_by_id(self, record_id: int) -> DataRecord | None:
        record = self._records.get(record_id)
        return replace(record) if record is not None else None

    def get_by_code(self, code: str) -> DataRecord | None:
        for record in self._records.values():
            if record.code == code:
                return replace(record)
        return None

    def list_records(self, query: RecordQuery) -> tuple[list[DataRecord], int]:
        items = list(self._records.values())

        if query.category:
            items = [item for item in items if item.category == query.category]

        if query.status:
            items = [item for item in items if item.status.value == query.status]

        needle = query.search_text.strip().lower()
        if needle:
            items = [
                item
                for item in items
                if needle in item.code.lower()
                or needle in item.title.lower()
                or needle in item.category.lower()
                or needle in item.description.lower()
                or any(needle in tag.lower() for tag in item.tags)
            ]

        sort_key = (
            query.sort_by
            if query.sort_by
            in {
                "id",
                "code",
                "title",
                "category",
                "status",
                "priority",
            }
            else "id"
        )
        items.sort(
            key=lambda item: getattr(item, sort_key),
            reverse=query.sort_descending,
        )

        total_count = len(items)
        offset = (query.page - 1) * query.page_size
        page_items = [replace(item) for item in items[offset : offset + query.page_size]]
        return page_items, total_count

    def create(self, record: DataRecord) -> DataRecord:
        saved = replace(record, id=self._next_id)
        self._next_id += 1
        assert saved.id is not None
        self._records[saved.id] = saved
        return replace(saved)

    def update(self, record: DataRecord) -> DataRecord:
        assert record.id is not None
        saved = replace(record)
        self._records[record.id] = saved
        return replace(saved)

    def delete(self, record_id: int) -> bool:
        return self._records.pop(record_id, None) is not None

    def bulk_create(self, records: Sequence[DataRecord]) -> int:
        inserted = 0
        for record in records:
            self.create(record)
            inserted += 1
        return inserted

    def count(self) -> int:
        return len(self._records)

    def list_categories(self) -> list[str]:
        return sorted({record.category for record in self._records.values()})


def _make_service() -> RecordService:
    """Create a RecordService backed by a fresh InMemoryRecordRepository."""
    return RecordService(InMemoryRecordRepository())


def test_create_record_valid_normalizes_and_returns_dto() -> None:
    """create_record normalizes fields, assigns id/timestamps, and returns a DTO."""
    service = _make_service()

    created = service.create_record(
        CreateRecordRequest(
            code="  rec-101  ",
            title="  Pump Pressure  ",
            category="  Operations  ",
            status=" ACTIVE ",
            priority=3,
            description="Primary pump telemetry",
            tags=("Core", "core", " Telemetry "),
        )
    )

    assert created.id == 1
    assert created.code == "REC-101"
    assert created.title == "Pump Pressure"
    assert created.category == "Operations"
    assert created.status == "active"
    assert created.priority == 3
    assert created.description == "Primary pump telemetry"
    assert created.tags == ("core", "telemetry")
    assert created.created_at != ""
    assert created.updated_at != ""


def test_create_record_duplicate_code_raises_conflict_error() -> None:
    """Creating a record whose normalized code already exists raises ConflictError."""
    service = _make_service()
    service.create_record(CreateRecordRequest(code="REC-001", title="First", category="Finance"))

    with pytest.raises(ConflictError):
        service.create_record(
            CreateRecordRequest(code=" rec-001 ", title="Duplicate", category="Finance")
        )


@pytest.mark.parametrize(
    ("bad_kwargs", "expected_field"),
    [
        ({"status": "unknown"}, "status"),
        ({"priority": 0}, "priority"),
        ({"priority": 5}, "priority"),
        ({"priority": True}, "priority"),
        ({"code": "X"}, "code"),
        ({"title": "A"}, "title"),
        ({"category": "   "}, "category"),
        ({"description": "D" * 2001}, "description"),
        ({"tags": tuple(f"t{i}" for i in range(11))}, "tags"),
    ],
)
def test_create_record_invalid_fields_raise_validation_error(
    bad_kwargs: dict[str, object],
    expected_field: str,
) -> None:
    """Invalid status, priority, or entity fields raise ValidationError."""
    service = _make_service()
    payload: dict[str, object] = {
        "code": "REC-010",
        "title": "Valid Title",
        "category": "Quality",
        "status": "active",
        "priority": 2,
        "description": "",
        "tags": (),
    }
    payload.update(bad_kwargs)

    with pytest.raises(ValidationError) as exc_info:
        service.create_record(CreateRecordRequest(**payload))  # type: ignore[arg-type]

    assert expected_field in exc_info.value.field_errors


def test_create_record_archived_and_critical_raises_validation_error() -> None:
    """Archived + CRITICAL business rule violation translates to ValidationError."""
    service = _make_service()

    with pytest.raises(ValidationError):
        service.create_record(
            CreateRecordRequest(
                code="REC-099",
                title="Critical Archive",
                category="Quality",
                status="archived",
                priority=4,
            )
        )


def test_get_record_found_and_missing() -> None:
    """get_record returns the matching DTO or raises NotFoundError when absent."""
    service = _make_service()
    created = service.create_record(
        CreateRecordRequest(code="REC-002", title="Alpha", category="Inventory")
    )

    fetched = service.get_record(created.id)
    assert fetched == created

    with pytest.raises(NotFoundError):
        service.get_record(9999)


def test_update_record_found_missing_and_duplicate_code() -> None:
    """update_record updates fields, rejects missing IDs, and prevents code collisions."""
    service = _make_service()
    first = service.create_record(
        CreateRecordRequest(code="REC-001", title="First", category="Ops")
    )
    second = service.create_record(
        CreateRecordRequest(code="REC-002", title="Second", category="Ops")
    )

    updated = service.update_record(
        UpdateRecordRequest(
            id=first.id,
            code="rec-001-rev",
            title="First Updated",
            category="Engineering",
            status="flagged",
            priority=4,
            description="Updated notes",
            tags=("review",),
        )
    )
    assert updated.id == first.id
    assert updated.code == "REC-001-REV"
    assert updated.title == "First Updated"
    assert updated.category == "Engineering"
    assert updated.status == "flagged"
    assert updated.priority == 4
    assert updated.created_at == first.created_at

    with pytest.raises(NotFoundError):
        service.update_record(
            UpdateRecordRequest(
                id=404,
                code="REC-404",
                title="Missing",
                category="Ops",
            )
        )

    with pytest.raises(ConflictError):
        service.update_record(
            UpdateRecordRequest(
                id=second.id,
                code="REC-001-REV",
                title="Collision",
                category="Ops",
            )
        )


def test_delete_record_found_and_missing() -> None:
    """delete_record deletes existing records and raises NotFoundError if absent."""
    service = _make_service()
    created = service.create_record(
        CreateRecordRequest(code="REC-DEL", title="Disposable", category="Temp")
    )

    service.delete_record(created.id)
    with pytest.raises(NotFoundError):
        service.get_record(created.id)

    with pytest.raises(NotFoundError):
        service.delete_record(created.id)


def test_list_records_pagination_and_total_pages() -> None:
    """list_records paginates items accurately and validates page bounds."""
    service = _make_service()
    for index in range(1, 8):
        service.create_record(
            CreateRecordRequest(
                code=f"PG-{index:03d}",
                title=f"Page Item {index}",
                category="Engineering",
            )
        )

    page1 = service.list_records(RecordQuery(page=1, page_size=3))
    page3 = service.list_records(RecordQuery(page=3, page_size=3))

    assert page1.total_count == 7
    assert page1.total_pages == 3
    assert [item.code for item in page1.items] == ["PG-001", "PG-002", "PG-003"]
    assert [item.code for item in page3.items] == ["PG-007"]

    empty_page = PagedResult(items=(), total_count=0, page=1, page_size=10)
    assert empty_page.total_pages == 1
    zero_size_page = PagedResult(items=(), total_count=5, page=1, page_size=0)
    assert zero_size_page.total_pages == 1


@pytest.mark.parametrize(
    ("page", "page_size", "expected_field"),
    [
        (0, 10, "page"),
        (-2, 10, "page"),
        (1, 0, "page_size"),
        (1, 501, "page_size"),
    ],
)
def test_list_records_invalid_pagination_raises_validation_error(
    page: int,
    page_size: int,
    expected_field: str,
) -> None:
    """Invalid page or page_size parameters raise ValidationError."""
    service = _make_service()

    with pytest.raises(ValidationError) as exc_info:
        service.list_records(RecordQuery(page=page, page_size=page_size))

    assert expected_field in exc_info.value.field_errors


def test_list_records_search_category_status_and_sorting() -> None:
    """list_records filters by search_text, category, status, and sorts results."""
    service = _make_service()
    service.create_record(
        CreateRecordRequest(
            code="ENG-01",
            title="Turbine Blade",
            category="Engineering",
            status="active",
        )
    )
    service.create_record(
        CreateRecordRequest(
            code="ENG-02",
            title="Turbine Valve",
            category="Engineering",
            status="draft",
        )
    )
    service.create_record(
        CreateRecordRequest(
            code="FIN-01",
            title="Turbine Budget",
            category="Finance",
            status="active",
        )
    )

    filtered = service.list_records(
        RecordQuery(
            search_text="turbine",
            category="Engineering",
            status="active",
        )
    )
    assert filtered.total_count == 1
    assert filtered.items[0].code == "ENG-01"

    desc_eng = service.list_records(
        RecordQuery(
            category="Engineering",
            sort_by="code",
            sort_descending=True,
        )
    )
    assert [item.code for item in desc_eng.items] == ["ENG-02", "ENG-01"]


def test_bulk_create_total_count_and_list_categories() -> None:
    """bulk_create_records, get_total_count, and list_categories behave consistently."""
    service = _make_service()
    assert service.bulk_create_records([]) == 0
    assert service.get_total_count() == 0
    assert service.list_categories() == []

    inserted = service.bulk_create_records(
        [
            CreateRecordRequest(code="BK-01", title="One", category="Quality"),
            CreateRecordRequest(code="BK-02", title="Two", category="Engineering"),
            CreateRecordRequest(code="BK-03", title="Three", category="Quality"),
        ]
    )
    assert inserted == 3
    assert service.get_total_count() == 3
    assert service.list_categories() == ["Engineering", "Quality"]

    with pytest.raises(ConflictError):
        service.bulk_create_records(
            [
                CreateRecordRequest(code="DUP-1", title="First", category="Ops"),
                CreateRecordRequest(code=" dup-1 ", title="Second", category="Ops"),
            ]
        )
    assert service.get_total_count() == 3
