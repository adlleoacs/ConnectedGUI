"""Unit tests for domain entities, value objects, and validation rules."""

from __future__ import annotations

import pytest

from domain.entities.data_record import DataRecord
from domain.entities.remote_item import RemoteItem
from domain.exceptions.domain_errors import (
    BusinessRuleViolationError,
    DomainValidationError,
)
from domain.rules.record_rules import CODE_PATTERN, normalize_tags
from domain.value_objects.record_status import RecordPriority, RecordStatus, TagSet


def _make_record(**overrides: object) -> DataRecord:
    """Create a valid DataRecord with optional field overrides."""
    defaults: dict[str, object] = {
        "id": None,
        "code": "REC-001",
        "title": "Sample Record",
        "category": "Operations",
        "status": RecordStatus.ACTIVE,
        "priority": RecordPriority.MEDIUM,
        "description": "Valid description",
        "tags": ("baseline", "verified"),
    }
    defaults.update(overrides)
    return DataRecord(**defaults)  # type: ignore[arg-type]


def _make_remote_item(**overrides: object) -> RemoteItem:
    """Create a valid RemoteItem with optional field overrides."""
    defaults: dict[str, object] = {
        "id": "item-1",
        "title": "Remote Item",
        "body": "Remote item body",
        "category": "general",
        "status": "active",
    }
    defaults.update(overrides)
    return RemoteItem(**defaults)  # type: ignore[arg-type]


def test_data_record_normalization_and_coercion() -> None:
    """DataRecord normalizes code, strips title/category, and coerces enums."""
    record = DataRecord(
        id=1,
        code="  ab_12-xy  ",
        title="  Sensor Calibration  ",
        category="  Engineering  ",
        status="flagged",  # type: ignore[arg-type]
        priority=3,  # type: ignore[arg-type]
        tags=["core", "audit"],  # type: ignore[arg-type]
    )

    assert record.code == "AB_12-XY"
    assert record.title == "Sensor Calibration"
    assert record.category == "Engineering"
    assert record.status is RecordStatus.FLAGGED
    assert record.priority is RecordPriority.HIGH
    assert record.tags == ("core", "audit")
    record.validate()


@pytest.mark.parametrize(
    "valid_code",
    ["A1", "REC_01-X", "9Z", "A" * 32],
)
def test_data_record_valid_codes_match_pattern(valid_code: str) -> None:
    """Valid codes matching CODE_PATTERN pass validation."""
    record = _make_record(code=valid_code)
    assert CODE_PATTERN.match(record.code) is not None
    record.validate()


@pytest.mark.parametrize(
    "invalid_code",
    ["", "   ", "A", "A" * 33, "-REC01", "_REC01", "REC 01", "REC@01"],
)
def test_data_record_invalid_codes_raise_validation_error(invalid_code: str) -> None:
    """Codes violating CODE_PATTERN raise DomainValidationError with code error."""
    record = _make_record(code=invalid_code)
    with pytest.raises(DomainValidationError) as exc_info:
        record.validate()
    assert "code" in exc_info.value.field_errors


@pytest.mark.parametrize("bad_title", ["", " ", "A", "  X  ", "T" * 121])
def test_data_record_invalid_title_length(bad_title: str) -> None:
    """Titles outside 2..120 characters after stripping fail validation."""
    record = _make_record(title=bad_title)
    with pytest.raises(DomainValidationError) as exc_info:
        record.validate()
    assert "title" in exc_info.value.field_errors


@pytest.mark.parametrize("good_title", ["AB", "T" * 120])
def test_data_record_boundary_title_length(good_title: str) -> None:
    """Boundary title lengths of 2 and 120 characters are accepted."""
    _make_record(title=good_title).validate()


@pytest.mark.parametrize("bad_category", ["", "   ", "C" * 61])
def test_data_record_invalid_category_length(bad_category: str) -> None:
    """Categories outside 1..60 characters after stripping fail validation."""
    record = _make_record(category=bad_category)
    with pytest.raises(DomainValidationError) as exc_info:
        record.validate()
    assert "category" in exc_info.value.field_errors


@pytest.mark.parametrize("good_category", ["X", "C" * 60])
def test_data_record_boundary_category_length(good_category: str) -> None:
    """Boundary category lengths of 1 and 60 characters are accepted."""
    _make_record(category=good_category).validate()


def test_data_record_description_max_length() -> None:
    """Descriptions up to 2000 characters pass; 2001 characters fail."""
    _make_record(description="D" * 2000).validate()

    record = _make_record(description="D" * 2001)
    with pytest.raises(DomainValidationError) as exc_info:
        record.validate()
    assert "description" in exc_info.value.field_errors


