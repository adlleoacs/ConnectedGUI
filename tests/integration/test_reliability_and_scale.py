"""Reliability, concurrency, fault-resilience, and scale integration tests."""

from __future__ import annotations

import json
import socket
import sys
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest
from pytestqt.qtbot import QtBot

from application.dto.record_dto import CreateRecordRequest, RecordQuery
from application.dto.settings_dto import ApplicationSettingsDto
from application.exceptions import ConflictError, DatabaseError, NetworkError, NotFoundError
from application.services.record_service import RecordService
from application.services.remote_item_service import RemoteItemService
from application.workflows.data_sync_workflow import DataSyncWorkflow
from data_access.integrations.rest.client import QtRestClient
from data_access.integrations.rest.repositories.rest_item_repository import (
    RestItemRepository,
)
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    SqliteRecordRepository,
)
from infrastructure.dependency_container import DependencyContainer
from infrastructure.error_handling import install_exception_hook
from presentation.models.record_table_model import RecordTableModel
from presentation.windows.main_window import MainWindow


class _FailureRestServer(ThreadingHTTPServer):
    """Local HTTP server returning specific HTTP error codes and malformed bodies."""

    allow_reuse_address = True
    daemon_threads = True


class _FailureRestHandler(BaseHTTPRequestHandler):
    """HTTP handler serving 401, 403, 404, 503, and malformed JSON responses."""

    def log_message(self, format: str, *args: object) -> None:
        """Silence standard HTTP server logs during test execution."""

    def _send_raw(
        self,
        status_code: int,
        raw: bytes,
        *,
        content_type: str = "application/json",
    ) -> None:
        self.send_response(status_code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if raw:
            self.wfile.write(raw)

    def _send_json(self, status_code: int, payload: Any) -> None:
        self._send_raw(status_code, json.dumps(payload).encode("utf-8"))

    def do_GET(self) -> None:
        path = urlparse(self.path).path

        if path == "/error/401":
            self._send_json(401, {"detail": "Authentication credentials were invalid."})
            return

        if path == "/error/403":
            self._send_json(403, {"detail": "You do not have permission to access this resource."})
            return

        if path == "/error/404":
            self._send_json(404, {"detail": "Requested resource does not exist."})
            return

        if path == "/error/503":
            self._send_json(503, {"message": "Upstream service temporarily unavailable."})
            return

        if path == "/error/malformed":
            self._send_raw(
                200, b"<html><body>Not valid JSON</body></html>", content_type="text/html"
            )
            return

        self._send_json(404, {"detail": f"Endpoint '{path}' not found."})


@pytest.fixture
def failure_rest_server() -> Iterator[str]:
    """Run a local failure-mode ThreadingHTTPServer and shut it down cleanly."""
    server = _FailureRestServer(("127.0.0.1", 0), _FailureRestHandler)
    host, port = server.server_address
    base_url = f"http://{host}:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield base_url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def _await_rest_error(
    qtbot: QtBot,
    invoke: Callable[[Callable[[Any], None], Callable[[Exception], None]], Any],
    *,
    timeout: int = 3000,
) -> Exception:
    """Invoke an async REST operation and assert it completes with a single error."""
    successes: list[Any] = []
    errors: list[Exception] = []
    invoke(successes.append, errors.append)
    qtbot.waitUntil(lambda: bool(successes or errors), timeout=timeout)
    assert successes == []
    assert len(errors) == 1
    return errors[0]


