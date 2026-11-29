"""Shared fixtures for Section 14 performance benchmarks."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtWidgets import QApplication

from application.dto.record_dto import CreateRecordRequest, RecordDto
from presentation.workers.task_manager import BackgroundTaskManager


def make_record_requests(count: int, *, prefix: str = "BM") -> list[CreateRecordRequest]:
    """Generate deterministic CreateRecordRequest payloads across 8 categories."""
    statuses = ("active", "draft", "archived", "flagged")
    return [
        CreateRecordRequest(
            code=f"{prefix}-{idx:05d}",
            title=f"Benchmark Item {idx}",
            category=f"Group-{idx % 8}",
            status=statuses[idx % len(statuses)],
            priority=(idx % 4) + 1,
            description=f"Deterministic benchmark payload #{idx}",
            tags=("bench", f"g{idx % 8}"),
        )
        for idx in range(count)
    ]


def make_record_dtos(count: int) -> list[RecordDto]:
    """Generate deterministic RecordDto items for in-memory 3D projection benchmarks."""
    statuses = ("active", "draft", "archived", "flagged")
    return [
        RecordDto(
            id=idx + 1,
            code=f"OBJ-{idx:05d}",
            title=f"Scene Node {idx}",
            category=f"Cluster-{idx % 12}",
            status=statuses[idx % len(statuses)],
            priority=(idx % 4) + 1,
            description=f"Scene node description #{idx}",
            tags=("3d", f"c{idx % 12}"),
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        )
        for idx in range(count)
    ]


@pytest.fixture
def bench_task_manager(qapp: QApplication) -> Iterator[BackgroundTaskManager]:
    """Provide a BackgroundTaskManager that shuts down cleanly after each benchmark."""
    assert qapp is not None
    manager = BackgroundTaskManager()
    try:
        yield manager
    finally:
        manager.shutdown(timeout_ms=5000)
