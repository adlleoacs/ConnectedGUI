"""Base view class and shared lifecycle/signal contract for all views."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget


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
