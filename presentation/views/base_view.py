"""Base view class, shared REST settings resolver, and lifecycle/signal contract."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from application.dto.settings_dto import ApplicationSettingsDto
from application.services.remote_item_service import RemoteItemService


def resolve_effective_rest_settings(
    settings_dto: ApplicationSettingsDto,
    remote_item_service: RemoteItemService | None,
) -> tuple[str, int]:
    """Return effective (base_url, timeout_ms), preferring runtime service configuration."""
    if remote_item_service is not None:
        base_url = remote_item_service.base_url or settings_dto.rest_base_url
        timeout_ms = (
            remote_item_service.timeout_ms
            if remote_item_service.timeout_ms > 0
            else settings_dto.rest_timeout_ms
        )
        return base_url, timeout_ms
    return settings_dto.rest_base_url, settings_dto.rest_timeout_ms


class BaseView(QWidget):
    """Abstract base widget for top-level application views."""

    view_id: str = ""
    view_title: str = ""

    status_message_requested = Signal(str, int)
    error_occurred = Signal(str, str)
    navigation_requested = Signal(str)
    busy_state_changed = Signal(bool, str, object, bool)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        view_id: str | None = None,
        view_title: str | None = None,
    ) -> None:
        super().__init__(parent)
        if view_id is not None:
            self.view_id = view_id
        if view_title is not None:
            self.view_title = view_title

    def on_activated(self) -> None:
        """Lifecycle hook invoked when this view becomes active."""

    def on_deactivated(self) -> None:
        """Lifecycle hook invoked before another view replaces this one."""

    def refresh(self) -> None:
        """Lifecycle hook invoked when the user requests a view refresh."""
