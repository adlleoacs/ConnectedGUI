"""Validation and normalization rules for domain entities."""

from __future__ import annotations

from collections.abc import Iterable
import re

from domain.exceptions.domain_errors import (
    BusinessRuleViolationError,
    DomainValidationError,
)
from domain.value_objects.record_status import (
    MAX_TAG_LENGTH,
    MAX_TAGS,
    RecordPriority,
    RecordStatus,
    TagSet,
)

CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,31}$")

MIN_TITLE_LENGTH = 2
MAX_TITLE_LENGTH = 120
MIN_CATEGORY_LENGTH = 1
MAX_CATEGORY_LENGTH = 60
MAX_DESCRIPTION_LENGTH = 2000
MAX_REMOTE_TITLE_LENGTH = 150
MAX_REMOTE_BODY_LENGTH = 5000
MAX_REMOTE_STATUS_LENGTH = 32


def normalize_code(code: str) -> str:
    """Normalize a record code by trimming whitespace and uppercasing."""
    return code.strip().upper()


def normalize_tags(raw_tags: Iterable[str] | str) -> tuple[str, ...]:
    """Normalize tags from a comma-separated string or an iterable of strings."""
    if isinstance(raw_tags, str):
        parts = [part for part in raw_tags.split(",") if part.strip()]
        return TagSet.from_iterable(parts).as_tuple()
    return TagSet.from_iterable(raw_tags).as_tuple()


def _validate_length_range(
    value: str,
    *,
    field: str,
    label: str,
    min_len: int,
    max_len: int,
    field_errors: dict[str, str],
) -> None:
    """Record a field error if stripped value length is outside [min_len, max_len]."""
    length = len(value.strip())
    if length < min_len or length > max_len:
        field_errors[field] = (
            f"{label} must be between {min_len} and {max_len} characters."
        )


def validate_data_record(
    *,
    code: str,
    title: str,
    category: str,
    status: RecordStatus,
    priority: RecordPriority,
    description: str,
    tags: tuple[str, ...],
) -> None:
    """Validate all fields and business invariants for a local data record."""
    field_errors: dict[str, str] = {}

    normalized_code = normalize_code(code)
    if not CODE_PATTERN.match(normalized_code):
        field_errors["code"] = (
            "Code must be 2 to 32 characters (A-Z, 0-9, '_', '-') "
            "and start with a letter or digit."
        )

    _validate_length_range(
        title,
        field="title",
        label="Title",
        min_len=MIN_TITLE_LENGTH,
        max_len=MAX_TITLE_LENGTH,
        field_errors=field_errors,
    )
    _validate_length_range(
        category,
        field="category",
        label="Category",
        min_len=MIN_CATEGORY_LENGTH,
        max_len=MAX_CATEGORY_LENGTH,
        field_errors=field_errors,
    )

    if len(description) > MAX_DESCRIPTION_LENGTH:
        field_errors["description"] = (
            f"Description must be at most {MAX_DESCRIPTION_LENGTH} characters."
        )

    if len(tags) > MAX_TAGS:
        field_errors["tags"] = f"A maximum of {MAX_TAGS} tags is allowed."
    else:
        for tag in tags:
            if not tag.strip() or len(tag) > MAX_TAG_LENGTH:
                field_errors["tags"] = (
                    f"Each tag must be between 1 and {MAX_TAG_LENGTH} characters."
                )
                break
            if "," in tag:
                field_errors["tags"] = "Tags cannot contain commas."
                break

    if field_errors:
        raise DomainValidationError("Data record validation failed", field_errors)

    if status == RecordStatus.ARCHIVED and priority == RecordPriority.CRITICAL:
        raise BusinessRuleViolationError(
            "Archived records cannot have CRITICAL priority."
        )


def validate_remote_item(
    *,
    title: str,
    body: str,
    category: str,
    status: str,
) -> None:
    """Validate all fields for a remote API item."""
    field_errors: dict[str, str] = {}

    _validate_length_range(
        title,
        field="title",
        label="Title",
        min_len=MIN_TITLE_LENGTH,
        max_len=MAX_REMOTE_TITLE_LENGTH,
        field_errors=field_errors,
    )

    if len(body) > MAX_REMOTE_BODY_LENGTH:
        field_errors["body"] = (
            f"Body must be at most {MAX_REMOTE_BODY_LENGTH} characters."
        )

    _validate_length_range(
        category,
        field="category",
        label="Category",
        min_len=MIN_CATEGORY_LENGTH,
        max_len=MAX_CATEGORY_LENGTH,
        field_errors=field_errors,
    )
    _validate_length_range(
        status,
        field="status",
        label="Status",
        min_len=1,
        max_len=MAX_REMOTE_STATUS_LENGTH,
        field_errors=field_errors,
    )

    if field_errors:
        raise DomainValidationError("Remote item validation failed", field_errors)
