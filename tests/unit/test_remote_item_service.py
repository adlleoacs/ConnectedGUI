"""Unit tests for RemoteItemService using a local fake RemoteItemGateway."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from application.dto.record_dto import (
    CreateRemoteItemRequest,
    PatchRemoteItemRequest,
    RemoteItemDto,
    UpdateRemoteItemRequest,
)
from application.exceptions import (
    ApplicationError,
    NetworkError,
    NotFoundError,
    ValidationError,
)
from application.interfaces.remote_gateway import RemoteItemGateway, RequestHandle
from application.services.remote_item_service import RemoteItemService
from domain.entities.remote_item import RemoteItem
from domain.exceptions.domain_errors import EntityNotFoundError


class FakeRequestHandle(RequestHandle):
    """Fake in-flight request handle tracking cancellation state."""

    def __init__(self) -> None:
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class FakeRemoteGateway(RemoteItemGateway):
    """In-process fake implementation of RemoteItemGateway for unit testing."""

    def __init__(self) -> None:
        self.configured: tuple[str, int, str, str | None] | None = None
        self.calls: list[tuple[str, Any]] = []
        self.cancel_all_count = 0
        self.next_error: Exception | None = None
        self.list_response: list[RemoteItem] = []
        self.item_response: RemoteItem = RemoteItem(
            id="remote-1",
            title="Default Item",
            body="Body text",
            category="general",
            status="active",
            metadata={"source": "fake"},
        )
        self.delete_response: bool = True
        self.last_handle: FakeRequestHandle | None = None

    def _next_handle(self) -> FakeRequestHandle:
        handle = FakeRequestHandle()
        self.last_handle = handle
        return handle

    def configure(
        self,
        base_url: str,
        timeout_ms: int,
        auth_type: str = "none",
        token: str | None = None,
    ) -> None:
        self.configured = (base_url, timeout_ms, auth_type, token)

    def list_items(
        self,
        endpoint: str,
        on_success: Callable[[list[RemoteItem]], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        self.calls.append(("list_items", endpoint))
        handle = self._next_handle()
        if self.next_error is not None:
            on_error(self.next_error)
        else:
            on_success(list(self.list_response))
        return handle

    def get_item(
        self,
        endpoint: str,
        item_id: str,
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        self.calls.append(("get_item", (endpoint, item_id)))
        handle = self._next_handle()
        if self.next_error is not None:
            on_error(self.next_error)
        else:
            on_success(self.item_response)
        return handle

    def create_item(
        self,
        endpoint: str,
        item: RemoteItem,
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        self.calls.append(("create_item", (endpoint, item)))
        handle = self._next_handle()
        if self.next_error is not None:
            on_error(self.next_error)
        else:
            created = RemoteItem(
                id="created-42",
                title=item.title,
                body=item.body,
                category=item.category,
                status=item.status,
                metadata={"created": True},
            )
            on_success(created)
        return handle

    def update_item(
        self,
        endpoint: str,
        item: RemoteItem,
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        self.calls.append(("update_item", (endpoint, item)))
        handle = self._next_handle()
        if self.next_error is not None:
            on_error(self.next_error)
        else:
            on_success(item)
        return handle

    def patch_item(
        self,
        endpoint: str,
        item_id: str,
        changes: dict[str, Any],
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        self.calls.append(("patch_item", (endpoint, item_id, changes)))
        handle = self._next_handle()
        if self.next_error is not None:
            on_error(self.next_error)
        else:
            patched = RemoteItem(
                id=item_id,
                title=changes.get("title", self.item_response.title),
                body=changes.get("body", self.item_response.body),
                category=changes.get("category", self.item_response.category),
                status=changes.get("status", self.item_response.status),
            )
            on_success(patched)
        return handle

    def delete_item(
        self,
        endpoint: str,
        item_id: str,
        on_success: Callable[[bool], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        self.calls.append(("delete_item", (endpoint, item_id)))
        handle = self._next_handle()
        if self.next_error is not None:
            on_error(self.next_error)
        else:
            on_success(self.delete_response)
        return handle

    def cancel_all(self) -> None:
        self.cancel_all_count += 1


def _make_service() -> tuple[RemoteItemService, FakeRemoteGateway]:
    """Create a RemoteItemService paired with a fresh FakeRemoteGateway."""
    gateway = FakeRemoteGateway()
    service = RemoteItemService(gateway=gateway, default_endpoint="/items")
    return service, gateway


def test_configure_valid_and_invalid_settings() -> None:
    """configure validates URL/timeout and forwards normalized values to gateway."""
    service, gateway = _make_service()

    service.configure("  https://api.example.com/v1  ", 5000, auth_type="bearer", token="tok")
    assert service.base_url == "https://api.example.com/v1"
    assert service.timeout_ms == 5000
    assert gateway.configured == ("https://api.example.com/v1", 5000, "bearer", "tok")

    with pytest.raises(ValidationError) as url_exc:
        service.configure("   ", 5000)
    assert "base_url" in url_exc.value.field_errors

    with pytest.raises(ValidationError) as timeout_exc:
        service.configure("https://api.example.com", 0)
    assert "timeout_ms" in timeout_exc.value.field_errors

    with pytest.raises(ValidationError) as both_exc:
        service.configure("", -10)
    assert "base_url" in both_exc.value.field_errors
    assert "timeout_ms" in both_exc.value.field_errors


def test_list_and_get_item_success_and_dto_mapping() -> None:
    """list_items and get_item map domain entities to RemoteItemDto."""
    service, gateway = _make_service()
    gateway.list_response = [
        RemoteItem(id=None, title="Item One", body="B1", category="ops", status="active"),
        RemoteItem(
            id="2",
            title="Item Two",
            body="B2",
            category="eng",
            status="draft",
            metadata={"version": 2},
        ),
    ]

    listed: list[RemoteItemDto] = []
    errors: list[ApplicationError] = []
    service.list_items(listed.extend, errors.append)

    assert not errors
    assert gateway.calls[-1] == ("list_items", "/items")
    assert listed == [
        RemoteItemDto(id="", title="Item One", body="B1", category="ops", status="active"),
        RemoteItemDto(
            id="2",
            title="Item Two",
            body="B2",
            category="eng",
            status="draft",
            metadata={"version": 2},
        ),
    ]

    fetched: list[RemoteItemDto] = []
    service.get_item("  remote-1  ", fetched.append, errors.append, endpoint="/custom")
    assert gateway.calls[-1] == ("get_item", ("/custom", "remote-1"))
    assert fetched[0].id == "remote-1"
    assert fetched[0].metadata == {"source": "fake"}


def test_create_update_patch_and_delete_success_paths() -> None:
    """create_item, update_item, patch_item, and delete_item invoke gateway and map DTOs."""
    service, gateway = _make_service()
    errors: list[ApplicationError] = []

    created: list[RemoteItemDto] = []
    service.create_item(
        CreateRemoteItemRequest(
            title="  New Remote  ",
            body="Detailed body",
            category="  inventory  ",
            status="  active  ",
        ),
        created.append,
        errors.append,
    )
    assert not errors
    assert created[0].id == "created-42"
    assert created[0].title == "New Remote"
    assert created[0].category == "inventory"

    updated: list[RemoteItemDto] = []
    service.update_item(
        UpdateRemoteItemRequest(
            id="  created-42  ",
            title="Updated Remote",
            body="New body",
            category="finance",
            status="archived",
        ),
        updated.append,
        errors.append,
    )
    assert updated[0] == RemoteItemDto(
        id="created-42",
        title="Updated Remote",
        body="New body",
        category="finance",
        status="archived",
        metadata={},
    )

    patched: list[RemoteItemDto] = []
    service.patch_item(
        PatchRemoteItemRequest(id="created-42", title="  Patched Title  "),
        patched.append,
        errors.append,
    )
    assert gateway.calls[-1] == (
        "patch_item",
        ("/items", "created-42", {"title": "Patched Title"}),
    )
    assert patched[0].title == "Patched Title"

    deleted: list[bool] = []
    service.delete_item("  created-42  ", deleted.append, errors.append)
    assert gateway.calls[-1] == ("delete_item", ("/items", "created-42"))
    assert deleted == [True]


def test_invalid_dtos_raise_validation_error_before_gateway() -> None:
    """Invalid requests fail synchronously with ValidationError without calling gateway."""
    service, gateway = _make_service()
    errors: list[ApplicationError] = []

    with pytest.raises(ValidationError) as create_exc:
        service.create_item(
            CreateRemoteItemRequest(title="X"),
            lambda _dto: None,
            errors.append,
        )
    assert "title" in create_exc.value.field_errors

    with pytest.raises(ValidationError) as update_exc:
        service.update_item(
            UpdateRemoteItemRequest(id="   ", title="Valid Title"),
            lambda _dto: None,
            errors.append,
        )
    assert "id" in update_exc.value.field_errors

    with pytest.raises(ValidationError) as patch_empty_exc:
        service.patch_item(
            PatchRemoteItemRequest(id="id-1"),
            lambda _dto: None,
            errors.append,
        )
    assert "changes" in patch_empty_exc.value.field_errors

    with pytest.raises(ValidationError) as patch_short_exc:
        service.patch_item(
            PatchRemoteItemRequest(id="id-1", title="A"),
            lambda _dto: None,
            errors.append,
        )
    assert "title" in patch_short_exc.value.field_errors

    with pytest.raises(ValidationError) as get_exc:
        service.get_item("", lambda _dto: None, errors.append)
    assert "id" in get_exc.value.field_errors

    with pytest.raises(ValidationError) as del_exc:
        service.delete_item("  ", lambda _ok: None, errors.append)
    assert "id" in del_exc.value.field_errors

    assert gateway.calls == []
    assert errors == []


@pytest.mark.parametrize(
    ("gateway_exc", "expected_type"),
    [
        (NetworkError("Timed out", status_code=504, is_timeout=True), NetworkError),
        (NotFoundError("Remote item missing"), NotFoundError),
        (EntityNotFoundError("Missing entity"), NotFoundError),
        (RuntimeError("Unexpected socket failure"), NetworkError),
    ],
)
def test_gateway_errors_are_normalized_and_forwarded(
    gateway_exc: Exception,
    expected_type: type[ApplicationError],
) -> None:
    """Gateway errors pass through ApplicationErrors and wrap unexpected exceptions."""
    service, gateway = _make_service()
    gateway.next_error = gateway_exc
    received: list[ApplicationError] = []

    service.list_items(lambda _items: None, received.append)

    assert len(received) == 1
    assert isinstance(received[0], expected_type)
    if isinstance(gateway_exc, NetworkError):
        assert received[0] is gateway_exc
        assert received[0].is_timeout is True


def test_cancel_all_and_request_handle_cancel() -> None:
    """cancel_all delegates to gateway and returned handles support cancellation."""
    service, gateway = _make_service()

    handle = service.list_items(lambda _items: None, lambda _err: None)
    handle.cancel()
    assert gateway.last_handle is not None
    assert gateway.last_handle.cancelled is True

    service.cancel_all()
    assert gateway.cancel_all_count == 1
