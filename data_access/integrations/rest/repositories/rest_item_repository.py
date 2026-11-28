"""REST repository implementation conforming to RemoteItemGateway."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar
from urllib.parse import quote

from application.exceptions import ApplicationError, NetworkError, ValidationError
from application.interfaces.remote_gateway import RequestHandle
from data_access.integrations.rest.authentication import create_auth_strategy
from data_access.integrations.rest.client import QtRestClient
from data_access.integrations.rest.mappers import (
    dict_to_remote_item,
    remote_item_to_dict,
)
from domain.entities.remote_item import RemoteItem

T = TypeVar("T")


def _require_id(item_id: str | None) -> str:
    """Validate and normalize a non-empty remote item identifier."""
    cleaned = item_id.strip() if item_id is not None else ""
    if not cleaned:
        raise ValidationError(
            "Remote item ID is required.",
            {"id": "Item ID must not be empty."},
        )
    return cleaned


def _item_path(endpoint: str, item_id: str | None) -> str:
    """Build an item-specific endpoint path from a collection endpoint and ID."""
    cleaned_id = _require_id(item_id)
    encoded_id = quote(cleaned_id, safe="")
    cleaned_endpoint = endpoint.strip().rstrip("/")
    if not cleaned_endpoint:
        return encoded_id
    return f"{cleaned_endpoint}/{encoded_id}"


def _extract_item_list(payload: Any) -> list[RemoteItem]:
    """Parse a JSON list or enveloped items/data list into RemoteItem entities."""
    if payload is None:
        return []

    raw_items: Any = None
    if isinstance(payload, list):
        raw_items = payload
    elif isinstance(payload, dict):
        if isinstance(payload.get("items"), list):
            raw_items = payload["items"]
        elif isinstance(payload.get("data"), list):
            raw_items = payload["data"]

    if raw_items is None:
        raise NetworkError("Unexpected list response format from server.")

    items: list[RemoteItem] = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            raise NetworkError("Invalid item entry in list response from server.")
        items.append(dict_to_remote_item(entry))
    return items


def _extract_single_item(
    payload: Any,
    fallback: RemoteItem | None = None,
) -> RemoteItem:
    """Parse a single JSON object payload into a RemoteItem entity."""
    if payload is None and fallback is not None:
        return fallback
    if isinstance(payload, dict):
        return dict_to_remote_item(payload)
    raise NetworkError("Unexpected item response format from server.")


def _deliver_mapped(
    mapper: Callable[[Any], T],
    payload: Any,
    on_success: Callable[[T], None],
    on_error: Callable[[Exception], None],
) -> None:
    """Map a response payload and forward either the mapped value or an error."""
    try:
        result = mapper(payload)
    except ApplicationError as exc:
        on_error(exc)
    except Exception as exc:
        on_error(NetworkError(f"Failed to parse server response: {exc}"))
    else:
        on_success(result)


class RestItemRepository:
    """RemoteItemGateway implementation backed by QtRestClient."""

    def __init__(self, client: QtRestClient | None = None) -> None:
        self._client = client if client is not None else QtRestClient()

    @property
    def client(self) -> QtRestClient:
        """Return the underlying REST client instance."""
        return self._client

    def configure(
        self,
        base_url: str,
        timeout_ms: int,
        auth_type: str = "none",
        token: str | None = None,
    ) -> None:
        """Configure base URL, timeout, and authentication strategy on the client."""
        try:
            auth_strategy = create_auth_strategy(auth_type, token=token)
        except ValueError as exc:
            raise ValidationError(str(exc), {"auth": str(exc)}) from exc
        self._client.configure(base_url, timeout_ms, auth_strategy=auth_strategy)

    def list_items(
        self,
        endpoint: str,
        on_success: Callable[[list[RemoteItem]], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Fetch all remote items from the specified endpoint."""
        return self._client.get(
            endpoint,
            lambda payload: _deliver_mapped(
                _extract_item_list,
                payload,
                on_success,
                on_error,
            ),
            on_error,
        )

    def get_item(
        self,
        endpoint: str,
        item_id: str,
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Fetch a single remote item by identifier."""
        path = _item_path(endpoint, item_id)
        return self._client.get(
            path,
            lambda payload: _deliver_mapped(
                _extract_single_item,
                payload,
                on_success,
                on_error,
            ),
            on_error,
        )

    def create_item(
        self,
        endpoint: str,
        item: RemoteItem,
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Create a new item on the remote endpoint."""
        body = remote_item_to_dict(item, include_id=False)
        return self._client.post(
            endpoint,
            body,
            lambda payload: _deliver_mapped(
                lambda data: _extract_single_item(data, fallback=item),
                payload,
                on_success,
                on_error,
            ),
            on_error,
        )

    def update_item(
        self,
        endpoint: str,
        item: RemoteItem,
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Replace an existing item on the remote endpoint."""
        path = _item_path(endpoint, item.id)
        body = remote_item_to_dict(item, include_id=True)
        return self._client.put(
            path,
            body,
            lambda payload: _deliver_mapped(
                lambda data: _extract_single_item(data, fallback=item),
                payload,
                on_success,
                on_error,
            ),
            on_error,
        )

    def patch_item(
        self,
        endpoint: str,
        item_id: str,
        changes: dict[str, Any],
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Partially update an existing item on the remote endpoint."""
        path = _item_path(endpoint, item_id)
        fallback = dict_to_remote_item({"id": item_id.strip(), **changes})
        return self._client.patch(
            path,
            dict(changes),
            lambda payload: _deliver_mapped(
                lambda data: _extract_single_item(data, fallback=fallback),
                payload,
                on_success,
                on_error,
            ),
            on_error,
        )

    def delete_item(
        self,
        endpoint: str,
        item_id: str,
        on_success: Callable[[bool], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Delete an item by identifier on the remote endpoint."""
        path = _item_path(endpoint, item_id)
        return self._client.delete(
            path,
            lambda _payload: on_success(True),
            on_error,
        )

    def cancel_all(self) -> None:
        """Cancel all active in-flight requests."""
        self._client.cancel_all()
