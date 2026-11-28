"""Sidebar navigation widget wrapping QListWidget with route selection."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QVBoxLayout,
    QWidget,
)


class NavigationSidebar(QWidget):
    """Vertical navigation list emitting route identifiers on selection changes."""

    route_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items_by_route: dict[str, QListWidgetItem] = {}

        self._list_widget = QListWidget(self)
        self._list_widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list_widget.setUniformItemSizes(True)
        self._list_widget.currentItemChanged.connect(self._on_current_item_changed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._list_widget)

    @property
    def list_widget(self) -> QListWidget:
        """Return the underlying QListWidget."""
        return self._list_widget

    def add_item(
        self,
        route_id: str,
        label: str,
        icon: QIcon | None = None,
    ) -> None:
        """Add a navigation item mapped to a route identifier."""
        resolved_icon = (
            icon
            if icon is not None
            else self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowRight)
        )
        item = QListWidgetItem(resolved_icon, label)
        item.setData(Qt.ItemDataRole.UserRole, route_id)
        self._list_widget.addItem(item)
        self._items_by_route[route_id] = item

    def set_active_route(self, route_id: str) -> None:
        """Programmatically select a route without emitting duplicate route_selected."""
        item = self._items_by_route.get(route_id)
        if item is None:
            return
        blocker = QSignalBlocker(self._list_widget)
        self._list_widget.setCurrentItem(item)
        del blocker

    def active_route(self) -> str:
        """Return the currently selected route identifier, or an empty string."""
        current = self._list_widget.currentItem()
        if current is None:
            return ""
        route_id = current.data(Qt.ItemDataRole.UserRole)
        return route_id if isinstance(route_id, str) else ""

    def _on_current_item_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        if current is None:
            return
        route_id = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(route_id, str) and route_id:
            self.route_selected.emit(route_id)
