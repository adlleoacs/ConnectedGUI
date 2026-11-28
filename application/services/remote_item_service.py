"""Application service for asynchronous remote item REST operations."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from application.dto.record_dto import (
    CreateRemoteItemRequest,
    PatchRemoteItemRequest,
    RemoteItemDto,
    UpdateRemoteItemRequest,
)
from application.exceptions import (
    ApplicationError,
    NetworkError,
    ValidationError,
    translate_domain_error,
)
from application.interfaces.remote_gateway import RemoteItemGateway, RequestHandle
from domain.entities.remote_item import RemoteItem
from domain.exceptions.domain_errors import DomainError
from domain.rules.record_rules import validate_remote_item


def _to_dto(item: RemoteItem) -> RemoteItemDto:
    """Convert a RemoteItem domain entity into a RemoteItemDto."""
    return RemoteItemDto(
        id=item.id if item.id is not None else "",
        title=item.title,
        body=item.body,
        category=item.category,
        status=item.status,
        metadata=dict(item.metadata),
    )


def _wrap_error(exc: Exception) -> ApplicationError:
    """Normalize gateway exceptions into ApplicationError instances."""
    if isinstance(exc, ApplicationError):
        return exc
    if isinstance(exc, DomainError):
        return translate_domain_error(exc)
    return NetworkError(str(exc))


def _require_item_id(item_id: str) -> str:
    """Validate that a remote item identifier is non-empty."""
    cleaned = item_id.strip()
    if not cleaned:
        raise ValidationError(
            "Remote item ID is required.",
            {"id": "Item ID must not be empty."},
        )
    return cleaned


class RemoteItemService:
    """Orchestrates validation and async REST gateway calls for remote items."""

    def __init__(
        self,
        gateway: RemoteItemGateway,
        default_endpoint: str = "/items",
        base_url: str = "",
        timeout_ms: int = 10000,
    ) -> None:
        self._gateway = gateway
        self._default_endpoint = default_endpoint
        self._base_url = base_url
        self._timeout_ms = timeout_ms

    @property
    def default_endpoint(self) -> str:
        """Return the configured default endpoint path."""
        return self._default_endpoint

    @property
    def base_url(self) -> str:
        """Return the configured base URL."""
        return self._base_url

    @property
    def timeout_ms(self) -> int:
        """Return the configured request timeout in milliseconds."""
        return self._timeout_ms

    def configure(
        self,
        base_url: str,
        timeout_ms: int,
        auth_type: str = "none",
        token: str | None = None,
    ) -> None:
        """Validate connection settings and configure the underlying gateway."""
        cleaned_url = base_url.strip()
        field_errors: dict[str, str] = {}
        if not cleaned_url:
            field_errors["base_url"] = "Base URL must not be empty."
        if timeout_ms <= 0:
            field_errors["timeout_ms"] = "Timeout must be greater than zero."
        if field_errors:
            raise ValidationError("Invalid remote service configuration", field_errors)

        self._base_url = cleaned_url
        self._timeout_ms = timeout_ms
        self._gateway.configure(
            cleaned_url,
            timeout_ms,
            auth_type=auth_type,
            token=token,
        )

    def cancel_all(self) -> None:
        """Cancel all active remote requests."""
        self._gateway.cancel_all()

    def _resolve_endpoint(self, endpoint: str | None) -> str:
        """Resolve an optional endpoint override against the default endpoint."""
        if endpoint is None:
            return self._default_endpoint
        cleaned = endpoint.strip()
        return cleaned if cleaned else self._default_endpoint

    def list_items(
        self,
        on_success: Callable[[list[RemoteItemDto]], None],
        on_error: Callable[[ApplicationError], None],
        endpoint: str | None = None,
    ) -> RequestHandle:
        """Asynchronously retrieve a list of remote items."""
        return self._gateway.list_items(
            self._resolve_endpoint(endpoint),
            lambda items: on_success([_to_dto(item) for item in items]),
            lambda exc: on_error(_wrap_error(exc)),
        )

    def get_item(
        self,
        item_id: str,
        on_success: Callable[[RemoteItemDto], None],
        on_error: Callable[[ApplicationError], None],
        endpoint: str | None = None,
    ) -> RequestHandle:
        """Asynchronously retrieve a single remote item by ID."""
        cleaned_id = _require_item_id(item_id)
        return self._gateway.get_item(
            self._resolve_endpoint(endpoint),
            cleaned_id,
            lambda item: on_success(_to_dto(item)),
            lambda exc: on_error(_wrap_error(exc)),
        )

    def create_item(
        self,
        request: CreateRemoteItemRequest,
        on_success: Callable[[RemoteItemDto], None],
        on_error: Callable[[ApplicationError], None],
        endpoint: str | None = None,
    ) -> RequestHandle:
        """Validate input synchronously and asynchronously create a remote item."""
        try:
            item = RemoteItem(
                id=None,
                title=request.title,
                body=request.body,
                category=request.category,
                status=request.status,
            )
            item.validate()
        except DomainError as exc:
            raise translate_domain_error(exc) from exc

        return self._gateway.create_item(
            self._resolve_endpoint(endpoint),
            item,
            lambda created: on_success(_to_dto(created)),
            lambda exc: on_error(_wrap_error(exc)),
        )

    def update_item(
        self,
        request: UpdateRemoteItemRequest,
        on_success: Callable[[RemoteItemDto], None],
        on_error: Callable[[ApplicationError], None],
        endpoint: str | None = None,
    ) -> RequestHandle:
        """Validate input synchronously and asynchronously replace a remote item."""
        cleaned_id = _require_item_id(request.id)
        try:
            item = RemoteItem(
                id=cleaned_id,
                title=request.title,
                body=request.body,
                category=request.category,
                status=request.status,
            )
            item.validate()
        except DomainError as exc:
            raise translate_domain_error(exc) from exc

        return self._gateway.update_item(
            self._resolve_endpoint(endpoint),
            item,
            lambda updated: on_success(_to_dto(updated)),
            lambda exc: on_error(_wrap_error(exc)),
        )

    def patch_item(
        self,
        request: PatchRemoteItemRequest,
        on_success: Callable[[RemoteItemDto], None],
        on_error: Callable[[ApplicationError], None],
        endpoint: str | None = None,
    ) -> RequestHandle:
        """Validate partial changes synchronously and asynchronously patch a remote item."""
        cleaned_id = _require_item_id(request.id)

        changes: dict[str, Any] = {}
        if request.title is not None:
            changes["title"] = request.title.strip()
        if request.body is not None:
            changes["body"] = request.body
        if request.category is not None:
            changes["category"] = request.category.strip()
        if request.status is not None:
            changes["status"] = request.status.strip()

        if not changes:
            raise ValidationError(
                "At least one field must be provided for patch.",
                {"changes": "Provide at least one field to update."},
            )

        try:
            validate_remote_item(
                title=changes.get("title", "placeholder"),
                body=changes.get("body", ""),
                category=changes.get("category", "general"),
                status=changes.get("status", "active"),
            )
        except DomainError as exc:
            raise translate_domain_error(exc) from exc

        return self._gateway.patch_item(
            self._resolve_endpoint(endpoint),
            cleaned_id,
            changes,
            lambda updated: on_success(_to_dto(updated)),
            lambda exc: on_error(_wrap_error(exc)),
        )

    def delete_item(
        self,
        item_id: str,
        on_success: Callable[[bool], None],
        on_error: Callable[[ApplicationError], None],
        endpoint: str | None = None,
    ) -> RequestHandle:
        """Asynchronously delete a remote item by ID."""
        cleaned_id = _require_item_id(item_id)
        return self._gateway.delete_item(
            self._resolve_endpoint(endpoint),
            cleaned_id,
            on_success,
            lambda exc: on_error(_wrap_error(exc)),
        )