def test_tag_set_deduplication_normalization_and_formatting() -> None:
    """TagSet strips, lowercases, deduplicates preserving order, and formats CSV."""
    raw = [" Alpha ", "alpha", "BETA", "Gamma", "beta", " alpha "]
    tag_set = TagSet.from_iterable(raw)

    assert tag_set.as_tuple() == ("alpha", "beta", "gamma")
    assert tag_set.to_comma_string() == "alpha, beta, gamma"


def test_tag_set_allows_ten_unique_tags_even_with_duplicates() -> None:
    """TagSet checks the max-10 limit after deduplicating repeated tags."""
    raw = [f"tag-{i}" for i in range(10)] + ["TAG-0", "tag-1"]
    tag_set = TagSet.from_iterable(raw)
    assert len(tag_set.as_tuple()) == 10


def test_tag_set_rejects_empty_overlong_and_too_many_tags() -> None:
    """TagSet rejects empty tags, tags over 32 chars, and more than 10 tags."""
    with pytest.raises(DomainValidationError) as empty_exc:
        TagSet.from_iterable(["valid", "   "])
    assert "tags" in empty_exc.value.field_errors

    with pytest.raises(DomainValidationError) as long_exc:
        TagSet.from_iterable(["x" * 33])
    assert "tags" in long_exc.value.field_errors

    with pytest.raises(DomainValidationError) as count_exc:
        TagSet.from_iterable([f"t{i}" for i in range(11)])
    assert "tags" in count_exc.value.field_errors


def test_normalize_tags_accepts_comma_string_and_iterable() -> None:
    """normalize_tags handles both comma-separated strings and iterables."""
    assert normalize_tags(" One, two , , ONE , three ") == ("one", "two", "three")
    assert normalize_tags([" Alpha ", "ALPHA", "Beta"]) == ("alpha", "beta")


@pytest.mark.parametrize(
    "bad_tags",
    [
        tuple(f"tag{i}" for i in range(11)),
        ("valid", ""),
        ("x" * 33,),
        ("bad,tag",),
    ],
)
def test_data_record_rejects_invalid_tags(bad_tags: tuple[str, ...]) -> None:
    """DataRecord.validate rejects invalid tag counts, lengths, blanks, or commas."""
    record = _make_record(tags=bad_tags)
    with pytest.raises(DomainValidationError) as exc_info:
        record.validate()
    assert "tags" in exc_info.value.field_errors


def test_archived_critical_business_invariant() -> None:
    """ARCHIVED status combined with CRITICAL priority violates business rules."""
    record = _make_record(
        status=RecordStatus.ARCHIVED,
        priority=RecordPriority.CRITICAL,
    )
    with pytest.raises(BusinessRuleViolationError):
        record.validate()

    # Non-critical archived and critical active remain valid.
    _make_record(status=RecordStatus.ARCHIVED, priority=RecordPriority.HIGH).validate()
    _make_record(status=RecordStatus.ACTIVE, priority=RecordPriority.CRITICAL).validate()


def test_field_errors_reported_before_business_invariant() -> None:
    """Field validation errors take precedence over cross-field business rules."""
    record = _make_record(
        title="X",
        status=RecordStatus.ARCHIVED,
        priority=RecordPriority.CRITICAL,
    )
    with pytest.raises(DomainValidationError) as exc_info:
        record.validate()
    assert "title" in exc_info.value.field_errors


def test_remote_item_normalization_and_valid_boundaries() -> None:
    """RemoteItem strips title/category/status and accepts boundary lengths."""
    item = RemoteItem(
        id=None,
        title="  Remote Sync Item  ",
        body="B" * 5000,
        category="  general  ",
        status="  active  ",
    )
    assert item.title == "Remote Sync Item"
    assert item.category == "general"
    assert item.status == "active"
    item.validate()

    RemoteItem(id="1", title="AB", body="", category="C", status="S").validate()
    RemoteItem(
        id="2",
        title="T" * 150,
        body="ok",
        category="C" * 60,
        status="S" * 32,
    ).validate()


@pytest.mark.parametrize(
    ("overrides", "expected_field"),
    [
        ({"title": "A"}, "title"),
        ({"title": "T" * 151}, "title"),
        ({"body": "B" * 5001}, "body"),
        ({"category": "   "}, "category"),
        ({"category": "C" * 61}, "category"),
        ({"status": ""}, "status"),
        ({"status": "S" * 33}, "status"),
    ],
)
def test_remote_item_validation_errors(
    overrides: dict[str, object],
    expected_field: str,
) -> None:
    """RemoteItem.validate rejects invalid title, body, category, and status."""
    item = _make_remote_item(**overrides)
    with pytest.raises(DomainValidationError) as exc_info:
        item.validate()
    assert expected_field in exc_info.value.field_errors
