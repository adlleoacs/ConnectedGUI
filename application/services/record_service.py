"""Application service for local data record CRUD and querying."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone

from application.dto.record_dto import (
    CreateRecordRequest,
    PagedResult,
    RecordDto,
    RecordQuery,
    UpdateRecordRequest,
)
from application.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
    translate_domain_error,
)
from application.interfaces.record_repository import RecordRepository
from domain.entities.data_record import DataRecord
from domain.exceptions.domain_errors import DomainError
from domain.rules.record_rules import normalize_tags
from domain.value_objects.record_status import RecordPriority, RecordStatus


def to_dto(record: DataRecord) -> RecordDto:
    """Convert a DataRecord domain entity into a read-only RecordDto."""
    return RecordDto(
        id=record.id if record.id is not None else 0,
        code=record.code,
        title=record.title,
        category=record.category,
        status=record.status.value,
        priority=int(record.priority.value),
        description=record.description,
        tags=record.tags,
        created_at=record.created_at.isoformat() if record.created_at is not None else "",
        updated_at=record.updated_at.isoformat() if record.updated_at is not None else "",
    )


def _parse_status_and_priority(
    raw_status: str,
    raw_priority: int,
) -> tuple[RecordStatus, RecordPriority]:
    """Parse raw status and priority inputs into domain enums."""
    field_errors: dict[str, str] = {}

    try:
        parsed_status = RecordStatus(raw_status.strip().lower())
    except (ValueError, AttributeError):
        valid = ", ".join(s.value for s in RecordStatus)
        field_errors["status"] = f"Status must be one of: {valid}."
        parsed_status = RecordStatus.ACTIVE

    if isinstance(raw_priority, bool):
        field_errors["priority"] = "Priority must be an integer between 1 and 4."
        parsed_priority = RecordPriority.MEDIUM
    else:
        try:
            parsed_priority = RecordPriority(raw_priority)
        except (ValueError, TypeError):
            field_errors["priority"] = "Priority must be an integer between 1 and 4."
            parsed_priority = RecordPriority.MEDIUM

    if field_errors:
        raise ValidationError("Record validation failed", field_errors)

    return parsed_status, parsed_priority


def _build_validated_record(
    *,
    record_id: int | None,
    code: str,
    title: str,
    category: str,
    status: str,
    priority: int,
    description: str,
    tags: tuple[str, ...],
    created_at: datetime,
    updated_at: datetime,
) -> DataRecord:
    """Construct and validate a DataRecord entity from raw request fields."""
    parsed_status, parsed_priority = _parse_status_and_priority(status, priority)

    try:
        normalized_tags = normalize_tags(tags)
        record = DataRecord(
            id=record_id,
            code=code,
            title=title,
            category=category,
            status=parsed_status,
            priority=parsed_priority,
            description=description,
            tags=normalized_tags,
            created_at=created_at,
            updated_at=updated_at,
        )
        record.validate()
    except DomainError as exc:
        raise translate_domain_error(exc) from exc

    return record


class RecordService:
    """Coordinates validation, conflict detection, and persistence for local records."""

    def __init__(self, repository: RecordRepository) -> None:
        self._repository = repository

    def get_record(self, record_id: int) -> RecordDto:
        """Retrieve a single record by id or raise NotFoundError."""
        record = self._repository.get_by_id(record_id)
        if record is None:
            raise NotFoundError(f"Record with id {record_id} was not found.")
        return to_dto(record)

    def list_records(self, query: RecordQuery | None = None) -> PagedResult[RecordDto]:
        """List records matching query criteria with validated pagination."""
        effective_query = query if query is not None else RecordQuery()

        field_errors: dict[str, str] = {}
        if effective_query.page < 1:
            field_errors["page"] = "Page number must be at least 1."
        if effective_query.page_size < 1 or effective_query.page_size > 500:
            field_errors["page_size"] = "Page size must be between 1 and 500."
        if field_errors:
            raise ValidationError("Invalid record query parameters", field_errors)

        records, total_count = self._repository.list_records(effective_query)
        return PagedResult(
            items=tuple(to_dto(record) for record in records),
            total_count=total_count,
            page=effective_query.page,
            page_size=effective_query.page_size,
        )

    def create_record(self, request: CreateRecordRequest) -> RecordDto:
        """Validate, check for duplicate code, and create a new record."""
        now = datetime.now(timezone.utc)
        record = _build_validated_record(
            record_id=None,
            code=request.code,
            title=request.title,
            category=request.category,
            status=request.status,
            priority=request.priority,
            description=request.description,
            tags=request.tags,
            created_at=now,
            updated_at=now,
        )

        if self._repository.get_by_code(record.code) is not None:
            raise ConflictError(f"A record with code '{record.code}' already exists.")

        try:
            created = self._repository.create(record)
        except DomainError as exc:
            raise translate_domain_error(exc) from exc
        return to_dto(created)

    def update_record(self, request: UpdateRecordRequest) -> RecordDto:
        """Validate, check code uniqueness, and update an existing record."""
        existing = self._repository.get_by_id(request.id)
        if existing is None:
            raise NotFoundError(f"Record with id {request.id} was not found.")

        now = datetime.now(timezone.utc)
        record = _build_validated_record(
            record_id=existing.id,
            code=request.code,
            title=request.title,
            category=request.category,
            status=request.status,
            priority=request.priority,
            description=request.description,
            tags=request.tags,
            created_at=existing.created_at or now,
            updated_at=now,
        )

        if record.code != existing.code:
            duplicate = self._repository.get_by_code(record.code)
            if duplicate is not None and duplicate.id != existing.id:
                raise ConflictError(
                    f"A record with code '{record.code}' already exists."
                )

        try:
            updated = self._repository.update(record)
        except DomainError as exc:
            raise translate_domain_error(exc) from exc
        return to_dto(updated)

    def delete_record(self, record_id: int) -> None:
        """Delete a record by id or raise NotFoundError if missing."""
        if not self._repository.delete(record_id):
            raise NotFoundError(f"Record with id {record_id} was not found.")

    def bulk_create_records(self, requests: Sequence[CreateRecordRequest]) -> int:
        """Validate and batch-insert multiple records, returning inserted count."""
        if not requests:
            return 0

        now = datetime.now(timezone.utc)
        records: list[DataRecord] = []
        seen_codes: set[str] = set()

        for request in requests:
            record = _build_validated_record(
                record_id=None,
                code=request.code,
                title=request.title,
                category=request.category,
                status=request.status,
                priority=request.priority,
                description=request.description,
                tags=request.tags,
                created_at=now,
                updated_at=now,
            )
            if record.code in seen_codes:
                raise ConflictError(
                    f"Duplicate code '{record.code}' found within bulk request."
                )
            seen_codes.add(record.code)
            records.append(record)

        try:
            return self._repository.bulk_create(records)
        except DomainError as exc:
            raise translate_domain_error(exc) from exc

    def get_total_count(self) -> int:
        """Return total number of stored local records."""
        return self._repository.count()

    def list_categories(self) -> list[str]:
        """Return sorted list of distinct local record categories."""
        return self._repository.list_categories()
