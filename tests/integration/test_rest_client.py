"""Integration tests for QtRestClient, RestItemRepository, and RemoteItemService."""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
from typing import Any
from urllib.parse import urlparse

import pytest
from pytestqt.qtbot import QtBot

from application.dto.record_dto import (
    CreateRemoteItemRequest,
    PatchRemoteItemRequest,
    RemoteItemDto,
    UpdateRemoteItemRequest,
)
from application.exceptions import NetworkError, NotFoundError, ValidationError
from application.services.remote_item_service import RemoteItemService
from data_access.integrations.rest.authentication import (
    ApiKeyAuth,
    BasicAuth,
    BearerTokenAuth,
)
from data_access.integrations.rest.client import QtRestClient
from data_access.integrations.rest.repositories.rest_item_repository import (
    RestItemRepository,
)


@dataclass
class _CapturedRequest:
    method: str
    path: str
    headers: dict[str, str]
    body: Any


class _MockRestServer(ThreadingHTTPServer):
    """Thread-safe local HTTP server for asynchronous QtRestClient integration tests."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int]) -> None:
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.next_id = 3
        self.items: dict[str, dict[str, Any]] = {
            "1": {
                "id": "1",
                "title": "Initial Item One",
                "body": "Seeded item one",
                "category": "general",
                "status": "active",
            },
            "2": {
                "id": "2",
                "title": "Initial Item Two",
                "body": "Seeded item two",
                "category": "ops",
                "status": "draft",
            },
        }
        self.captured_requests: list[_CapturedRequest] = []
        super().__init__(server_address, _MockRestHandler)


class _MockRestHandler(BaseHTTPRequestHandler):
    """HTTP request handler implementing CRUD, slow, error, and auth capture endpoints."""

    server: _MockRestServer

    def log_message(self, format: str, *args: object) -> None:
        """Silence standard HTTP server logging during test runs."""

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
        captured_headers = {k.lower(): v for k, v in self.headers.items()}
        with self.server.lock:
            self.server.captured_requests.append(
                _CapturedRequest(
                    method=method,
                    path=path,
                    headers=captured_headers,
                    body=body,
                )
            )

    def _send_json(self, status_code: int, payload: Any) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self._send_raw(status_code, raw, content_type="application/json")

    def _send_raw(
        self,
        status_code: int,
        raw: bytes,
        *,
        content_type: str = "application/json",
    ) -> None:
        try:
            self.send_response(status_code)
            self.send_header("Content-Type", content_type)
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
            self.server.stop_event.wait(0.4)
            self._send_json(200, {"status": "slow-ok"})
            return

        if path == "/error/500":
            self._send_json(500, {"message": "Internal server failure"})
            return

        if path == "/error/invalid-json":
            self._send_raw(200, b"{not-valid-json")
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

        if not isinstance(payload, dict):
            self._send_json(422, {"message": "Payload must be an object"})
            return

        if payload.get("title") == "TRIGGER_422":
            self._send_json(
                422,
                {
                    "message": "Server validation failed",
                    "field_errors": {
                        "title": "Title is rejected by server policy.",
                    },
                },
            )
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
def mock_rest_server() -> Iterator[tuple[_MockRestServer, str]]:
    """Run a local ThreadingHTTPServer in a daemon thread and shut it down cleanly."""
    server = _MockRestServer(("127.0.0.1", 0))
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


def _await_outcome(
    qtbot: QtBot,
    invoke: Callable[[Callable[[Any], None], Callable[[Exception], None]], Any],
    *,
    timeout: int = 3000,
) -> tuple[list[Any], list[Exception]]:
    """Invoke an async REST call and pump the Qt event loop until a callback fires."""
    successes: list[Any] = []
    errors: list[Exception] = []
    invoke(successes.append, errors.append)
    qtbot.waitUntil(lambda: bool(successes or errors), timeout=timeout)
    return successes, errors


def test_remote_item_service_full_crud_lifecycle_async(
    qtbot: QtBot,
    mock_rest_server: tuple[_MockRestServer, str],
) -> None:
    """list, create (201), get (200/404), update, patch, and delete work asynchronously."""
    _server, base_url = mock_rest_server
    client = QtRestClient(base_url=base_url, timeout_ms=2000)
    repo = RestItemRepository(client)
    service = RemoteItemService(
        gateway=repo,
        default_endpoint="/items",
        base_url=base_url,
        timeout_ms=2000,
    )

    # list_items (GET /items)
    list_ok, list_err = _await_outcome(
        qtbot,
        lambda ok, err: service.list_items(ok, err),
    )
    assert list_err == []
    assert len(list_ok) == 1
    initial_items: list[RemoteItemDto] = list_ok[0]
    assert [item.id for item in initial_items] == ["1", "2"]
    assert client.active_request_count == 0

    # create_item (POST /items -> 201)
    create_ok, create_err = _await_outcome(
        qtbot,
        lambda ok, err: service.create_item(
            CreateRemoteItemRequest(
                title="Created Async Item",
                body="Created via QtRestClient",
                category="telemetry",
                status="active",
            ),
            ok,
            err,
        ),
    )
    assert create_err == []
    created: RemoteItemDto = create_ok[0]
    assert created.id == "3"
    assert created.title == "Created Async Item"
    assert created.category == "telemetry"

    # get_item (GET /items/3 -> 200)
    get_ok, get_err = _await_outcome(
        qtbot,
        lambda ok, err: service.get_item("3", ok, err),
    )
    assert get_err == []
    assert get_ok[0].id == "3"
    assert get_ok[0].body == "Created via QtRestClient"

    # get_item missing (GET /items/999 -> 404 -> NotFoundError)
    missing_ok, missing_err = _await_outcome(
        qtbot,
        lambda ok, err: service.get_item("999", ok, err),
    )
    assert missing_ok == []
    assert isinstance(missing_err[0], NotFoundError)

    # update_item (PUT /items/3 -> 200)
    update_ok, update_err = _await_outcome(
        qtbot,
        lambda ok, err: service.update_item(
            UpdateRemoteItemRequest(
                id="3",
                title="Replaced Async Item",
                body="Full PUT replacement",
                category="archive",
                status="archived",
            ),
            ok,
            err,
        ),
    )
    assert update_err == []
    assert update_ok[0].title == "Replaced Async Item"
    assert update_ok[0].status == "archived"

    # patch_item (PATCH /items/3 -> 200)
    patch_ok, patch_err = _await_outcome(
        qtbot,
        lambda ok, err: service.patch_item(
            PatchRemoteItemRequest(id="3", status="flagged"),
            ok,
            err,
        ),
    )
    assert patch_err == []
    assert patch_ok[0].title == "Replaced Async Item"
    assert patch_ok[0].status == "flagged"

    # delete_item (DELETE /items/3 -> 204)
    del_ok, del_err = _await_outcome(
        qtbot,
        lambda ok, err: service.delete_item("3", ok, err),
    )
    assert del_err == []
    assert del_ok == [True]

    # Confirm deleted item now returns NotFoundError
    after_del_ok, after_del_err = _await_outcome(
        qtbot,
        lambda ok, err: service.get_item("3", ok, err),
    )
    assert after_del_ok == []
    assert isinstance(after_del_err[0], NotFoundError)


def test_rest_client_sends_auth_headers_verified_by_server(
    qtbot: QtBot,
    mock_rest_server: tuple[_MockRestServer, str],
) -> None:
    """BearerTokenAuth, ApiKeyAuth, and BasicAuth headers are transmitted to the server."""
    server, base_url = mock_rest_server
    client = QtRestClient(base_url=base_url, timeout_ms=2000)

    # BearerTokenAuth
    client.configure(
        base_url=base_url,
        timeout_ms=2000,
        auth_strategy=BearerTokenAuth(token="token-xyz-999"),
    )
    ok, err = _await_outcome(qtbot, lambda s, e: client.get("/items", s, e))
    assert err == [] and len(ok) == 1
    assert server.captured_requests[-1].headers.get("authorization") == "Bearer token-xyz-999"

    # ApiKeyAuth
    client.configure(
        base_url=base_url,
        timeout_ms=2000,
        auth_strategy=ApiKeyAuth(token="secret-api-key", header_name="X-Custom-API-Key"),
    )
    ok, err = _await_outcome(qtbot, lambda s, e: client.get("/items", s, e))
    assert err == [] and len(ok) == 1
    assert (
        server.captured_requests[-1].headers.get("x-custom-api-key")
        == "secret-api-key"
    )

    # BasicAuth
    client.configure(
        base_url=base_url,
        timeout_ms=2000,
        auth_strategy=BasicAuth(username="operator", password="p@ssword123"),
    )
    ok, err = _await_outcome(qtbot, lambda s, e: client.get("/items", s, e))
    assert err == [] and len(ok) == 1
    expected_b64 = base64.b64encode(b"operator:p@ssword123").decode("ascii")
    assert (
        server.captured_requests[-1].headers.get("authorization")
        == f"Basic {expected_b64}"
    )


def test_rest_client_error_mapping_422_500_and_invalid_json(
    qtbot: QtBot,
    mock_rest_server: tuple[_MockRestServer, str],
) -> None:
    """HTTP 422, HTTP 500, and invalid JSON map to ValidationError and NetworkError."""
    _server, base_url = mock_rest_server
    client = QtRestClient(base_url=base_url, timeout_ms=2000)
    service = RemoteItemService(
        gateway=RestItemRepository(client),
        default_endpoint="/items",
        base_url=base_url,
        timeout_ms=2000,
    )

    # 422 -> ValidationError with field_errors
    val_ok, val_err = _await_outcome(
        qtbot,
        lambda ok, err: service.create_item(
            CreateRemoteItemRequest(title="TRIGGER_422"),
            ok,
            err,
        ),
    )
    assert val_ok == []
    assert isinstance(val_err[0], ValidationError)
    assert val_err[0].field_errors == {
        "title": "Title is rejected by server policy."
    }

    # 500 -> NetworkError(status_code=500)
    err500_ok, err500_err = _await_outcome(
        qtbot,
        lambda ok, err: client.get("/error/500", ok, err),
    )
    assert err500_ok == []
    assert isinstance(err500_err[0], NetworkError)
    assert err500_err[0].status_code == 500
    assert "Internal server failure" in str(err500_err[0])

    # Invalid JSON -> NetworkError
    bad_json_ok, bad_json_err = _await_outcome(
        qtbot,
        lambda ok, err: client.get("/error/invalid-json", ok, err),
    )
    assert bad_json_ok == []
    assert isinstance(bad_json_err[0], NetworkError)
    assert "Invalid JSON" in str(bad_json_err[0])


def test_rest_client_timeout_and_connection_refused(
    qtbot: QtBot,
    mock_rest_server: tuple[_MockRestServer, str],
) -> None:
    """Timeout on /slow yields NetworkError(is_timeout=True) and closed port fails cleanly."""
    _server, base_url = mock_rest_server
    slow_client = QtRestClient(base_url=base_url, timeout_ms=50)

    timeout_ok, timeout_err = _await_outcome(
        qtbot,
        lambda ok, err: slow_client.get("/slow", ok, err),
        timeout=3000,
    )
    assert timeout_ok == []
    assert len(timeout_err) == 1
    assert isinstance(timeout_err[0], NetworkError)
    assert timeout_err[0].is_timeout is True
    assert slow_client.active_request_count == 0

    # Reserve and immediately close an ephemeral port so connection is refused.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        closed_port = probe.getsockname()[1]

    refused_client = QtRestClient(
        base_url=f"http://127.0.0.1:{closed_port}",
        timeout_ms=2000,
    )
    refused_ok, refused_err = _await_outcome(
        qtbot,
        lambda ok, err: refused_client.get("/items", ok, err),
        timeout=3000,
    )
    assert refused_ok == []
    assert len(refused_err) == 1
    assert isinstance(refused_err[0], NetworkError)
    assert refused_err[0].is_timeout is False
    assert refused_client.active_request_count == 0


def test_rest_client_request_cancellation_fires_single_error_callback(
    qtbot: QtBot,
    mock_rest_server: tuple[_MockRestServer, str],
) -> None:
    """handle.cancel() on an in-flight /slow request emits cancelled error once."""
    _server, base_url = mock_rest_server
    client = QtRestClient(base_url=base_url, timeout_ms=2000)

    successes: list[Any] = []
    errors: list[Exception] = []
    handle = client.get("/slow", successes.append, errors.append)
    assert client.active_request_count == 1

    handle.cancel()
    # Pump the Qt event loop briefly to ensure reply.finished does not double-invoke callbacks.
    qtbot.wait(150)

    assert successes == []
    assert len(errors) == 1
    assert isinstance(errors[0], NetworkError)
    assert "cancelled" in str(errors[0]).lower()
    assert handle.is_completed is True
    assert client.active_request_count == 0
