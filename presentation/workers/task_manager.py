"""Central manager for QThreadPool runnables and dedicated QThread workers."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QMetaObject, QObject, QThreadPool, SignalInstance

from presentation.workers.base_worker import (
    CancellationToken,
    FunctionRunnable,
    LongRunningWorker,
    WorkerThreadController,
)

_logger = logging.getLogger("datamanager.workers")


def _connect_scoped(
    signal: SignalInstance,
    slot: Callable[..., Any],
    context: QObject | None,
) -> tuple[QMetaObject.Connection, QMetaObject.Connection | None]:
    """Connect signal to slot and auto-disconnect if context is destroyed."""
    conn = signal.connect(slot)
    if context is None:
        return conn, None
    destroy_conn = context.destroyed.connect(lambda _obj=None, c=conn: QObject.disconnect(c))
    return conn, destroy_conn


class BackgroundTaskManager(QObject):
    """Coordinates background QThreadPool tasks and cancellable QThread workers."""

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        min_threads: int = 2,
    ) -> None:
        super().__init__(parent)
        self._thread_pool = QThreadPool(self)
        if self._thread_pool.maxThreadCount() < min_threads:
            self._thread_pool.setMaxThreadCount(min_threads)

        self._active_long_tasks: set[WorkerThreadController] = set()
        self._active_pool_tasks: set[FunctionRunnable] = set()
        self._unfinished_tasks: set[WorkerThreadController | FunctionRunnable] = set()

    @property
    def thread_pool(self) -> QThreadPool:
        """Return the managed QThreadPool instance."""
        return self._thread_pool

    def run_in_pool(
        self,
        fn: Callable[[], Any],
        on_success: Callable[[Any], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        on_finished: Callable[[], None] | None = None,
        *,
        context: QObject | None = None,
    ) -> FunctionRunnable:
        """Submit a short-lived callable to QThreadPool and retain references until completion."""
        runnable = FunctionRunnable(fn)
        destroy_conns: list[QMetaObject.Connection] = []

        if on_success is not None:
            _, d_conn = _connect_scoped(runnable.signals.result_ready, on_success, context)
            if d_conn is not None:
                destroy_conns.append(d_conn)
        if on_error is not None:
            _, d_conn = _connect_scoped(runnable.signals.failed, on_error, context)
            if d_conn is not None:
                destroy_conns.append(d_conn)
        if on_finished is not None:
            _, d_conn = _connect_scoped(runnable.signals.finished, on_finished, context)
            if d_conn is not None:
                destroy_conns.append(d_conn)

        def _cleanup() -> None:
            self._active_pool_tasks.discard(runnable)
            self._unfinished_tasks.discard(runnable)
            for d_conn in destroy_conns:
                QObject.disconnect(d_conn)

        runnable.signals.finished.connect(_cleanup)
        self._active_pool_tasks.add(runnable)
        self._thread_pool.start(runnable)
        return runnable

    def start_long_task(
        self,
        task_fn: Callable[[Callable[[int, int, str], None], Callable[[], bool]], Any],
        on_progress: Callable[[int, int, str], None] | None = None,
        on_result: Callable[[Any], None] | None = None,
        on_cancelled: Callable[[Any], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        on_finished: Callable[[], None] | None = None,
        *,
        context: QObject | None = None,
    ) -> WorkerThreadController:
        """Start a cancellable long-running task on a dedicated QThread."""
        token = CancellationToken()
        worker = LongRunningWorker(task_fn, token=token)
        controller = WorkerThreadController(worker, parent=self)
        destroy_conns: list[QMetaObject.Connection] = []

        if on_progress is not None:
            _, d_conn = _connect_scoped(controller.progress_changed, on_progress, context)
            if d_conn is not None:
                destroy_conns.append(d_conn)
        if on_result is not None:
            _, d_conn = _connect_scoped(controller.finished_with_result, on_result, context)
            if d_conn is not None:
                destroy_conns.append(d_conn)
        if on_cancelled is not None:
            _, d_conn = _connect_scoped(controller.cancelled, on_cancelled, context)
            if d_conn is not None:
                destroy_conns.append(d_conn)
        if on_error is not None:
            _, d_conn = _connect_scoped(controller.failed, on_error, context)
            if d_conn is not None:
                destroy_conns.append(d_conn)
        if on_finished is not None:
            _, d_conn = _connect_scoped(controller.finished, on_finished, context)
            if d_conn is not None:
                destroy_conns.append(d_conn)

        def _cleanup() -> None:
            self._active_long_tasks.discard(controller)
            self._unfinished_tasks.discard(controller)
            for d_conn in destroy_conns:
                QObject.disconnect(d_conn)
            controller.deleteLater()

        controller.finished.connect(_cleanup)
        self._active_long_tasks.add(controller)
        controller.start()
        return controller

    def active_long_task_count(self) -> int:
        """Return the number of active dedicated QThread workers."""
        return len(self._active_long_tasks)

    def active_pool_task_count(self) -> int:
        """Return the number of active QThreadPool runnables."""
        return len(self._active_pool_tasks)

    def cancel_all(self) -> None:
        """Request cooperative cancellation on all active long-running workers."""
        for controller in list(self._active_long_tasks):
            controller.cancel()

    def shutdown(self, timeout_ms: int = 5000) -> bool:
        """Cancel active tasks and wait for worker threads and pool tasks to exit."""
        self.cancel_all()
        all_stopped = True

        for controller in list(self._active_long_tasks):
            if controller.wait(timeout_ms):
                self._active_long_tasks.discard(controller)
                self._unfinished_tasks.discard(controller)
                controller.deleteLater()
            else:
                all_stopped = False
                controller.setParent(None)
                self._unfinished_tasks.add(controller)
                _logger.warning(
                    "Timed out waiting %d ms for background worker thread to exit.",
                    timeout_ms,
                )

        if self._thread_pool.waitForDone(timeout_ms):
            for runnable in list(self._active_pool_tasks):
                self._unfinished_tasks.discard(runnable)
            self._active_pool_tasks.clear()
        else:
            all_stopped = False
            self._unfinished_tasks.update(self._active_pool_tasks)
            _logger.warning(
                "Timed out waiting %d ms for thread pool tasks to finish.",
                timeout_ms,
            )

        return all_stopped
