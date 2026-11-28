"""Reusable Qt background worker primitives for QThread and QThreadPool execution."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Qt, QThread, Signal, Slot


class CancellationToken:
    """Thread-safe cooperative cancellation token backed by threading.Event."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        """Signal cooperative cancellation to any worker polling this token."""
        self._event.set()

    def is_cancelled(self) -> bool:
        """Return True if cancellation has been requested."""
        return self._event.is_set()


class LongRunningWorker(QObject):
    """QObject worker executing a callable with progress and cancellation hooks."""

    started_work = Signal()
    progress_changed = Signal(int, int, str)
    finished_with_result = Signal(object)
    cancelled = Signal(object)
    failed = Signal(object)
    finished = Signal()

    def __init__(
        self,
        task_fn: Callable[[Callable[[int, int, str], None], Callable[[], bool]], Any],
        token: CancellationToken | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._task_fn = task_fn
        self._token = token if token is not None else CancellationToken()

    @property
    def token(self) -> CancellationToken:
        """Return the cooperative cancellation token associated with this worker."""
        return self._token

    @Slot()
    def run(self) -> None:
        """Execute the configured task callable and emit lifecycle signals."""
        self.started_work.emit()

        def report_progress(current: int, total: int, message: str = "") -> None:
            self.progress_changed.emit(current, total, message)

        try:
            result = self._task_fn(report_progress, self._token.is_cancelled)
        except Exception as exc:
            self.failed.emit(exc)
        else:
            if self._token.is_cancelled():
                self.cancelled.emit(result)
            else:
                self.finished_with_result.emit(result)
        finally:
            self.finished.emit()


class WorkerThreadController(QObject):
    """Manages a dedicated QThread and mirrors LongRunningWorker signals safely."""

    started_work = Signal()
    progress_changed = Signal(int, int, str)
    finished_with_result = Signal(object)
    cancelled = Signal(object)
    failed = Signal(object)
    finished = Signal()

    def __init__(
        self,
        worker: LongRunningWorker,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        if worker.parent() is not None:
            worker.setParent(None)

        self._worker: LongRunningWorker | None = worker
        self._thread: QThread | None = QThread(self)
        self._running: bool = False

        worker.moveToThread(self._thread)

        worker.started_work.connect(self.started_work)
        worker.progress_changed.connect(self.progress_changed)
        worker.finished_with_result.connect(self.finished_with_result)
        worker.cancelled.connect(self.cancelled)
        worker.failed.connect(self.failed)

        self._thread.started.connect(worker.run)
        worker.finished.connect(self._thread.quit, Qt.ConnectionType.DirectConnection)
        worker.finished.connect(worker.deleteLater)
        worker.destroyed.connect(self._on_worker_destroyed)
        self._thread.finished.connect(self._on_thread_finished)
        self._thread.destroyed.connect(self._on_thread_destroyed)

    @property
    def token(self) -> CancellationToken | None:
        """Return the worker's CancellationToken if still available."""
        return self._worker.token if self._worker is not None else None

    @property
    def is_running(self) -> bool:
        """Return True while the worker thread is active."""
        if self._thread is None:
            return False
        try:
            return self._running or self._thread.isRunning()
        except RuntimeError:
            return False

    @property
    def is_cancelled(self) -> bool:
        """Return True if cancellation was requested on the worker token."""
        if self._worker is None:
            return False
        return self._worker.token.is_cancelled()

    def start(self) -> None:
        """Start the dedicated QThread if not already running."""
        if self._thread is None or self._running:
            return
        self._running = True
        self._thread.start()

    def cancel(self) -> None:
        """Request cooperative cancellation of the running worker."""
        if self._worker is not None:
            self._worker.token.cancel()

    def wait(self, timeout_ms: int = 5000) -> bool:
        """Wait for the underlying QThread to finish within timeout_ms."""
        if self._thread is None:
            return True
        try:
            finished = self._thread.wait(timeout_ms)
            if finished:
                self._running = False
            return finished
        except RuntimeError:
            self._running = False
            return True

    @Slot()
    def _on_thread_finished(self) -> None:
        self._running = False
        self.finished.emit()
        if self._thread is not None:
            self._thread.deleteLater()

    @Slot()
    def _on_worker_destroyed(self) -> None:
        self._worker = None

    @Slot()
    def _on_thread_destroyed(self) -> None:
        self._thread = None


class RunnableSignals(QObject):
    """Signal emitter owned by a FunctionRunnable for QThreadPool callbacks."""

    result_ready = Signal(object)
    failed = Signal(object)
    finished = Signal()


class FunctionRunnable(QRunnable):
    """QRunnable executing a zero-argument callable inside QThreadPool."""

    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self._fn = fn
        self.signals = RunnableSignals()
        # Python task tracking holds strong references until signals.finished fires.
        self.setAutoDelete(False)

    @Slot()
    def run(self) -> None:
        """Invoke the target callable and emit result, failure, and completion signals."""
        try:
            result = self._fn()
        except Exception as exc:
            self.signals.failed.emit(exc)
        else:
            self.signals.result_ready.emit(result)
        finally:
            self.signals.finished.emit()
