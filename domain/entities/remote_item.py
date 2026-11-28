"""Remote item domain entity."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from domain.rules.record_rules import validate_remote_item


@dataclass(slots=True)
class RemoteItem:
    """Represents an item retrieved from or synchronized with a remote REST API."""

    id: str | None
    title: str
    body: str = ""
    category: str = "general"
    status: str = "active"
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.title = self.title.strip()
        self.category = self.category.strip()
        self.status = self.status.strip()

    def validate(self) -> None:
        """Validate this remote item's fields."""
        validate_remote_item(
            title=self.title,
            body=self.body,
            category=self.category,
            status=self.status,
        )