def test_large_dataset_5000_records_pagination_search_and_export(tmp_path: Path) -> None:
    """5,200 records support pagination, filtered search, JSON export, and model fetchMore."""
    db_path = tmp_path / "data" / "scale_5200.db"
    manager = SqliteConnectionManager(db_path)
    try:
        SqliteMigrator(manager).migrate()
        repository = SqliteRecordRepository(manager)
        service = RecordService(repository)
        workflow = DataSyncWorkflow(service)

        inserted = workflow.generate_sample_records(5200, chunk_size=500)
        assert inserted == 5200
        assert service.get_total_count() == 5200

        # Pagination: 5,200 / 100 = 52 pages
        page1 = service.list_records(RecordQuery(page=1, page_size=100))
        assert len(page1.items) == 100
        assert page1.total_count == 5200
        assert page1.total_pages == 52
        assert page1.page == 1

        page52 = service.list_records(RecordQuery(page=52, page_size=100))
        assert len(page52.items) == 100
        assert page52.total_count == 5200
        assert page52.total_pages == 52
        assert page52.page == 52
        assert page52.items[0].id > page1.items[-1].id

        # Filtered search across 5,200 records
        filtered = service.list_records(
            RecordQuery(
                search_text="Sample Record #10",
                category="Engineering",
                status="active",
                page=1,
                page_size=100,
            )
        )
        assert filtered.total_count >= 1
        assert all(
            item.category == "Engineering"
            and item.status == "active"
            and "Sample Record #10" in item.title
            for item in filtered.items
        )

        # Streaming JSON export of all 5,200 records
        export_path = tmp_path / "all_5200.json"
        exported = workflow.export_records_to_json(export_path)
        assert exported == 5200
        payload = json.loads(export_path.read_text(encoding="utf-8"))
        assert isinstance(payload, list)
        assert len(payload) == 5200
        assert len({entry["code"] for entry in payload}) == 5200

        # Incremental RecordTableModel loading across 1,000 rows (200 -> 400 -> 600 -> 800 -> 1000)
        batch_one = service.list_records(RecordQuery(page=1, page_size=500)).items
        batch_two = service.list_records(RecordQuery(page=2, page_size=500)).items
        records_1000 = [*batch_one, *batch_two]
        assert len(records_1000) == 1000

        model = RecordTableModel()
        model.set_records(records_1000, batch_size=200)
        assert model.total_buffered_count() == 1000
        assert model.rowCount() == 200
        assert model.canFetchMore() is True

        expected_counts = [400, 600, 800, 1000]
        for expected in expected_counts:
            model.fetchMore()
            assert model.rowCount() == expected

        assert model.canFetchMore() is False
    finally:
        manager.close()


def test_concurrent_sqlite_reads_and_writes_under_wal(tmp_path: Path) -> None:
    """3 writer threads and 3 reader threads operate concurrently under WAL without lock errors."""
    db_path = tmp_path / "data" / "wal_concurrency.db"
    manager = SqliteConnectionManager(db_path)
    try:
        SqliteMigrator(manager).migrate()
        with manager.connect() as conn:
            mode_row = conn.execute("PRAGMA journal_mode;").fetchone()
            assert mode_row is not None
            assert str(mode_row[0]).lower() == "wal"

        seed_service = RecordService(SqliteRecordRepository(manager))
        seed_service.bulk_create_records(
            [
                CreateRecordRequest(
                    code=f"SEED-{idx:03d}",
                    title=f"Seed Record {idx}",
                    category="Baseline",
                )
                for idx in range(5)
            ]
        )

        writers_count = 3
        records_per_writer = 25

        def _writer(writer_id: int) -> int:
            service = RecordService(SqliteRecordRepository(manager))
            for idx in range(records_per_writer):
                service.create_record(
                    CreateRecordRequest(
                        code=f"CONC-W{writer_id}-{idx:03d}",
                        title=f"Concurrent Writer {writer_id} Item {idx}",
                        category="Concurrency",
                        status="active",
                        priority=(idx % 4) + 1,
                    )
                )
            return records_per_writer

        def _reader(_reader_id: int) -> int:
            service = RecordService(SqliteRecordRepository(manager))
            last_total = 0
            for _ in range(30):
                paged = service.list_records(RecordQuery(page=1, page_size=25))
                total = service.get_total_count()
                assert total >= 5
                assert paged.total_count >= 5
                last_total = total
            return last_total

        with ThreadPoolExecutor(max_workers=6) as executor:
            writer_futures = [executor.submit(_writer, wid) for wid in range(writers_count)]
            reader_futures = [executor.submit(_reader, rid) for rid in range(3)]
            written_counts = [future.result() for future in writer_futures]
            read_totals = [future.result() for future in reader_futures]

        assert sum(written_counts) == writers_count * records_per_writer
        assert all(total >= 5 for total in read_totals)
        assert seed_service.get_total_count() == 5 + (writers_count * records_per_writer)
    finally:
        manager.close()


