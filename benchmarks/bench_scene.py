"""Benchmarks for SceneProjectionService.build_scene and SceneObjectListModel."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from application.services.scene_projection_service import SceneProjectionService
from benchmarks.conftest import make_record_dtos
from presentation.models.scene_list_model import SceneObjectListModel


@pytest.mark.parametrize("record_count", [100, 1000, 5000, 10000])
def test_bench_build_scene(benchmark: Any, record_count: int) -> None:
    """Measure SceneProjectionService.build_scene latency across scene scales."""
    service = SceneProjectionService(None)
    records = make_record_dtos(record_count)
    snapshot = benchmark(service.build_scene, records)
    assert snapshot.total_objects == record_count


@pytest.mark.parametrize("object_count", [1000, 10000])
def test_bench_scene_object_model_set_objects(
    benchmark: Any,
    qapp: QApplication,
    object_count: int,
) -> None:
    """Measure SceneObjectListModel.set_objects reset overhead."""
    assert qapp is not None
    snapshot = SceneProjectionService(None).build_scene(make_record_dtos(object_count))
    model = SceneObjectListModel()
    benchmark(model.set_objects, snapshot.objects)
    assert model.rowCount() == object_count


@pytest.mark.parametrize("object_count", [1000, 10000])
def test_bench_scene_object_model_data_sweep(
    benchmark: Any,
    qapp: QApplication,
    object_count: int,
) -> None:
    """Measure full SceneObjectListModel.data() sweep across all roles."""
    assert qapp is not None
    snapshot = SceneProjectionService(None).build_scene(make_record_dtos(object_count))
    model = SceneObjectListModel()
    model.set_objects(snapshot.objects)
    model.set_selected_object_id(snapshot.objects[0].object_id)
    model.set_selected_group_id(snapshot.groups[0].group_id)

    roles = list(SceneObjectListModel._ROLE_NAMES.keys())
    indices = [model.index(row, 0) for row in range(object_count)]

    def _sweep() -> int:
        count = 0
        for idx in indices:
            for role in roles:
                model.data(idx, role)
                count += 1
        return count

    total_reads = benchmark(_sweep)
    assert total_reads == object_count * len(roles)
