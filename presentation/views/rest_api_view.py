"""Interactive REST API management view with async CRUD and cancellation."""

from __future__ import annotations

from typing import Any, TypeAlias

from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from application.dto.record_dto import (
    CreateRemoteItemRequest,
    PatchRemoteItemRequest,
    RemoteItemDto,
    UpdateRemoteItemRequest,
)
from application.dto.settings_dto import ApplicationSettingsDto
from application.exceptions import ApplicationError
from application.services.remote_item_service import RemoteItemService
from presentation.dialogs.remote_item_dialog import RemoteItemFormDialog
from presentation.models.remote_item_table_model import RemoteItemTableModel
from presentation.views.base_view import BaseView, resolve_effective_rest_settings

RemoteItemMutationRequest: TypeAlias = (
    CreateRemoteItemRequest | UpdateRemoteItemRequest | PatchRemoteItemRequest
)


class RestApiView(BaseView):
    """Asynchronous REST API workspace backed by RemoteItemService."""

    view_id = "rest_api"
    view_title = "REST API"

    def __init__(
        self,
        settings_dto: ApplicationSettingsDto,
        remote_item_service: RemoteItemService | None = None,
        parent: QWidget | None = None,
        *,
        confirm_delete: bool = True,
    ) -> None:
        super().__init__(parent)
        self._settings_dto = settings_dto
        self._remote_item_service = remote_item_service
        self._confirm_delete = confirm_delete

        self._request_counter: int = 0
        self._active_request_id: int | None = None
        self._cancelled_request_ids: set[int] = set()
        self._active_handle: Any = None

        self._table_model = RemoteItemTableModel(self)
        self._proxy_model = QSortFilterProxyModel(self)
        self._proxy_model.setSourceModel(self._table_model)
        self._proxy_model.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._proxy_model.setFilterKeyColumn(-1)

        self._setup_ui()
        self._update_action_states()

    @property
    def table_model(self) -> RemoteItemTableModel:
        """Return the underlying RemoteItemTableModel."""
        return self._table_model

    @property
    def proxy_model(self) -> QSortFilterProxyModel:
        """Return the QSortFilterProxyModel filtering remote items."""
        return self._proxy_model

    @property
    def table_view(self) -> QTableView:
        """Return the QTableView displaying remote items."""
        return self._table_view

    @property
    def endpoint_input(self) -> QLineEdit:
        """Return the endpoint path input widget."""
        return self._endpoint_input

    @property
    def search_input(self) -> QLineEdit:
        """Return the search filter input widget."""
        return self._search_input

    @property
    def base_url_label(self) -> QLabel:
        """Return the displayed REST base URL label."""
        return self._base_url_label

    @property
    def timeout_label(self) -> QLabel:
        """Return the displayed REST timeout label."""
        return self._timeout_label

    def has_active_request(self) -> bool:
        """Return True if an asynchronous REST request is currently in flight."""
        return self._active_request_id is not None

    def _setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setSpacing(10)

        header_layout = QHBoxLayout()
        header_label = QLabel("REST API", self)
        header_font = header_label.font()
        header_font.setPointSize(header_font.pointSize() + 5)
        header_font.setBold(True)
        header_label.setFont(header_font)
        header_layout.addWidget(header_label)
        header_layout.addStretch(1)
        root_layout.addLayout(header_layout)

        config_group = QGroupBox("Configured Endpoint", self)
        config_form = QFormLayout(config_group)
        base_url, timeout_ms = resolve_effective_rest_settings(
            self._settings_dto,
            self._remote_item_service,
        )
        self._base_url_label = QLabel(base_url, config_group)
        self._timeout_label = QLabel(f"{timeout_ms} ms", config_group)
        config_form.addRow("Base URL:", self._base_url_label)
        config_form.addRow("Timeout:", self._timeout_label)
        root_layout.addWidget(config_group)

        controls_layout = QHBoxLayout()
        controls_layout.setSpacing(8)

        default_ep = (
            self._remote_item_service.default_endpoint
            if self._remote_item_service is not None
            else "/items"
        )
        self._endpoint_input = QLineEdit(default_ep, self)
        self._endpoint_input.setPlaceholderText("/items")

        self._search_input = QLineEdit(self)
        self._search_input.setPlaceholderText("Filter remote items...")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._proxy_model.setFilterFixedString)

        controls_layout.addWidget(QLabel("Endpoint:", self))
        controls_layout.addWidget(self._endpoint_input, 1)
        controls_layout.addWidget(QLabel("Search:", self))
        controls_layout.addWidget(self._search_input, 2)
        root_layout.addLayout(controls_layout)

        buttons_layout = QHBoxLayout()
        buttons_layout.setSpacing(8)

        self._fetch_button = QPushButton("Fetch", self)
        self._fetch_button.clicked.connect(self.fetch_items)

        self._add_button = QPushButton("Add", self)
        self._add_button.clicked.connect(self.add_item)

        self._edit_button = QPushButton("Edit", self)
        self._edit_button.clicked.connect(self.edit_selected_item)

        self._patch_button = QPushButton("Patch", self)
        self._patch_button.clicked.connect(self.patch_selected_item)

        self._delete_button = QPushButton("Delete", self)
        self._delete_button.clicked.connect(self.delete_selected_item)

        self._cancel_button = QPushButton("Cancel", self)
        self._cancel_button.clicked.connect(self.cancel_active_request)

        buttons_layout.addWidget(self._fetch_button)
        buttons_layout.addWidget(self._add_button)
        buttons_layout.addWidget(self._edit_button)
        buttons_layout.addWidget(self._patch_button)
        buttons_layout.addWidget(self._delete_button)
        buttons_layout.addStretch(1)
        buttons_layout.addWidget(self._cancel_button)
        root_layout.addLayout(buttons_layout)

        self._table_view = QTableView(self)
        self._table_view.setModel(self._proxy_model)
        self._table_view.setSortingEnabled(True)
        self._table_view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table_view.setAlternatingRowColors(True)
        self._table_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table_view.horizontalHeader().setStretchLastSection(True)
        self._table_view.verticalHeader().setVisible(False)
        self._table_view.doubleClicked.connect(lambda _idx: self.edit_selected_item())

        selection_model = self._table_view.selectionModel()
        if selection_model is not None:
            selection_model.currentRowChanged.connect(
                lambda _cur, _prev: self._update_action_states()
            )

        root_layout.addWidget(self._table_view, 1)

    def _sync_endpoint_summary(self) -> None:
        base_url, timeout_ms = resolve_effective_rest_settings(
            self._settings_dto,
            self._remote_item_service,
        )
        self._base_url_label.setText(base_url)
        self._timeout_label.setText(f"{timeout_ms} ms")

    def on_activated(self) -> None:
        """Refresh displayed endpoint settings when view becomes active."""
        self._sync_endpoint_summary()

    def refresh(self) -> None:
        """Refresh displayed endpoint settings and fetch remote items if configured."""
        self._sync_endpoint_summary()
        if self._remote_item_service is None:
            self.status_message_requested.emit("REST API service is not connected.", 3000)
            return
        self.fetch_items()

    def selected_item(self) -> RemoteItemDto | None:
        """Return the currently selected RemoteItemDto, or None."""
        proxy_index = self._table_view.currentIndex()
        if not proxy_index.isValid():
            return None
        source_index = self._proxy_model.mapToSource(proxy_index)
        return self._table_model.item_at(source_index.row())

    def fetch_items(self) -> None:
        """Fetch remote items asynchronously from the configured endpoint."""
        service = self._remote_item_service
        if service is None:
            self.error_occurred.emit("Unavailable", "REST API service is not configured.")
            return

        endpoint = self._current_endpoint()
        request_id = self._begin_request(f"Fetching {endpoint}...")

        def _on_success(items: list[RemoteItemDto]) -> None:
            if not self._finish_request(request_id):
                return
            self._table_model.set_items(items)
            self._update_action_states()
            self.status_message_requested.emit(
                f"Fetched {len(items)} remote items from {endpoint}.",
                3000,
            )

        try:
            handle = service.list_items(
                on_success=_on_success,
                on_error=lambda err: self._handle_request_error(request_id, err),
                endpoint=endpoint,
            )
        except ApplicationError as exc:
            self._finish_request(request_id)
            self.error_occurred.emit("REST API Error", str(exc))
            return

        self._store_handle_if_active(request_id, handle)

    def add_item(self) -> None:
        """Open dialog to create a new remote item asynchronously."""
        service = self._remote_item_service
        if service is None:
            self.error_occurred.emit("Unavailable", "REST API service is not configured.")
            return

        endpoint = self._current_endpoint()

        def _submit(request: RemoteItemMutationRequest) -> None:
            assert isinstance(request, CreateRemoteItemRequest)
            request_id = self._begin_request("Creating remote item...")

            def _on_success(created: RemoteItemDto) -> None:
                if not self._finish_request(request_id):
                    return
                self._table_model.insert_item(created)
                self._update_action_states()
                self.status_message_requested.emit(
                    f"Created remote item '{created.title}'.",
                    3000,
                )

            try:
                handle = service.create_item(
                    request,
                    on_success=_on_success,
                    on_error=lambda err: self._handle_request_error(request_id, err),
                    endpoint=endpoint,
                )
            except ApplicationError:
                self._finish_request(request_id)
                raise

            self._store_handle_if_active(request_id, handle)

        dialog = RemoteItemFormDialog(mode="create", parent=self, on_save=_submit)
        dialog.exec()

    def edit_selected_item(self) -> None:
        """Open dialog to replace (PUT) the selected remote item asynchronously."""
        service = self._remote_item_service
        if service is None:
            self.error_occurred.emit("Unavailable", "REST API service is not configured.")
            return

        selected = self.selected_item()
        if selected is None:
            self.status_message_requested.emit("Select a remote item to edit.", 3000)
            return

        endpoint = self._current_endpoint()

        def _submit(request: RemoteItemMutationRequest) -> None:
            assert isinstance(request, UpdateRemoteItemRequest)
            request_id = self._begin_request(f"Updating item {selected.id}...")

            def _on_success(updated: RemoteItemDto) -> None:
                if not self._finish_request(request_id):
                    return
                self._table_model.update_item(updated)
                self._update_action_states()
                self.status_message_requested.emit(
                    f"Updated remote item '{updated.id}'.",
                    3000,
                )

            try:
                handle = service.update_item(
                    request,
                    on_success=_on_success,
                    on_error=lambda err: self._handle_request_error(request_id, err),
                    endpoint=endpoint,
                )
            except ApplicationError:
                self._finish_request(request_id)
                raise

            self._store_handle_if_active(request_id, handle)

        dialog = RemoteItemFormDialog(mode="edit", item=selected, parent=self, on_save=_submit)
        dialog.exec()

    def patch_selected_item(self) -> None:
        """Open dialog to partially update (PATCH) the selected remote item asynchronously."""
        service = self._remote_item_service
        if service is None:
            self.error_occurred.emit("Unavailable", "REST API service is not configured.")
            return

        selected = self.selected_item()
        if selected is None:
            self.status_message_requested.emit("Select a remote item to patch.", 3000)
            return

        endpoint = self._current_endpoint()

        def _submit(request: RemoteItemMutationRequest) -> None:
            assert isinstance(request, PatchRemoteItemRequest)
            request_id = self._begin_request(f"Patching item {selected.id}...")

            def _on_success(updated: RemoteItemDto) -> None:
                if not self._finish_request(request_id):
                    return
                self._table_model.update_item(updated)
                self._update_action_states()
                self.status_message_requested.emit(
                    f"Patched remote item '{updated.id}'.",
                    3000,
                )

            try:
                handle = service.patch_item(
                    request,
                    on_success=_on_success,
                    on_error=lambda err: self._handle_request_error(request_id, err),
                    endpoint=endpoint,
                )
            except ApplicationError:
                self._finish_request(request_id)
                raise

            self._store_handle_if_active(request_id, handle)

        dialog = RemoteItemFormDialog(mode="patch", item=selected, parent=self, on_save=_submit)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._update_action_states()

    def delete_selected_item(self) -> None:
        """Delete the selected remote item asynchronously after optional confirmation."""
        service = self._remote_item_service
        if service is None:
            self.error_occurred.emit("Unavailable", "REST API service is not configured.")
            return

        selected = self.selected_item()
        if selected is None:
            self.status_message_requested.emit("Select a remote item to delete.", 3000)
            return

        if self._confirm_delete:
            answer = QMessageBox.question(
                self,
                "Confirm Delete",
                f"Delete remote item '{selected.id}' ({selected.title})?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        endpoint = self._current_endpoint()
        item_id = selected.id
        request_id = self._begin_request(f"Deleting item {item_id}...")

        def _on_success(deleted: bool) -> None:
            if not self._finish_request(request_id):
                return
            if deleted:
                self._table_model.remove_item_by_id(item_id)
            self._update_action_states()
            self.status_message_requested.emit(
                f"Deleted remote item '{item_id}'.",
                3000,
            )

        try:
            handle = service.delete_item(
                item_id,
                on_success=_on_success,
                on_error=lambda err: self._handle_request_error(request_id, err),
                endpoint=endpoint,
            )
        except ApplicationError as exc:
            self._finish_request(request_id)
            self.error_occurred.emit("REST API Error", str(exc))
            return

        self._store_handle_if_active(request_id, handle)

    def cancel_active_request(self) -> None:
        """Cancel any active REST request and reset busy indicator state."""
        if self._active_request_id is None and self._active_handle is None:
            return

        if self._active_request_id is not None:
            self._cancelled_request_ids.add(self._active_request_id)
        self._active_request_id = None
        handle = self._active_handle
        self._active_handle = None

        if handle is not None:
            handle.cancel()
        elif self._remote_item_service is not None:
            self._remote_item_service.cancel_all()

        self.busy_state_changed.emit(False, "Ready", None, False)
        self._update_action_states()
        self.status_message_requested.emit("REST request cancelled.", 3000)

    def _current_endpoint(self) -> str:
        text = self._endpoint_input.text().strip()
        return text if text else "/items"

    def _begin_request(self, message: str) -> int:
        if self._active_handle is not None or self.has_active_request():
            superseded_id = self._active_request_id
            if superseded_id is not None:
                self._cancelled_request_ids.add(superseded_id)
            superseded_handle = self._active_handle
            self._active_handle = None
            self._active_request_id = None
            if superseded_handle is not None:
                superseded_handle.cancel()

        self._request_counter += 1
        request_id = self._request_counter
        self._active_request_id = request_id
        self._active_handle = None
        self.busy_state_changed.emit(True, message, None, True)
        self._update_action_states()
        return request_id

    def _store_handle_if_active(self, request_id: int, handle: Any) -> None:
        if self._active_request_id == request_id:
            self._active_handle = handle

    def _finish_request(self, request_id: int) -> bool:
        if self._active_request_id != request_id:
            return False
        self._active_request_id = None
        self._active_handle = None
        self.busy_state_changed.emit(False, "Ready", None, False)
        self._update_action_states()
        return True

    def _handle_request_error(self, request_id: int, error: ApplicationError) -> None:
        if request_id in self._cancelled_request_ids:
            self._cancelled_request_ids.discard(request_id)
            return
        if not self._finish_request(request_id):
            return
        self.error_occurred.emit("REST API Error", str(error))

    def _update_action_states(self) -> None:
        has_service = self._remote_item_service is not None
        in_flight = self._active_request_id is not None
        has_selection = self.selected_item() is not None

        self._fetch_button.setEnabled(has_service and not in_flight)
        self._add_button.setEnabled(has_service and not in_flight)
        self._edit_button.setEnabled(has_service and not in_flight and has_selection)
        self._patch_button.setEnabled(has_service and not in_flight and has_selection)
        self._delete_button.setEnabled(has_service and not in_flight and has_selection)
        self._cancel_button.setEnabled(in_flight)
