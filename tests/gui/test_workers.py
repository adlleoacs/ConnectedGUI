"""GUI and threading tests for BackgroundTaskManager, workers, LocalDataView, and MainWindow."""

from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import threading
import time
from typing import Any

from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import QApplication
import pytest
from pytestqt.qtbot import QtBot

from application.dto.settings_dto import ApplicationSettingsDto
from application.services.record_service import RecordService
from application.workflows.data_sync_workflow import DataSyncWorkflow
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    SqliteRecordRepository,
)
from presentation.views.local_data_view import LocalDataView
from presentation.windows.main_window import MainWindow
from presentation.workers.base_worker import FunctionRunnable, WorkerThreadController
from presentation.workers.task_manager import BackgroundTaskManager


@pytest.fixture
def task_manager() -> Iterator[BackgroundTaskManager]:
    """Provide a BackgroundTaskManager that shuts down cleanly after each test."""
    manager = BackgroundTaskManager()
    try:
        yield manager
    finally:
        manager.shutdown(timeout_ms=5000)


@pytest.fixture
def sqlite_services(
    tmp_path: Path,
) -> tuple[RecordService, DataSyncWorkflow, ApplicationSettingsDto]:
    """Create a migrated file-backed SQLite DB wired to RecordService and DataSyncWorkflow."""
    db_path = tmp_path / "data" / "workers_gui_test.db"
    conn_manager = SqliteConnectionManager(db_path)
    SqliteMigrator(conn_manager).migrate()
    repository = SqliteRecordRepository(conn_manager)
    record_service = RecordService(repository)
    workflow = DataSyncWorkflow(record_service)
    settings_dto = ApplicationSettingsDto(
        app_name="Data Manager",
        app_version="0.1.0",
        database_path=str(db_path),
        rest_base_url="https://api.example.com/v1",
        rest_timeout_ms=5000,
        rest_auth_configured=False,
        log_level="INFO",
        log_file_path=str(tmp_path / "logs" / "datamanager.log"),
    )
    return record_service, workflow, settings_dto


def test_worker_thread_controller_progress_and_result(
    qtbot: QtBot,
    task_manager: BackgroundTaskManager,
) -> None:
    """LongRunningWorker + WorkerThreadController emits progress on GUI thread and cleans up."""
    app = QApplication.instance()
    assert app is not None
    gui_thread = app.thread()

    worker_threads: list[QThread] = []
    progress_events: list[tuple[int, int, str, QThread]] = []
    results: list[tuple[Any, QThread]] = []
    errors: list[Exception] = []
    finished_flags: list[bool] = []

    def _task(
        report_progress: Any,
        is_cancelled: Any,
    ) -> dict[str, int]:
        worker_threads.append(QThread.currentThread())
        for step in range(1, 4):
            assert is_cancelled() is False
            report_progress(step, 3, f"Step {step}/3")
            time.sleep(0.01)
        return {"processed": 3}

    controller = task_manager.start_long_task(
        _task,
        on_progress=lambda cur, total, msg: progress_events.append(
            (cur, total, msg, QThread.currentThread())
        ),
        on_result=lambda res: results.append((res, QThread.currentThread())),
        on_error=errors.append,
        on_finished=lambda: finished_flags.append(True),
    )

    assert isinstance(controller, WorkerThreadController)
    assert task_manager.active_long_task_count() == 1

    qtbot.waitUntil(
        lambda: len(finished_flags) == 1 and task_manager.active_long_task_count() == 0,
        timeout=3000,
    )

    assert errors == []
    assert len(worker_threads) == 1
    assert worker_threads[0] is not gui_thread
    assert [(c, t, m) for c, t, m, _ in progress_events] == [
        (1, 3, "Step 1/3"),
        (2, 3, "Step 2/3"),
        (3, 3, "Step 3/3"),
    ]
    assert all(thread is gui_thread for _, _, _, thread in progress_events)
    assert results == [({"processed": 3}, gui_thread)]
    assert task_manager.active_long_task_count() == 0


