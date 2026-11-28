"""Domain value objects for record status, priority, and tags."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from domain.exceptions.domain_errors import DomainValidationError


class RecordStatus(str, Enum):
    """Lifecycle status of a local data record."""

    ACTIVE = "active"
    DRAFT = "draft"
    ARCHIVED = "archived"
    FLAGGED = "flagged"


class RecordPriority(int, Enum):
    """Priority level of a local data record."""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass(frozen=True, slots=True)
class TagSet:
    """Immutable, normalized collection of unique record tags."""

    tags: tuple[str, ...] = ()

    @classmethod
    def from_iterable(cls, raw_tags: Iterable[str]) -> TagSet:
        """Normalize, deduplicate, and validate tags from an iterable."""
        normalized: list[str] = []
        seen: set[str] = set()

        for raw_tag in raw_tags:
            cleaned = raw_tag.strip().lower()
            if not cleaned:
                raise DomainValidationError(
                    "Invalid tag value.",
                    {"tags": "Tags cannot be empty or whitespace-only."},
                )
            if len(cleaned) > 32:
                raise DomainValidationError(
                    "Invalid tag value.",
                    {"tags": "Each tag must be at most 32 characters."},
                )
            if cleaned not in seen:
                seen.add(cleaned)
                normalized.append(cleaned)

        if len(normalized) > 10:
            raise DomainValidationError(
                "Too many tags.",
                {"tags": "A maximum of 10 tags is allowed."},
            )

        return cls(tags=tuple(normalized))

    def as_tuple(self) -> tuple[str, ...]:
        """Return the tags as an immutable tuple."""
        return self.tags

    def to_comma_string(self) -> str:
        """Return the tags formatted as a comma-separated string."""
        return ", ".join(self.tags)
