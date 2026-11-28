"""Unit tests for DataSyncWorkflow sample generation and JSON export."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from application.dto.record_dto import RecordQuery
from application.exceptions import ValidationError
from application.interfaces.record_repository import RecordRepository
from application.services.record_service import RecordService
from application.workflows.data_sync_workflow import DataSyncWorkflow
from domain.entities.data_record import DataRecord


class InMemoryWorkflowRepository(RecordRepository):
    """Minimal in-memory RecordRepository for workflow unit tests."""

    def __init__(self) -> None:
        self._records: dict[int, DataRecord] = {}
        self._next_id = 1
        self.bulk_chunk_sizes: list[int] = []

    def get_by_id(self, record_id: int) -> DataRecord | None:
        record = self._records.get(record_id)
        return replace(record) if record is not None else None

    def get_by_code(self, code: str) -> DataRecord | None:
        for record in self._records.values():
            if record.code == code:
                return replace(record)
        return None

    def list_records(self, query: RecordQuery) -> tuple[list[DataRecord], int]:
        items = sorted(
            self._records.values(),
            key=lambda record: record.id if record.id is not None else 0,
        )
        total = len(items)
        offset = (query.page - 1) * query.page_size
        page_items = [replace(item) for item in items[offset : offset + query.page_size]]
        return page_items, total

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
        self.bulk_chunk_sizes.append(len(records))
        for record in records:
            self.create(record)
        return len(records)

    def count(self) -> int:
        return len(self._records)

    def list_categories(self) -> list[str]:
        return sorted({record.category for record in self._records.values()})


def _make_workflow() -> tuple[DataSyncWorkflow, RecordService, InMemoryWorkflowRepository]:
    """Build a DataSyncWorkflow wired to an in-memory repository."""
    repo = InMemoryWorkflowRepository()
    service = RecordService(repo)
    workflow = DataSyncWorkflow(service)
    return workflow, service, repo


def test_generate_sample_records_chunks_progress_and_invariants() -> None:
    """generate_sample_records inserts in chunks, reports progress, and obeys invariants."""
    workflow, service, repo = _make_workflow()
    progress_updates: list[tuple[int, int, str]] = []

    inserted = workflow.generate_sample_records(
        count=40,
        chunk_size=15,
        on_progress=lambda cur, tot, msg: progress_updates.append((cur, tot, msg)),
    )

    assert inserted == 40
    assert service.get_total_count() == 40
    assert repo.bulk_chunk_sizes == [15, 15, 10]
    assert progress_updates == [
        (15, 40, "Generated 15 of 40 sample records"),
        (30, 40, "Generated 30 of 40 sample records"),
        (40, 40, "Generated 40 of 40 sample records"),
    ]

    all_records = service.list_records(RecordQuery(page=1, page_size=100)).items
    assert len(all_records) == 40
    assert len({dto.code for dto in all_records}) == 40
    for dto in all_records:
        assert not (dto.status == "archived" and dto.priority == 4)


def test_generate_sample_records_zero_count_returns_zero() -> None:
    """count=0 performs no insertions and invokes no progress callbacks."""
    workflow, service, repo = _make_workflow()
    progress_updates: list[tuple[int, int, str]] = []

    inserted = workflow.generate_sample_records(
        count=0,
        chunk_size=10,
        on_progress=lambda cur, tot, msg: progress_updates.append((cur, tot, msg)),
    )

    assert inserted == 0
    assert service.get_total_count() == 0
    assert repo.bulk_chunk_sizes == []
    assert progress_updates == []


def test_generate_sample_records_cancellation_mid_run() -> None:
    """Cancellation stops chunk generation cleanly after completed chunks."""
    workflow, service, repo = _make_workflow()
    checks = 0

    def is_cancelled() -> bool:
        nonlocal checks
        checks += 1
        return checks >= 3

    inserted = workflow.generate_sample_records(
        count=25,
        chunk_size=5,
        is_cancelled=is_cancelled,
    )

    assert inserted == 10
    assert service.get_total_count() == 10
    assert repo.bulk_chunk_sizes == [5, 5]


@pytest.mark.parametrize(
    ("count", "chunk_size", "expected_field"),
    [
        (-1, 10, "count"),
        (10, 0, "chunk_size"),
        (10, -5, "chunk_size"),
    ],
)
def test_generate_sample_records_invalid_params_raise_validation_error(
    count: int,
    chunk_size: int,
    expected_field: str,
) -> None:
    """Negative count or non-positive chunk_size raises ValidationError."""
    workflow, _service, _repo = _make_workflow()

    with pytest.raises(ValidationError) as exc_info:
        workflow.generate_sample_records(count=count, chunk_size=chunk_size)

    assert expected_field in exc_info.value.field_errors


def test_export_records_to_json_writes_valid_json_and_reports_progress(
    tmp_path: Path,
) -> None:
    """export_records_to_json streams all pages into a valid JSON array file."""
    workflow, service, _repo = _make_workflow()
    workflow.generate_sample_records(count=7, chunk_size=7)

    output_path = tmp_path / "exports" / "records.json"
    progress_updates: list[tuple[int, int, str]] = []

    exported = workflow.export_records_to_json(
        output_path=output_path,
        page_size=3,
        on_progress=lambda cur, tot, msg: progress_updates.append((cur, tot, msg)),
    )

    assert exported == 7
    assert output_path.is_file()
    assert not output_path.with_name("records.json.tmp").exists()
    assert progress_updates == [
        (3, 7, "Exported 3 of 7 records"),
        (6, 7, "Exported 6 of 7 records"),
        (7, 7, "Exported 7 of 7 records"),
    ]

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert isinstance(payload, list)
    assert len(payload) == 7
    expected_codes = [
        dto.code for dto in service.list_records(RecordQuery(page=1, page_size=50)).items
    ]
    assert [entry["code"] for entry in payload] == expected_codes


def test_export_records_to_json_empty_repository(tmp_path: Path) -> None:
    """Exporting zero records produces an empty JSON array."""
    workflow, _service, _repo = _make_workflow()
    output_path = tmp_path / "empty.json"

    exported = workflow.export_records_to_json(output_path=output_path, page_size=10)

    assert exported == 0
    assert json.loads(output_path.read_text(encoding="utf-8")) == []


def test_export_records_to_json_cancellation_leaves_no_corrupted_file(
    tmp_path: Path,
) -> None:
    """Cancelling export mid-run preserves existing files and cleans up temp files."""
    workflow, _service, _repo = _make_workflow()
    workflow.generate_sample_records(count=10, chunk_size=10)

    new_target = tmp_path / "cancelled_new.json"
    checks = 0

    def cancel_after_first_page() -> bool:
        nonlocal checks
        checks += 1
        return checks >= 2

    exported = workflow.export_records_to_json(
        output_path=new_target,
        page_size=4,
        is_cancelled=cancel_after_first_page,
    )

    assert exported == 4
    assert not new_target.exists()
    assert not new_target.with_name("cancelled_new.json.tmp").exists()

    existing_target = tmp_path / "existing.json"
    existing_target.write_text('[{"original": true}]', encoding="utf-8")
    checks_existing = 0

    def cancel_existing_after_first_page() -> bool:
        nonlocal checks_existing
        checks_existing += 1
        return checks_existing >= 2

    workflow.export_records_to_json(
        output_path=existing_target,
        page_size=4,
        is_cancelled=cancel_existing_after_first_page,
    )

    assert json.loads(existing_target.read_text(encoding="utf-8")) == [{"original": True}]
    assert not existing_target.with_name("existing.json.tmp").exists()


@pytest.mark.parametrize("bad_page_size", [0, 501])
def test_export_records_to_json_invalid_page_size(
    tmp_path: Path,
    bad_page_size: int,
) -> None:
    """Invalid page_size values raise ValidationError before creating output files."""
    workflow, _service, _repo = _make_workflow()
    output_path = tmp_path / "should_not_exist.json"

    with pytest.raises(ValidationError) as exc_info:
        workflow.export_records_to_json(output_path=output_path, page_size=bad_page_size)

    assert "page_size" in exc_info.value.field_errors
    assert not output_path.exists()