def test_worker_thread_controller_cancellation(
    qtbot: QtBot,
    task_manager: BackgroundTaskManager,
) -> None:
    """controller.cancel() and task_manager.cancel_all() cancel cooperatively and emit cancelled."""
    started_event = threading.Event()
    cancelled_results: list[Any] = []
    finished_results: list[Any] = []
    errors: list[Exception] = []
    finished_flags: list[bool] = []

    def _cooperative_loop(
        report_progress: Any,
        is_cancelled: Any,
    ) -> int:
        started_event.set()
        completed = 0
        for idx in range(1, 500):
            if is_cancelled():
                break
            completed = idx
            report_progress(idx, 500, f"Working {idx}")
            time.sleep(0.01)
        return completed

    controller = task_manager.start_long_task(
        _cooperative_loop,
        on_result=finished_results.append,
        on_cancelled=cancelled_results.append,
        on_error=errors.append,
        on_finished=lambda: finished_flags.append(True),
    )

    qtbot.waitUntil(started_event.is_set, timeout=2000)
    controller.cancel()
    assert controller.is_cancelled is True

    qtbot.waitUntil(
        lambda: len(finished_flags) == 1 and task_manager.active_long_task_count() == 0,
        timeout=3000,
    )

    assert finished_results == []
    assert errors == []
    assert len(cancelled_results) == 1
    assert cancelled_results[0] < 500

    # Also verify task_manager.cancel_all() cancels an active task cleanly.
    started_event_2 = threading.Event()
    cancelled_2: list[Any] = []
    finished_2: list[bool] = []

    def _cooperative_loop_2(
        _report_progress: Any,
        is_cancelled: Any,
    ) -> str:
        started_event_2.set()
        while not is_cancelled():
            time.sleep(0.01)
        return "stopped"

    task_manager.start_long_task(
        _cooperative_loop_2,
        on_cancelled=cancelled_2.append,
        on_finished=lambda: finished_2.append(True),
    )
    qtbot.waitUntil(started_event_2.is_set, timeout=2000)
    task_manager.cancel_all()

    qtbot.waitUntil(
        lambda: len(finished_2) == 1 and task_manager.active_long_task_count() == 0,
        timeout=3000,
    )
    assert cancelled_2 == ["stopped"]


def test_worker_thread_controller_exception_emits_failed(
    qtbot: QtBot,
    task_manager: BackgroundTaskManager,
) -> None:
    """Worker exceptions emit failed on GUI thread without leaving hanging threads."""
    results: list[Any] = []
    cancelled: list[Any] = []
    errors: list[Exception] = []
    finished_flags: list[bool] = []

    def _failing_task(_report_progress: Any, _is_cancelled: Any) -> None:
        raise RuntimeError("boom in background worker")

    controller = task_manager.start_long_task(
        _failing_task,
        on_result=results.append,
        on_cancelled=cancelled.append,
        on_error=errors.append,
        on_finished=lambda: finished_flags.append(True),
    )

    qtbot.waitUntil(
        lambda: len(finished_flags) == 1 and task_manager.active_long_task_count() == 0,
        timeout=3000,
    )

    assert results == []
    assert cancelled == []
    assert len(errors) == 1
    assert isinstance(errors[0], RuntimeError)
    assert "boom in background worker" in str(errors[0])
    assert controller.wait(2000) is True
    assert task_manager.active_long_task_count() == 0


def test_background_task_manager_pool_runnable_success_and_error(
    qtbot: QtBot,
    task_manager: BackgroundTaskManager,
) -> None:
    """run_in_pool handles return values and exceptions and decrements active_pool_task_count."""
    app = QApplication.instance()
    assert app is not None
    gui_thread = app.thread()

    gate = threading.Event()
    pool_threads: list[QThread] = []
    success_results: list[tuple[int, QThread]] = []
    success_errors: list[Exception] = []
    success_finished: list[bool] = []

    def _compute() -> int:
        pool_threads.append(QThread.currentThread())
        gate.wait(timeout=2.0)
        return 42

    runnable = task_manager.run_in_pool(
        _compute,
        on_success=lambda val: success_results.append((val, QThread.currentThread())),
        on_error=success_errors.append,
        on_finished=lambda: success_finished.append(True),
    )
    assert isinstance(runnable, FunctionRunnable)
    assert task_manager.active_pool_task_count() == 1
    gate.set()

    qtbot.waitUntil(
        lambda: len(success_finished) == 1 and task_manager.active_pool_task_count() == 0,
        timeout=3000,
    )
    assert success_errors == []
    assert len(pool_threads) == 1
    assert pool_threads[0] is not gui_thread
    assert success_results == [(42, gui_thread)]

    # Failing pool runnable
    fail_results: list[Any] = []
    fail_errors: list[tuple[Exception, QThread]] = []
    fail_finished: list[bool] = []

    def _fail() -> None:
        raise ValueError("pool task failed")

    task_manager.run_in_pool(
        _fail,
        on_success=fail_results.append,
        on_error=lambda exc: fail_errors.append((exc, QThread.currentThread())),
        on_finished=lambda: fail_finished.append(True),
    )

    qtbot.waitUntil(
        lambda: len(fail_finished) == 1 and task_manager.active_pool_task_count() == 0,
        timeout=3000,
    )
    assert fail_results == []
    assert len(fail_errors) == 1
    assert isinstance(fail_errors[0][0], ValueError)
    assert "pool task failed" in str(fail_errors[0][0])
    assert fail_errors[0][1] is gui_thread
    assert task_manager.active_pool_task_count() == 0


