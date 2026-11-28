"""Gateway protocols for asynchronous remote item REST communication."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from domain.entities.remote_item import RemoteItem


class RequestHandle(Protocol):
    """Handle representing an in-flight asynchronous remote request."""

    def cancel(self) -> None:
        """Cancel the in-flight request if still active."""
        ...


class RemoteItemGateway(Protocol):
    """Port for performing asynchronous CRUD operations against a remote REST API."""

    def configure(
        self,
        base_url: str,
        timeout_ms: int,
        auth_type: str = "none",
        token: str | None = None,
    ) -> None:
        """Configure base URL, request timeout, and authentication settings."""
        ...

    def list_items(
        self,
        endpoint: str,
        on_success: Callable[[list[RemoteItem]], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Fetch all remote items from the specified endpoint."""
        ...

    def get_item(
        self,
        endpoint: str,
        item_id: str,
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Fetch a single remote item by identifier."""
        ...

    def create_item(
        self,
        endpoint: str,
        item: RemoteItem,
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Create a new item on the remote endpoint."""
        ...

    def update_item(
        self,
        endpoint: str,
        item: RemoteItem,
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Replace an existing item on the remote endpoint."""
        ...

    def patch_item(
        self,
        endpoint: str,
        item_id: str,
        changes: dict[str, Any],
        on_success: Callable[[RemoteItem], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Partially update an existing item on the remote endpoint."""
        ...

    def delete_item(
        self,
        endpoint: str,
        item_id: str,
        on_success: Callable[[bool], None],
        on_error: Callable[[Exception], None],
    ) -> RequestHandle:
        """Delete an item by identifier on the remote endpoint."""
        ...

    def cancel_all(self) -> None:
        """Cancel all active in-flight requests."""
        ...
