"""Central manager for QThreadPool runnables and dedicated QThread workers."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QThreadPool

from presentation.workers.base_worker import (
    CancellationToken,
    FunctionRunnable,
    LongRunningWorker,
    WorkerThreadController,
)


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
    ) -> FunctionRunnable:
        """Submit a short-lived callable to QThreadPool and retain references until completion."""
        runnable = FunctionRunnable(fn)

        if on_success is not None:
            runnable.signals.result_ready.connect(on_success)
        if on_error is not None:
            runnable.signals.failed.connect(on_error)

        def _cleanup() -> None:
            self._active_pool_tasks.discard(runnable)
            if on_finished is not None:
                on_finished()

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
    ) -> WorkerThreadController:
        """Start a cancellable long-running task on a dedicated QThread."""
        token = CancellationToken()
        worker = LongRunningWorker(task_fn, token=token)
        controller = WorkerThreadController(worker, parent=self)

        if on_progress is not None:
            controller.progress_changed.connect(on_progress)
        if on_result is not None:
            controller.finished_with_result.connect(on_result)
        if on_cancelled is not None:
            controller.cancelled.connect(on_cancelled)
        if on_error is not None:
            controller.failed.connect(on_error)

        def _cleanup() -> None:
            self._active_long_tasks.discard(controller)
            if on_finished is not None:
                on_finished()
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

    def shutdown(self, timeout_ms: int = 5000) -> None:
        """Cancel active tasks and wait for all worker threads and pool tasks to exit."""
        self.cancel_all()
        for controller in list(self._active_long_tasks):
            controller.wait(timeout_ms)
        self._thread_pool.waitForDone(timeout_ms)
        self._active_long_tasks.clear()
        self._active_pool_tasks.clear()