def test_sqlite_fault_resilience_rollback_and_invalid_path(tmp_path: Path) -> None:
    """Invalid DB path raises DatabaseError and duplicate bulk inserts roll back atomically."""
    # 1. Invalid/unwritable DB path (directory path instead of file)
    dir_as_db = tmp_path / "not_a_database_file"
    dir_as_db.mkdir()
    bad_manager = SqliteConnectionManager(dir_as_db)
    with pytest.raises(DatabaseError), bad_manager.connect():
        pass

    # 2. Transactional rollback on duplicate code in bulk_create_records
    db_path = tmp_path / "data" / "fault_rollback.db"
    manager = SqliteConnectionManager(db_path)
    try:
        SqliteMigrator(manager).migrate()
        repository = SqliteRecordRepository(manager)
        service = RecordService(repository)

        service.bulk_create_records(
            [
                CreateRecordRequest(code="BASE-001", title="Base One", category="Core"),
                CreateRecordRequest(code="BASE-002", title="Base Two", category="Core"),
            ]
        )
        assert service.get_total_count() == 2

        # Duplicate within bulk request raises ConflictError with zero partial writes.
        with pytest.raises(ConflictError):
            service.bulk_create_records(
                [
                    CreateRecordRequest(code="BATCH-DUP-1", title="Valid First", category="Core"),
                    CreateRecordRequest(
                        code="BATCH-DUP-1", title="Duplicate Second", category="Core"
                    ),
                ]
            )
        assert service.get_total_count() == 2
        assert repository.get_by_code("BATCH-DUP-1") is None

        # Mid-batch collision against persisted SQLite row rolls back the entire transaction.
        with pytest.raises(ConflictError):
            service.bulk_create_records(
                [
                    CreateRecordRequest(
                        code="ROLLBACK-1", title="Should Roll Back 1", category="Core"
                    ),
                    CreateRecordRequest(
                        code="ROLLBACK-2", title="Should Roll Back 2", category="Core"
                    ),
                    CreateRecordRequest(
                        code="BASE-001", title="Collides With Existing", category="Core"
                    ),
                ]
            )
        assert service.get_total_count() == 2
        assert repository.get_by_code("ROLLBACK-1") is None
        assert repository.get_by_code("ROLLBACK-2") is None
    finally:
        manager.close()