def test_local_data_view_async_sample_generation_export_and_async_reload(
    qtbot: QtBot,
    tmp_path: Path,
    task_manager: BackgroundTaskManager,
    sqlite_services: tuple[RecordService, DataSyncWorkflow, ApplicationSettingsDto],
) -> None:
    """LocalDataView runs async sample generation, async page reload, and async JSON export."""
    record_service, workflow, _settings = sqlite_services
    view = LocalDataView(
        record_service=record_service,
        data_sync_workflow=workflow,
        confirm_delete=False,
        task_manager=task_manager,
    )
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)

    busy_events: list[tuple[bool, str, int | None, bool]] = []
    errors: list[tuple[str, str]] = []
    status_messages: list[str] = []
    view.busy_state_changed.connect(
        lambda busy, msg, prog, cancel: busy_events.append((busy, msg, prog, cancel))
    )
    view.error_occurred.connect(lambda title, msg: errors.append((title, msg)))
    view.status_message_requested.connect(lambda msg, _ms: status_messages.append(msg))

    # 1. Async sample generation (600 records across 3 chunks of 250)
    gen_controller = view.generate_sample_data_async(600)
    assert gen_controller is not None
    assert task_manager.active_long_task_count() == 1

    qtbot.waitUntil(
        lambda: (
            task_manager.active_long_task_count() == 0
            and busy_events[-1][0] is False
            and record_service.get_total_count() == 600
        ),
        timeout=5000,
    )

    assert errors == []
    determinate_updates = [
        prog for busy, _msg, prog, cancel in busy_events if busy and prog is not None and cancel
    ]
    assert len(determinate_updates) >= 2
    assert 100 in determinate_updates
    assert view.table_model.rowCount() == 50
    assert view.page_label.text() == "Page 1 of 12 (600 total)"

    # 2. Async page reload via QThreadPool
    view._current_page = 2  # Navigate to page 2 and reload asynchronously
    runnable = view.load_page_async()
    assert runnable is not None

    qtbot.waitUntil(
        lambda: (
            task_manager.active_pool_task_count() == 0
            and view.page_label.text() == "Page 2 of 12 (600 total)"
        ),
        timeout=3000,
    )
    assert view.table_model.rowCount() == 50

    # 3. Async JSON export
    busy_events.clear()
    export_path = tmp_path / "export.json"
    export_controller = view.export_json_async(export_path)
    assert export_controller is not None

    qtbot.waitUntil(
        lambda: (
            task_manager.active_long_task_count() == 0
            and busy_events[-1][0] is False
            and export_path.exists()
        ),
        timeout=5000,
    )

    assert errors == []
    exported_payload = json.loads(export_path.read_text(encoding="utf-8"))
    assert isinstance(exported_payload, list)
    assert len(exported_payload) == 600
    assert {"code", "title", "category", "status", "priority"}.issubset(
        exported_payload[0].keys()
    )
    assert f"Exported 600 records to {export_path.name}." in status_messages


def test_local_data_view_cancel_sample_generation_and_window_shutdown(
    qtbot: QtBot,
    sqlite_services: tuple[RecordService, DataSyncWorkflow, ApplicationSettingsDto],
) -> None:
    """Cancelling via status indicator stops sample generation and MainWindow closes cleanly."""
    record_service, workflow, settings_dto = sqlite_services
    window = MainWindow(
        settings_dto,
        persist_window_state=False,
        record_service=record_service,
        data_sync_workflow=workflow,
    )
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    assert window.navigate_to("local_data") is True
    local_view = window.stacked_widget.currentWidget()
    assert isinstance(local_view, LocalDataView)

    controller = local_view.generate_sample_data_async(5000)
    assert controller is not None
    token = controller.token
    assert token is not None
    cancelled_counts: list[int] = []
    controller.cancelled.connect(cancelled_counts.append)
    assert window.task_manager.active_long_task_count() == 1
    assert window.status_indicator.cancel_button.isVisible() is True

    # Cancel via the status indicator's Cancel button (emits cancel_requested -> task_manager.cancel_all)
    qtbot.mouseClick(window.status_indicator.cancel_button, Qt.MouseButton.LeftButton)
    assert token.is_cancelled() is True

    qtbot.waitUntil(
        lambda: (
            window.task_manager.active_long_task_count() == 0
            and not window.status_indicator.progress_bar.isVisible()
        ),
        timeout=5000,
    )

    assert token.is_cancelled() is True
    assert len(cancelled_counts) == 1
    assert record_service.get_total_count() < 5000

    # Start another large background generation and close MainWindow immediately.
    controller_2 = local_view.generate_sample_data_async(5000)
    assert controller_2 is not None
    assert window.task_manager.active_long_task_count() == 1

    closed = window.close()
    assert closed is True
    assert window.task_manager.active_long_task_count() == 0
    assert window.task_manager.active_pool_task_count() == 0
