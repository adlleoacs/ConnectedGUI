"""GUI-thread responsiveness benchmarks using a 10 ms QTimer heartbeat."""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QThreadPool, QTimer
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from application.dto.settings_dto import ApplicationSettingsDto
from application.services.record_service import RecordService
from application.services.remote_item_service import RemoteItemService
from application.services.scene_projection_service import SceneProjectionService
from application.workflows.data_sync_workflow import DataSyncWorkflow
from benchmarks.conftest import make_record_requests
from data_access.integrations.rest.client import QtRestClient
from data_access.integrations.rest.repositories.rest_item_repository import RestItemRepository
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    SqliteRecordRepository,
)
from presentation.views.local_data_view import LocalDataView
from presentation.views.rest_api_view import RestApiView
from presentation.views.visualization_3d_view import Visualization3DView
from presentation.workers.task_manager import BackgroundTaskManager
from tests.integration.test_rest_client import _MockRestServer


def _measure_with_heartbeat(
    qtbot: QtBot,
    action: Callable[[], object],
    is_done: Callable[[], bool],
    *,
    task_manager: BackgroundTaskManager | None = None,
    timeout_ms: int = 15000,
) -> dict[str, float | int]:
    """Execute an async GUI operation while recording 10 ms heartbeat loop gaps."""
    gaps_ms: list[float] = []
    peak_threads = QThreadPool.globalInstance().activeThreadCount()
    if task_manager is not None:
        peak_threads = max(
            peak_threads,
            task_manager.thread_pool.activeThreadCount(),
            task_manager.active_long_task_count() + task_manager.active_pool_task_count(),
        )
    last_tick = time.perf_counter()

    timer = QTimer()
    timer.setInterval(10)

    def _on_tick() -> None:
        nonlocal last_tick, peak_threads
        now = time.perf_counter()
        gaps_ms.append((now - last_tick) * 1000.0)
        last_tick = now
        cur_threads = QThreadPool.globalInstance().activeThreadCount()
        if task_manager is not None:
            cur_threads = max(
                cur_threads,
                task_manager.thread_pool.activeThreadCount(),
                task_manager.active_long_task_count() + task_manager.active_pool_task_count(),
            )
        peak_threads = max(peak_threads, cur_threads)

    timer.timeout.connect(_on_tick)
    start = time.perf_counter()
    timer.start()
    try:
        action()
        qtbot.waitUntil(is_done, timeout=timeout_ms)
    finally:
        timer.stop()
    duration_ms = (time.perf_counter() - start) * 1000.0

    if not gaps_ms:
        gaps_ms.append(duration_ms)
    sorted_gaps = sorted(gaps_ms)
    p95_idx = min(len(sorted_gaps) - 1, max(0, math.ceil(0.95 * len(sorted_gaps)) - 1))
    return {
        "max_gap_ms": round(max(sorted_gaps), 2),
        "p95_gap_ms": round(sorted_gaps[p95_idx], 2),
        "peak_active_threads": peak_threads,
        "duration_ms": round(duration_ms, 2),
    }


def _record_extra_info(benchmark: Any, samples: list[dict[str, float | int]]) -> None:
    """Store aggregated heartbeat metrics into pytest-benchmark extra_info."""
    if not samples:
        return
    benchmark.extra_info["max_gap_ms"] = max(float(s["max_gap_ms"]) for s in samples)
    benchmark.extra_info["p95_gap_ms"] = round(max(float(s["p95_gap_ms"]) for s in samples), 2)
    benchmark.extra_info["peak_active_threads"] = max(
        int(s["peak_active_threads"]) for s in samples
    )
    benchmark.extra_info["avg_duration_ms"] = round(
        sum(float(s["duration_ms"]) for s in samples) / len(samples),
        2,
    )


