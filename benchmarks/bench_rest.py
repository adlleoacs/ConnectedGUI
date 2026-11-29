"""Round-trip latency benchmarks for RemoteItemService against a local mock REST server."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from typing import Any

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from application.services.remote_item_service import RemoteItemService
from data_access.integrations.rest.client import QtRestClient
from data_access.integrations.rest.repositories.rest_item_repository import RestItemRepository
from tests.integration.test_rest_client import _MockRestServer


@pytest.fixture
def bench_rest_stack(qapp: QApplication) -> Iterator[RemoteItemService]:
    """Spin up a local ThreadingHTTPServer and RemoteItemService for benchmarks."""
    assert qapp is not None
    server = _MockRestServer(("127.0.0.1", 0))
    base_url = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    client = QtRestClient(base_url=base_url, timeout_ms=5000)
    repo = RestItemRepository(client)
    service = RemoteItemService(repo, default_endpoint="/items")
    service.configure(base_url=base_url, timeout_ms=5000)
    try:
        yield service
    finally:
        service.cancel_all()
        server.stop_event.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def _await_rest_call(invoke: Any) -> Any:
    """Pump a QEventLoop with a 5 s safety timer until an async REST callback fires."""
    loop = QEventLoop()
    outcome: dict[str, Any] = {}

    def _on_success(result: Any) -> None:
        outcome["result"] = result
        loop.quit()

    def _on_error(exc: Exception) -> None:
        outcome["error"] = exc
        loop.quit()

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(5000)

    invoke(_on_success, _on_error)
    if "result" not in outcome and "error" not in outcome:
        loop.exec()
    timer.stop()

    if "error" in outcome:
        raise outcome["error"]
    if "result" not in outcome:
        raise TimeoutError("REST benchmark request timed out after 5000 ms")
    return outcome["result"]


def test_bench_rest_list_items_round_trip(
    benchmark: Any,
    bench_rest_stack: RemoteItemService,
) -> None:
    """Measure RemoteItemService.list_items end-to-end round-trip latency."""
    items = benchmark.pedantic(
        lambda: _await_rest_call(bench_rest_stack.list_items),
        rounds=30,
        iterations=1,
    )
    assert len(items) == 2


def test_bench_rest_get_item_round_trip(
    benchmark: Any,
    bench_rest_stack: RemoteItemService,
) -> None:
    """Measure RemoteItemService.get_item end-to-end round-trip latency."""
    item = benchmark.pedantic(
        lambda: _await_rest_call(lambda ok, err: bench_rest_stack.get_item("1", ok, err)),
        rounds=30,
        iterations=1,
    )
    assert item.id == "1"
