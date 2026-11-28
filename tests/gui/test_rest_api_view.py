"""GUI tests for RestApiView, SettingsView, and DashboardView."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLineEdit, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from application.dto.record_dto import CreateRecordRequest
from application.dto.settings_dto import ApplicationSettingsDto
from application.services.record_service import RecordService
from application.services.remote_item_service import RemoteItemService
from data_access.integrations.rest.client import QtRestClient
from data_access.integrations.rest.repositories.rest_item_repository import (
    RestItemRepository,
)
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    SqliteRecordRepository,
)
from presentation.dialogs.remote_item_dialog import RemoteItemFormDialog
from presentation.views.dashboard_view import DashboardView
from presentation.views.rest_api_view import RestApiView
from presentation.views.settings_view import SettingsView


@dataclass
class _CapturedRequest:
    method: str
    path: str
    headers: dict[str, str]
    body: Any


class _GuiMockRestServer(ThreadingHTTPServer):
    """Thread-safe local HTTP server for RestApiView and SettingsView GUI tests."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int]) -> None:
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.next_id = 3
        self.items: dict[str, dict[str, Any]] = {
            "1": {
                "id": "1",
                "title": "Remote Alpha",
                "body": "First seeded remote item",
                "category": "telemetry",
                "status": "active",
            },
            "2": {
                "id": "2",
                "title": "Remote Beta",
                "body": "Second seeded remote item",
                "category": "ops",
                "status": "draft",
            },
        }
        self.captured_requests: list[_CapturedRequest] = []
        super().__init__(server_address, _GuiMockRestHandler)


