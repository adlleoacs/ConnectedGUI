"""Data transfer objects for local records and remote items."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

from application.exceptions import ApplicationError

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class RecordDto:
    """Read-only projection of a local data record."""

    id: int
    code: str
    title: str
    category: str
    status: str
    priority: int
    description: str
    tags: tuple[str, ...]
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class CreateRecordRequest:
    """Input payload for creating a new local data record."""

    code: str
    title: str
    category: str
    status: str = "active"
    priority: int = 2
    description: str = ""
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class UpdateRecordRequest:
    """Input payload for updating an existing local data record."""

    id: int
    code: str
    title: str
    category: str
    status: str = "active"
    priority: int = 2
    description: str = ""
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RecordQuery:
    """Filter, sort, and pagination criteria for querying local records."""

    search_text: str = ""
    category: str | None = None
    status: str | None = None
    sort_by: str = "id"
    sort_descending: bool = False
    page: int = 1
    page_size: int = 50


@dataclass(frozen=True, slots=True)
class PagedResult(Generic[T]):
    """Paginated collection of items returned by query use cases."""

    items: tuple[T, ...]
    total_count: int
    page: int
    page_size: int

    @property
    def total_pages(self) -> int:
        """Compute total number of pages available."""
        if self.page_size <= 0:
            return 1
        return max(1, math.ceil(self.total_count / self.page_size))


@dataclass(frozen=True, slots=True)
class RemoteItemDto:
    """Read-only projection of an item retrieved from a remote API."""

    id: str
    title: str
    body: str
    category: str
    status: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CreateRemoteItemRequest:
    """Input payload for creating a remote item."""

    title: str
    body: str = ""
    category: str = "general"
    status: str = "active"


@dataclass(frozen=True, slots=True)
class UpdateRemoteItemRequest:
    """Input payload for full replacement of a remote item."""

    id: str
    title: str
    body: str = ""
    category: str = "general"
    status: str = "active"


@dataclass(frozen=True, slots=True)
class PatchRemoteItemRequest:
    """Input payload for partially updating a remote item."""

    id: str
    title: str | None = None
    body: str | None = None
    category: str | None = None
    status: str | None = None


@dataclass(frozen=True, slots=True)
class OperationResult(Generic[T]):
    """Standardized outcome wrapper for application operations."""

    success: bool
    data: T | None = None
    error: ApplicationError | None = None
    message: str = ""

    @classmethod
    def ok(cls, data: T | None = None, message: str = "") -> OperationResult[T]:
        """Construct a successful operation result."""
        return cls(success=True, data=data, error=None, message=message)

    @classmethod
    def fail(cls, error: ApplicationError, message: str = "") -> OperationResult[T]:
        """Construct a failed operation result."""
        return cls(
            success=False,
            data=None,
            error=error,
            message=message or str(error),
        )
