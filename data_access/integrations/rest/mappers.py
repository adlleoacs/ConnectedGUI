"""Mappers converting between REST JSON payloads and RemoteItem domain entities."""

from __future__ import annotations

from typing import Any

from domain.entities.remote_item import RemoteItem

_CORE_KEYS = frozenset({"id", "title", "body", "category", "status"})


def dict_to_remote_item(data: dict[str, Any]) -> RemoteItem:
    """Convert a JSON dictionary payload into a RemoteItem domain entity."""
    raw_id = data.get("id")
    item_id = str(raw_id) if raw_id is not None else None

    raw_title = data.get("title")
    title = str(raw_title) if raw_title is not None else ""

    consumed_keys = set(_CORE_KEYS)
    if "body" in data and data["body"] is not None:
        body = str(data["body"])
    elif "description" in data and data["description"] is not None:
        body = str(data["description"])
        consumed_keys.add("description")
    else:
        body = ""

    raw_category = data.get("category")
    category = str(raw_category).strip() if raw_category is not None else "general"
    if not category:
        category = "general"

    raw_status = data.get("status")
    status = str(raw_status).strip() if raw_status is not None else "active"
    if not status:
        status = "active"

    metadata = {key: value for key, value in data.items() if key not in consumed_keys}

    return RemoteItem(
        id=item_id,
        title=title,
        body=body,
        category=category,
        status=status,
        metadata=metadata,
    )


def remote_item_to_dict(
    item: RemoteItem,
    include_id: bool = False,
) -> dict[str, Any]:
    """Serialize a RemoteItem domain entity into a JSON-compatible dictionary."""
    payload: dict[str, Any] = {
        "title": item.title,
        "body": item.body,
        "category": item.category,
        "status": item.status,
    }
    if include_id and item.id is not None:
        payload["id"] = item.id

    for key, value in item.metadata.items():
        if key not in payload and key != "id":
            payload[key] = value

    return payload