class _GuiMockRestHandler(BaseHTTPRequestHandler):
    """HTTP handler implementing /items CRUD, /slow, and /error/500 endpoints."""

    server: _GuiMockRestServer

    def log_message(self, format: str, *args: object) -> None:
        """Silence standard HTTP server log output during tests."""

    def _read_json_body(self) -> Any:
        length_raw = self.headers.get("Content-Length")
        if not length_raw:
            return None
        length = int(length_raw)
        if length <= 0:
            return None
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _record_request(self, method: str, path: str, body: Any = None) -> None:
        headers = {k.lower(): v for k, v in self.headers.items()}
        with self.server.lock:
            self.server.captured_requests.append(
                _CapturedRequest(method=method, path=path, headers=headers, body=body)
            )

    def _send_json(self, status_code: int, payload: Any) -> None:
        raw = json.dumps(payload).encode("utf-8")
        try:
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            if raw:
                self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_empty(self, status_code: int) -> None:
        try:
            self.send_response(status_code)
            self.send_header("Content-Length", "0")
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        self._record_request("GET", path)

        if path == "/slow":
            self.server.stop_event.wait(0.6)
            self._send_json(200, [])
            return

        if path == "/error/500":
            self._send_json(500, {"message": "Internal server failure"})
            return

        if path == "/items":
            with self.server.lock:
                items = list(self.server.items.values())
            self._send_json(200, items)
            return

        if path.startswith("/items/"):
            item_id = path.removeprefix("/items/").strip("/")
            with self.server.lock:
                item = self.server.items.get(item_id)
            if item is None:
                self._send_json(404, {"detail": f"Item '{item_id}' not found"})
                return
            self._send_json(200, item)
            return

        self._send_json(404, {"detail": "Unknown endpoint"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        payload = self._read_json_body()
        self._record_request("POST", path, payload)

        if path != "/items":
            self._send_json(404, {"detail": "Unknown endpoint"})
            return

        with self.server.lock:
            item_id = str(self.server.next_id)
            self.server.next_id += 1
            created = {
                "id": item_id,
                "title": payload.get("title", ""),
                "body": payload.get("body", ""),
                "category": payload.get("category", "general"),
                "status": payload.get("status", "active"),
            }
            self.server.items[item_id] = created
        self._send_json(201, created)

    def do_PUT(self) -> None:
        path = urlparse(self.path).path
        payload = self._read_json_body()
        self._record_request("PUT", path, payload)

        if not path.startswith("/items/"):
            self._send_json(404, {"detail": "Unknown endpoint"})
            return

        item_id = path.removeprefix("/items/").strip("/")
        with self.server.lock:
            if item_id not in self.server.items:
                self._send_json(404, {"detail": f"Item '{item_id}' not found"})
                return
            updated = {
                "id": item_id,
                "title": payload.get("title", ""),
                "body": payload.get("body", ""),
                "category": payload.get("category", "general"),
                "status": payload.get("status", "active"),
            }
            self.server.items[item_id] = updated
        self._send_json(200, updated)

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path
        payload = self._read_json_body()
        self._record_request("PATCH", path, payload)

        if not path.startswith("/items/"):
            self._send_json(404, {"detail": "Unknown endpoint"})
            return

        item_id = path.removeprefix("/items/").strip("/")
        with self.server.lock:
            existing = self.server.items.get(item_id)
            if existing is None:
                self._send_json(404, {"detail": f"Item '{item_id}' not found"})
                return
            patched = dict(existing)
            if isinstance(payload, dict):
                for key in ("title", "body", "category", "status"):
                    if key in payload:
                        patched[key] = payload[key]
            self.server.items[item_id] = patched
        self._send_json(200, patched)

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        self._record_request("DELETE", path)

        if not path.startswith("/items/"):
            self._send_json(404, {"detail": "Unknown endpoint"})
            return

        item_id = path.removeprefix("/items/").strip("/")
        with self.server.lock:
            existed = self.server.items.pop(item_id, None) is not None
        if not existed:
            self._send_json(404, {"detail": f"Item '{item_id}' not found"})
            return
        self._send_empty(204)


@pytest.fixture
def mock_rest_server() -> Iterator[tuple[_GuiMockRestServer, str]]:
    """Spin up a local ThreadingHTTPServer in a daemon thread and shut it down cleanly."""
    server = _GuiMockRestServer(("127.0.0.1", 0))
    host, port = server.server_address
    base_url = f"http://{host}:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, base_url
    finally:
        server.stop_event.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


@pytest.fixture
def rest_wiring(
    mock_rest_server: tuple[_GuiMockRestServer, str],
    sample_settings_dto: ApplicationSettingsDto,
) -> tuple[_GuiMockRestServer, QtRestClient, RemoteItemService, ApplicationSettingsDto]:
    """Wire QtRestClient -> RestItemRepository -> RemoteItemService against mock server."""
    server, base_url = mock_rest_server
    client = QtRestClient(base_url=base_url, timeout_ms=2000)
    repository = RestItemRepository(client)
    service = RemoteItemService(
        gateway=repository,
        default_endpoint="/items",
        base_url=base_url,
        timeout_ms=2000,
    )
    settings_dto = ApplicationSettingsDto(
        app_name=sample_settings_dto.app_name,
        app_version=sample_settings_dto.app_version,
        database_path=sample_settings_dto.database_path,
        rest_base_url=base_url,
        rest_timeout_ms=2000,
        rest_auth_configured=False,
        log_level=sample_settings_dto.log_level,
        log_file_path=sample_settings_dto.log_file_path,
    )
    return server, client, service, settings_dto


def _find_button(parent: QWidget, text: str) -> QPushButton:
    for button in parent.findChildren(QPushButton):
        if button.text() == text:
            return button
    raise AssertionError(f"Button with text '{text}' not found.")


def _select_item_by_id(view: RestApiView, item_id: str) -> None:
    selection_model = view.table_view.selectionModel()
    assert selection_model is not None
    for row in range(view.proxy_model.rowCount()):
        index = view.proxy_model.index(row, 0)
        if index.data() == item_id:
            selection_model.setCurrentIndex(
                index,
                QItemSelectionModel.SelectionFlag.ClearAndSelect
                | QItemSelectionModel.SelectionFlag.Rows,
            )
            return
    raise AssertionError(f"Remote item with ID '{item_id}' not found in proxy model.")


def _schedule_remote_dialog_action(action: Callable[[RemoteItemFormDialog], None]) -> None:
    """Schedule a one-shot callback to populate and accept RemoteItemFormDialog."""

    def _run() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, RemoteItemFormDialog):
            try:
                action(modal)
            except Exception:
                modal.reject()
                raise

    QTimer.singleShot(0, _run)


def test_rest_api_view_fetch_populates_table_model(
    qtbot: QtBot,
    rest_wiring: tuple[_GuiMockRestServer, QtRestClient, RemoteItemService, ApplicationSettingsDto],
) -> None:
    """Clicking Fetch asynchronously populates RemoteItemTableModel inside QTableView."""
    _server, client, service, settings_dto = rest_wiring
    view = RestApiView(settings_dto, remote_item_service=service, confirm_delete=False)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)

    qtbot.mouseClick(_find_button(view, "Fetch"), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(
        lambda: not view.has_active_request() and view.table_model.rowCount() == 2,
        timeout=3000,
    )

    assert view.proxy_model.rowCount() == 2
    assert view.table_view.model() is view.proxy_model
    assert [view.table_model.item_at(i).title for i in range(2)] == [
        "Remote Alpha",
        "Remote Beta",
    ]
    assert {view.proxy_model.index(r, 1).data() for r in range(2)} == {
        "Remote Alpha",
        "Remote Beta",
    }
    assert client.active_request_count == 0


def test_rest_api_view_async_create_put_patch_and_delete(
    qtbot: QtBot,
    rest_wiring: tuple[_GuiMockRestServer, QtRestClient, RemoteItemService, ApplicationSettingsDto],
) -> None:
    """POST, PUT, PATCH, and DELETE operations update RemoteItemTableModel asynchronously."""
    server, client, service, settings_dto = rest_wiring
    view = RestApiView(settings_dto, remote_item_service=service, confirm_delete=False)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)

    # Initial fetch
    qtbot.mouseClick(_find_button(view, "Fetch"), Qt.MouseButton.LeftButton)
    qtbot.waitUntil(
        lambda: not view.has_active_request() and view.table_model.rowCount() == 2,
        timeout=3000,
    )

    # 1. Create (POST /items)
    def _fill_create(dialog: RemoteItemFormDialog) -> None:
        dialog.title_edit.setText("Remote Gamma")
        dialog.category_edit.setText("analytics")
        dialog.status_combo.setCurrentText("active")
        dialog.body_edit.setPlainText("Created from RestApiView")
        ok_btn = dialog.button_box.button(QDialogButtonBox.StandardButton.Ok)
        assert ok_btn is not None
        ok_btn.click()

    _schedule_remote_dialog_action(_fill_create)
    qtbot.mouseClick(_find_button(view, "Add"), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(
        lambda: not view.has_active_request() and view.table_model.rowCount() == 3,
        timeout=3000,
    )
    created = view.table_model.item_at(2)
    assert created is not None
    assert created.id == "3"
    assert created.title == "Remote Gamma"
    assert server.captured_requests[-1].method == "POST"

    # 2. Update (PUT /items/3)
    _select_item_by_id(view, "3")

    def _fill_edit(dialog: RemoteItemFormDialog) -> None:
        assert dialog.mode == "edit"
        dialog.title_edit.setText("Remote Gamma Replaced")
        dialog.category_edit.setText("archive")
        dialog.status_combo.setCurrentText("archived")
        dialog.body_edit.setPlainText("Replaced via PUT")
        ok_btn = dialog.button_box.button(QDialogButtonBox.StandardButton.Ok)
        assert ok_btn is not None
        ok_btn.click()

    _schedule_remote_dialog_action(_fill_edit)
    qtbot.mouseClick(_find_button(view, "Edit"), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(
        lambda: (
            not view.has_active_request()
            and (item := view.table_model.item_at(2)) is not None
            and item.title == "Remote Gamma Replaced"
        ),
        timeout=3000,
    )
    updated = view.table_model.item_at(2)
    assert updated is not None
    assert updated.status == "archived"
    assert updated.body == "Replaced via PUT"
    assert server.captured_requests[-1].method == "PUT"

    # 3. Patch (PATCH /items/3)
    _select_item_by_id(view, "3")

    def _fill_patch(dialog: RemoteItemFormDialog) -> None:
        assert dialog.mode == "patch"
        dialog.status_combo.setCurrentText("flagged")
        ok_btn = dialog.button_box.button(QDialogButtonBox.StandardButton.Ok)
        assert ok_btn is not None
        ok_btn.click()

    _schedule_remote_dialog_action(_fill_patch)
    qtbot.mouseClick(_find_button(view, "Patch"), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(
        lambda: (
            not view.has_active_request()
            and (item := view.table_model.item_at(2)) is not None
            and item.status == "flagged"
        ),
        timeout=3000,
    )
    patched = view.table_model.item_at(2)
    assert patched is not None
    assert patched.title == "Remote Gamma Replaced"
    assert patched.status == "flagged"
    assert server.captured_requests[-1].method == "PATCH"
    assert server.captured_requests[-1].body == {"status": "flagged"}

    # 4. Delete (DELETE /items/3)
    _select_item_by_id(view, "3")
    qtbot.mouseClick(_find_button(view, "Delete"), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(
        lambda: not view.has_active_request() and view.table_model.rowCount() == 2,
        timeout=3000,
    )
    assert [view.table_model.item_at(i).id for i in range(view.table_model.rowCount())] == [
        "1",
        "2",
    ]
    assert "3" not in server.items
    assert server.captured_requests[-1].method == "DELETE"
    assert client.active_request_count == 0


def test_rest_api_view_server_error_emits_error_occurred_and_clears_busy(
    qtbot: QtBot,
    rest_wiring: tuple[_GuiMockRestServer, QtRestClient, RemoteItemService, ApplicationSettingsDto],
) -> None:
    """HTTP 500 from /error/500 emits error_occurred and clears busy state."""
    _server, client, service, settings_dto = rest_wiring
    view = RestApiView(settings_dto, remote_item_service=service, confirm_delete=False)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)

    busy_events: list[tuple[bool, str, object, bool]] = []
    error_events: list[tuple[str, str]] = []
    view.busy_state_changed.connect(
        lambda busy, msg, prog, cancel: busy_events.append((busy, msg, prog, cancel))
    )
    view.error_occurred.connect(lambda title, msg: error_events.append((title, msg)))

    view.endpoint_input.setText("/error/500")
    qtbot.mouseClick(_find_button(view, "Fetch"), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(
        lambda: len(error_events) == 1 and not view.has_active_request(),
        timeout=3000,
    )

    assert error_events[0][0] == "REST API Error"
    assert "Internal server failure" in error_events[0][1]
    assert busy_events[0][0] is True
    assert busy_events[-1][0] is False
    assert client.active_request_count == 0


def test_rest_api_view_cancel_button_aborts_slow_request(
    qtbot: QtBot,
    rest_wiring: tuple[_GuiMockRestServer, QtRestClient, RemoteItemService, ApplicationSettingsDto],
) -> None:
    """Clicking Cancel aborts an in-flight /slow request and resets busy state."""
    _server, client, service, settings_dto = rest_wiring
    view = RestApiView(settings_dto, remote_item_service=service, confirm_delete=False)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)

    busy_events: list[tuple[bool, str]] = []
    error_events: list[tuple[str, str]] = []
    status_events: list[str] = []
    view.busy_state_changed.connect(lambda busy, msg, _p, _c: busy_events.append((busy, msg)))
    view.error_occurred.connect(lambda title, msg: error_events.append((title, msg)))
    view.status_message_requested.connect(lambda msg, _ms: status_events.append(msg))

    cancel_btn = _find_button(view, "Cancel")
    fetch_btn = _find_button(view, "Fetch")
    assert cancel_btn.isEnabled() is False

    view.endpoint_input.setText("/slow")
    qtbot.mouseClick(fetch_btn, Qt.MouseButton.LeftButton)

    assert view.has_active_request() is True
    assert cancel_btn.isEnabled() is True
    assert fetch_btn.isEnabled() is False

    qtbot.mouseClick(cancel_btn, Qt.MouseButton.LeftButton)

    # Pump event loop briefly to verify cancelled request produces no late error signal.
    qtbot.wait(150)

    assert view.has_active_request() is False
    assert cancel_btn.isEnabled() is False
    assert fetch_btn.isEnabled() is True
    assert busy_events[0][0] is True
    assert busy_events[-1] == (False, "Ready")
    assert error_events == []
    assert "REST request cancelled." in status_events
    assert client.active_request_count == 0


def test_settings_view_updates_remote_item_service_configuration(
    qtbot: QtBot,
    rest_wiring: tuple[_GuiMockRestServer, QtRestClient, RemoteItemService, ApplicationSettingsDto],
) -> None:
    """SettingsView applies base URL, timeout, and bearer auth to RemoteItemService."""
    server, _client, service, settings_dto = rest_wiring
    _, base_url = (
        server.server_address[0],
        f"http://{server.server_address[0]}:{server.server_address[1]}",
    )

    view = SettingsView(settings_dto, remote_item_service=service)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)

    status_messages: list[str] = []
    error_messages: list[tuple[str, str]] = []
    view.status_message_requested.connect(lambda msg, _ms: status_messages.append(msg))
    view.error_occurred.connect(lambda title, msg: error_messages.append((title, msg)))

    # Configure updated URL, timeout, bearer auth, and token
    view.base_url_input.setText(f"{base_url}/")
    view.timeout_spinbox.setValue(3500)
    bearer_idx = view.auth_type_combo.findData("bearer")
    assert bearer_idx >= 0
    view.auth_type_combo.setCurrentIndex(bearer_idx)
    password_edits = [
        edit
        for edit in view.findChildren(QLineEdit)
        if edit.echoMode() == QLineEdit.EchoMode.Password
    ]
    assert len(password_edits) == 1
    password_edits[0].setText("gui-bearer-secret")

    qtbot.mouseClick(view.apply_button, Qt.MouseButton.LeftButton)

    assert error_messages == []
    assert service.base_url == f"{base_url}/"
    assert service.timeout_ms == 3500
    assert status_messages[-1] == "REST endpoint settings applied."

    # Verify applied bearer token is sent on subsequent service requests
    fetched: list[Any] = []
    errors: list[Exception] = []
    service.list_items(fetched.append, errors.append)
    qtbot.waitUntil(lambda: bool(fetched or errors), timeout=3000)
    assert errors == []
    assert server.captured_requests[-1].headers.get("authorization") == "Bearer gui-bearer-secret"

    # Empty URL triggers ValidationError -> error_occurred
    view.base_url_input.setText("   ")
    qtbot.mouseClick(view.apply_button, Qt.MouseButton.LeftButton)
    assert len(error_messages) == 1
    assert error_messages[0][0] == "Invalid REST Settings"


def test_dashboard_view_displays_live_sqlite_record_count(
    qtbot: QtBot,
    tmp_path: Path,
    rest_wiring: tuple[_GuiMockRestServer, QtRestClient, RemoteItemService, ApplicationSettingsDto],
) -> None:
    """DashboardView reflects live SQLite record and category counts from RecordService."""
    _server, _client, remote_service, settings_dto = rest_wiring
    db_path = tmp_path / "data" / "dashboard_test.db"
    manager = SqliteConnectionManager(db_path)
    SqliteMigrator(manager).migrate()
    record_service = RecordService(SqliteRecordRepository(manager))

    dashboard = DashboardView(
        settings_dto,
        record_service=record_service,
        remote_item_service=remote_service,
    )
    qtbot.addWidget(dashboard)
    dashboard.show()
    qtbot.waitExposed(dashboard)

    assert dashboard.total_records_label.text() == "Total Records: 0"
    assert dashboard.category_count_label.text() == "Categories: 0"
    assert remote_service.base_url in dashboard.rest_endpoint_label.text()

    record_service.bulk_create_records(
        [
            CreateRecordRequest(code="DASH-1", title="Metric One", category="Engineering"),
            CreateRecordRequest(code="DASH-2", title="Metric Two", category="Engineering"),
            CreateRecordRequest(code="DASH-3", title="Metric Three", category="Operations"),
        ]
    )

    dashboard.on_activated()
    assert dashboard.total_records_label.text() == "Total Records: 3"
    assert dashboard.category_count_label.text() == "Categories: 2"

    # Deleting a record updates the dashboard count on refresh()
    first_id = record_service.list_records().items[0].id
    record_service.delete_record(first_id)
    dashboard.refresh()
    assert dashboard.total_records_label.text() == "Total Records: 2"


def test_rest_api_view_supersedes_overlapping_fetch_cleanly(
    qtbot: QtBot,
    rest_wiring: tuple[_GuiMockRestServer, QtRestClient, RemoteItemService, ApplicationSettingsDto],
) -> None:
    """Starting refresh() while /slow is in flight supersedes it without errors or stale data."""
    _server, client, service, settings_dto = rest_wiring
    view = RestApiView(settings_dto, remote_item_service=service, confirm_delete=False)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)

    error_events: list[tuple[str, str]] = []
    view.error_occurred.connect(lambda title, msg: error_events.append((title, msg)))

    view.endpoint_input.setText("/slow")
    qtbot.mouseClick(_find_button(view, "Fetch"), Qt.MouseButton.LeftButton)
    assert view.has_active_request() is True

    # Supersede the in-flight /slow request with an immediate refresh() on /items
    view.endpoint_input.setText("/items")
    view.refresh()

    qtbot.waitUntil(
        lambda: not view.has_active_request() and view.table_model.rowCount() == 2,
        timeout=3000,
    )

    # Wait briefly to confirm no delayed error or stale overwrite arrives from /slow
    qtbot.wait(200)

    assert error_events == []
    assert view.table_model.rowCount() == 2
    assert [view.table_model.item_at(i).title for i in range(2)] == [
        "Remote Alpha",
        "Remote Beta",
    ]
    assert client.active_request_count == 0