def test_rest_failure_modes_401_403_404_503_malformed_and_connection_refused(
    qtbot: QtBot,
    failure_rest_server: str,
) -> None:
    """HTTP 401, 403, 404, 503, malformed JSON, and connection refused map cleanly."""
    client = QtRestClient(base_url=failure_rest_server, timeout_ms=2000)
    service = RemoteItemService(
        gateway=RestItemRepository(client),
        default_endpoint="/items",
        base_url=failure_rest_server,
        timeout_ms=2000,
    )

    # 401 Unauthorized -> NetworkError(status_code=401)
    err_401 = _await_rest_error(
        qtbot,
        lambda ok, err: service.list_items(ok, err, endpoint="/error/401"),
    )
    assert isinstance(err_401, NetworkError)
    assert err_401.status_code == 401
    assert "Authentication credentials" in str(err_401)

    # 403 Forbidden -> NetworkError(status_code=403)
    err_403 = _await_rest_error(
        qtbot,
        lambda ok, err: service.list_items(ok, err, endpoint="/error/403"),
    )
    assert isinstance(err_403, NetworkError)
    assert err_403.status_code == 403
    assert "permission" in str(err_403).lower()

    # 404 Not Found -> NotFoundError
    err_404 = _await_rest_error(
        qtbot,
        lambda ok, err: service.list_items(ok, err, endpoint="/error/404"),
    )
    assert isinstance(err_404, NotFoundError)
    assert "does not exist" in str(err_404)

    # 503 Service Unavailable -> NetworkError(status_code=503)
    err_503 = _await_rest_error(
        qtbot,
        lambda ok, err: service.list_items(ok, err, endpoint="/error/503"),
    )
    assert isinstance(err_503, NetworkError)
    assert err_503.status_code == 503
    assert "temporarily unavailable" in str(err_503)

    # Malformed non-JSON payload -> NetworkError
    err_malformed = _await_rest_error(
        qtbot,
        lambda ok, err: service.list_items(ok, err, endpoint="/error/malformed"),
    )
    assert isinstance(err_malformed, NetworkError)
    assert "invalid json" in str(err_malformed).lower()
    assert client.active_request_count == 0

    # Connection refused on closed ephemeral port -> NetworkError(is_timeout=False)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        closed_port = probe.getsockname()[1]

    refused_client = QtRestClient(
        base_url=f"http://127.0.0.1:{closed_port}",
        timeout_ms=2000,
    )
    refused_service = RemoteItemService(
        gateway=RestItemRepository(refused_client),
        default_endpoint="/items",
        base_url=f"http://127.0.0.1:{closed_port}",
        timeout_ms=2000,
    )
    err_refused = _await_rest_error(
        qtbot,
        lambda ok, err: refused_service.list_items(ok, err),
    )
    assert isinstance(err_refused, NetworkError)
    assert err_refused.is_timeout is False
    assert err_refused.status_code is None
    assert refused_client.active_request_count == 0


def test_exception_hook_integrates_with_main_window_error_display(
    qtbot: QtBot,
    container: DependencyContainer,
) -> None:
    """install_exception_hook logs uncaught exceptions to datamanager.log and MainWindow."""
    log_file = container.config.logging.log_dir / container.config.logging.filename
    settings_dto = ApplicationSettingsDto(
        app_name=container.config.app_name,
        app_version=container.config.app_version,
        database_path=str(container.config.database.path),
        rest_base_url=container.config.rest_api.base_url,
        rest_timeout_ms=container.config.rest_api.timeout_ms,
        rest_auth_configured=False,
        log_level=container.config.logging.level,
        log_file_path=str(log_file),
    )
    window = MainWindow(
        settings_dto,
        persist_window_state=False,
        record_service=container.record_service,
        data_sync_workflow=container.data_sync_workflow,
    )
    qtbot.addWidget(window)

    previous_hook = install_exception_hook(
        container.logger,
        on_error=lambda title, msg: window.show_error(title, msg, modal=False),
    )
    try:
        try:
            raise RuntimeError("Simulated unhandled crash")
        except RuntimeError as exc:
            exc_type, exc_value, exc_tb = sys.exc_info()
            assert exc_type is not None
            assert exc_value is exc
            with qtbot.waitSignal(window.error_displayed, timeout=1000) as blocker:
                sys.excepthook(exc_type, exc_value, exc_tb)

        assert blocker.args == ["Unexpected Application Error", "Simulated unhandled crash"]
        assert window.statusBar().currentMessage() == "Error: Simulated unhandled crash"

        for handler in container.logger.handlers:
            handler.flush()

        assert log_file.exists()
        log_contents = log_file.read_text(encoding="utf-8")
        assert "Unhandled application exception" in log_contents
        assert "Simulated unhandled crash" in log_contents
    finally:
        sys.excepthook = previous_hook
        window.close()