@pytest.fixture
def mock_rest_endpoint(
    qapp: QApplication,
) -> Iterator[tuple[ApplicationSettingsDto, RemoteItemService]]:
    """Provide a local mock REST server and RemoteItemService."""
    assert qapp is not None
    server = _MockRestServer(("127.0.0.1", 0))
    base_url = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    client = QtRestClient(base_url=base_url, timeout_ms=5000)
    service = RemoteItemService(RestItemRepository(client), default_endpoint="/items")
    service.configure(base_url=base_url, timeout_ms=5000)
    settings = ApplicationSettingsDto(
        app_name="Data Manager",
        app_version="0.1.0",
        database_path="/tmp/bench_unused.db",
        rest_base_url=base_url,
        rest_timeout_ms=5000,
        rest_auth_configured=False,
        log_level="INFO",
        log_file_path="/tmp/bench_unused.log",
    )
    try:
        yield settings, service
    finally:
        service.cancel_all()
        server.stop_event.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_bench_gui_local_data_async_generate_5k(
    benchmark: Any,
    qtbot: QtBot,
    tmp_path: Path,
    bench_task_manager: BackgroundTaskManager,
) -> None:
    """Measure GUI-thread responsiveness during LocalDataView async generation of 5k records."""
    samples: list[dict[str, float | int]] = []
    run_idx = 0

    def _run() -> None:
        nonlocal run_idx
        run_idx += 1
        manager = SqliteConnectionManager(tmp_path / f"gui_gen_{run_idx}.db")
        SqliteMigrator(manager).migrate()
        record_service = RecordService(SqliteRecordRepository(manager))
        workflow = DataSyncWorkflow(record_service)
        view = LocalDataView(
            record_service,
            workflow,
            task_manager=bench_task_manager,
            confirm_delete=False,
        )
        qtbot.addWidget(view)

        done_flag = False

        def _on_busy(is_busy: bool, _msg: str, _pct: object, _cancellable: bool) -> None:
            nonlocal done_flag
            if not is_busy:
                done_flag = True

        view.busy_state_changed.connect(_on_busy)
        try:
            metrics = _measure_with_heartbeat(
                qtbot,
                lambda: view.generate_sample_data_async(5000),
                lambda: (
                    done_flag
                    and bench_task_manager.active_long_task_count() == 0
                    and bench_task_manager.active_pool_task_count() == 0
                ),
                task_manager=bench_task_manager,
            )
            samples.append(metrics)
            assert record_service.get_total_count() == 5000
        finally:
            bench_task_manager.shutdown(timeout_ms=5000)
            view.close()
            manager.close()

    benchmark.pedantic(_run, rounds=3, iterations=1)
    _record_extra_info(benchmark, samples)


def test_bench_gui_rest_api_fetch(
    benchmark: Any,
    qtbot: QtBot,
    mock_rest_endpoint: tuple[ApplicationSettingsDto, RemoteItemService],
) -> None:
    """Measure GUI-thread responsiveness during RestApiView.fetch_items()."""
    settings_dto, remote_service = mock_rest_endpoint
    view = RestApiView(settings_dto, remote_service, confirm_delete=False)
    qtbot.addWidget(view)
    samples: list[dict[str, float | int]] = []

    def _run() -> None:
        metrics = _measure_with_heartbeat(
            qtbot,
            view.fetch_items,
            lambda: not view.has_active_request(),
        )
        samples.append(metrics)
        assert view.table_model.rowCount() == 2

    benchmark.pedantic(_run, rounds=3, iterations=1)
    _record_extra_info(benchmark, samples)


def test_bench_gui_visualization_3d_async_refresh(
    benchmark: Any,
    qtbot: QtBot,
    tmp_path: Path,
    bench_task_manager: BackgroundTaskManager,
) -> None:
    """Measure GUI responsiveness during Visualization3DView.refresh_async() on a 5k-row DB."""
    manager = SqliteConnectionManager(tmp_path / "gui_3d_5k.db")
    SqliteMigrator(manager).migrate()
    record_service = RecordService(SqliteRecordRepository(manager))
    record_service.bulk_create_records(make_record_requests(5000, prefix="V3D"))

    view = Visualization3DView(
        scene_service=SceneProjectionService(record_service),
        task_manager=bench_task_manager,
    )
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)
    qtbot.waitUntil(lambda: view.quick_widget.status() == QQuickWidget.Status.Ready, timeout=5000)

    samples: list[dict[str, float | int]] = []

    def _run() -> None:
        done_flag = False

        def _on_busy(is_busy: bool, _msg: str, _pct: object, _cancellable: bool) -> None:
            nonlocal done_flag
            if not is_busy:
                done_flag = True

        view.busy_state_changed.connect(_on_busy)
        try:
            metrics = _measure_with_heartbeat(
                qtbot,
                view.refresh_async,
                lambda: (
                    done_flag
                    and bench_task_manager.active_long_task_count() == 0
                    and bench_task_manager.active_pool_task_count() == 0
                ),
                task_manager=bench_task_manager,
            )
            samples.append(metrics)
        finally:
            view.busy_state_changed.disconnect(_on_busy)

    try:
        benchmark.pedantic(_run, rounds=3, iterations=1)
        _record_extra_info(benchmark, samples)
        assert view.objects_model.rowCount() > 0
    finally:
        bench_task_manager.shutdown(timeout_ms=5000)
        view.close()
        manager.close()
