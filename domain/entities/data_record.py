"""Local data record domain entity."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from domain.rules.record_rules import normalize_code, validate_data_record
from domain.value_objects.record_status import RecordPriority, RecordStatus


@dataclass(slots=True)
class DataRecord:
    """Represents a structured local data record managed by the application."""

    id: int | None
    code: str
    title: str
    category: str
    status: RecordStatus = RecordStatus.ACTIVE
    priority: RecordPriority = RecordPriority.MEDIUM
    description: str = ""
    tags: tuple[str, ...] = ()
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.code = normalize_code(self.code)
        self.title = self.title.strip()
        self.category = self.category.strip()
        if not isinstance(self.status, RecordStatus):
            self.status = RecordStatus(self.status)
        if not isinstance(self.priority, RecordPriority):
            self.priority = RecordPriority(self.priority)
        self.tags = tuple(self.tags)

    def validate(self) -> None:
        """Validate this record's fields and domain business invariants."""
        validate_data_record(
            code=self.code,
            title=self.title,
            category=self.category,
            status=self.status,
            priority=self.priority,
            description=self.description,
            tags=self.tags,
        )
