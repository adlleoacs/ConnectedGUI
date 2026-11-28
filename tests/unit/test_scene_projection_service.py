"""Unit tests for SceneProjectionService 3D layout, color mapping, and validation."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from application.dto.record_dto import CreateRecordRequest, RecordDto, RecordQuery
from application.exceptions import ValidationError
from application.services.record_service import RecordService
from application.services.scene_projection_service import SceneProjectionService
from domain.entities.data_record import DataRecord


def _make_dto(
    record_id: int,
    *,
    code: str | None = None,
    title: str | None = None,
    category: str = "Engineering",
    status: str = "active",
    priority: int = 2,
    description: str = "Unit test record",
    tags: tuple[str, ...] = ("core",),
) -> RecordDto:
    return RecordDto(
        id=record_id,
        code=code or f"REC-{record_id:03d}",
        title=title or f"Record {record_id}",
        category=category,
        status=status,
        priority=priority,
        description=description,
        tags=tags,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )


class _InMemoryRecordRepository:
    """Minimal in-memory RecordRepository fake for SceneProjectionService tests."""

    def __init__(self) -> None:
        self._items: dict[int, DataRecord] = {}
        self._next_id: int = 1

    def get_by_id(self, record_id: int) -> DataRecord | None:
        return self._items.get(record_id)

    def get_by_code(self, code: str) -> DataRecord | None:
        return next((item for item in self._items.values() if item.code == code), None)

    def list_records(self, query: RecordQuery) -> tuple[list[DataRecord], int]:
        items = sorted(self._items.values(), key=lambda r: r.id or 0)
        start = (query.page - 1) * query.page_size
        end = start + query.page_size
        return items[start:end], len(items)

    def create(self, record: DataRecord) -> DataRecord:
        assigned = DataRecord(
            id=self._next_id,
            code=record.code,
            title=record.title,
            category=record.category,
            status=record.status,
            priority=record.priority,
            description=record.description,
            tags=record.tags,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
        self._items[self._next_id] = assigned
        self._next_id += 1
        return assigned

    def update(self, record: DataRecord) -> DataRecord:
        assert record.id is not None
        self._items[record.id] = record
        return record

    def delete(self, record_id: int) -> bool:
        return self._items.pop(record_id, None) is not None

    def bulk_create(self, records: Sequence[DataRecord]) -> int:
        for rec in records:
            self.create(rec)
        return len(records)

    def count(self) -> int:
        return len(self._items)

    def list_categories(self) -> list[str]:
        return sorted({item.category for item in self._items.values()})


def test_build_scene_groups_by_category_and_avoids_overlap() -> None:
    """build_scene groups records by category with non-overlapping groups and objects."""
    service = SceneProjectionService()
    records = [
        _make_dto(1, code="ENG-01", category="Engineering", priority=1),
        _make_dto(2, code="ENG-02", category="Engineering", priority=2),
        _make_dto(3, code="ENG-03", category="Engineering", priority=3),
        _make_dto(4, code="ENG-04", category="Engineering", priority=4),
        _make_dto(5, code="OPS-01", category="Operations", priority=2),
        _make_dto(6, code="OPS-02", category="Operations", priority=3),
        _make_dto(7, code="FIN-01", category="Finance", priority=1),
        _make_dto(8, code="FIN-02", category="Finance", priority=2),
        _make_dto(9, code="FIN-03", category="Finance", priority=3),
        _make_dto(10, code="FIN-04", category="Finance", priority=4),
        _make_dto(11, code="FIN-05", category="Finance", priority=2),
        _make_dto(12, code="FIN-06", category="Finance", priority=1),
        _make_dto(13, code="QA-01", category="Quality", priority=3),
    ]

    snapshot = service.build_scene(records)

    assert snapshot.total_objects == 13
    assert [group.label for group in snapshot.groups] == [
        "Engineering",
        "Finance",
        "Operations",
        "Quality",
    ]
    assert {g.label: g.object_count for g in snapshot.groups} == {
        "Engineering": 4,
        "Finance": 6,
        "Operations": 2,
        "Quality": 1,
    }

    # Verify pairwise group bounding boxes never overlap.
    groups = snapshot.groups
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            g1, g2 = groups[i], groups[j]
            dx = abs(g1.center_x - g2.center_x)
            dz = abs(g1.center_z - g2.center_z)
            min_dx = (g1.width + g2.width) / 2.0
            min_dz = (g1.depth + g2.depth) / 2.0
            assert dx >= min_dx - 1e-6 or dz >= min_dz - 1e-6

    # Verify objects lie within their group's bounding box and have distinct XZ positions.
    groups_by_id = {g.group_id: g for g in groups}
    coords: set[tuple[float, float]] = set()
    for obj in snapshot.objects:
        grp = groups_by_id[obj.group_id]
        assert abs(obj.pos_x - grp.center_x) <= grp.width / 2.0
        assert abs(obj.pos_z - grp.center_z) <= grp.depth / 2.0
        coord = (round(obj.pos_x, 3), round(obj.pos_z, 3))
        assert coord not in coords
        coords.add(coord)


def test_build_scene_priority_geometry_scale_and_floor_alignment() -> None:
    """Priority maps to cube/cylinder/cone geometry and pos_y == scale_y * 50.0."""
    service = SceneProjectionService()
    records = [
        _make_dto(1, code="P1", priority=1),
        _make_dto(2, code="P2", priority=2),
        _make_dto(3, code="P3", priority=3),
        _make_dto(4, code="P4", priority=4),
    ]

    snapshot = service.build_scene(records)
    by_code = {obj.code: obj for obj in snapshot.objects}

    assert by_code["P1"].geometry_type == "cube"
    assert (by_code["P1"].scale_x, by_code["P1"].scale_y, by_code["P1"].scale_z) == (
        0.50,
        0.55,
        0.50,
    )

    assert by_code["P2"].geometry_type == "cube"
    assert (by_code["P2"].scale_x, by_code["P2"].scale_y, by_code["P2"].scale_z) == (
        0.56,
        0.85,
        0.56,
    )

    assert by_code["P3"].geometry_type == "cylinder"
    assert (by_code["P3"].scale_x, by_code["P3"].scale_y, by_code["P3"].scale_z) == (
        0.54,
        1.15,
        0.54,
    )

    assert by_code["P4"].geometry_type == "cone"
    assert (by_code["P4"].scale_x, by_code["P4"].scale_y, by_code["P4"].scale_z) == (
        0.60,
        1.45,
        0.60,
    )

    for obj in snapshot.objects:
        assert obj.pos_y == pytest.approx(obj.scale_y * 50.0)


def test_build_scene_empty_records_returns_empty_snapshot() -> None:
    """build_scene handles an empty record list gracefully."""
    service = SceneProjectionService()
    snapshot = service.build_scene([], color_scheme="priority")

    assert snapshot.groups == ()
    assert snapshot.objects == ()
    assert snapshot.total_objects == 0
    assert snapshot.color_scheme == "priority"


def test_build_scene_color_schemes_and_overrides() -> None:
    """status, priority, category schemes plus color_overrides/state_overrides apply properly."""
    service = SceneProjectionService()
    records = [
        _make_dto(1, code="R-1", category="Alpha", status="active", priority=1),
        _make_dto(2, code="R-2", category="Alpha", status="draft", priority=2),
        _make_dto(3, code="R-3", category="Beta", status="archived", priority=3),
        _make_dto(4, code="R-4", category="Beta", status="flagged", priority=4),
    ]

    status_snap = service.build_scene(records, color_scheme="status")
    status_by_id = {obj.object_id: obj for obj in status_snap.objects}
    assert status_by_id["rec-1"].color_hex == "#22c55e"
    assert status_by_id["rec-2"].color_hex == "#38bdf8"
    assert status_by_id["rec-3"].color_hex == "#64748b"
    assert status_by_id["rec-4"].color_hex == "#f97316"
    assert status_by_id["rec-1"].visual_state == "normal"
    assert status_by_id["rec-3"].visual_state == "muted"
    assert status_by_id["rec-4"].visual_state == "warning"

    prio_snap = service.build_scene(records, color_scheme="priority")
    prio_by_id = {obj.object_id: obj for obj in prio_snap.objects}
    assert prio_by_id["rec-1"].color_hex == "#38bdf8"
    assert prio_by_id["rec-2"].color_hex == "#22c55e"
    assert prio_by_id["rec-3"].color_hex == "#eab308"
    assert prio_by_id["rec-4"].color_hex == "#ef4444"

    cat_snap = service.build_scene(records, color_scheme="category")
    groups_by_id = {grp.group_id: grp for grp in cat_snap.groups}
    for obj in cat_snap.objects:
        assert obj.color_hex == groups_by_id[obj.group_id].color_hex

    override_snap = service.build_scene(
        records,
        color_scheme="status",
        color_overrides={"rec-1": "#ff00ff"},
        state_overrides={"rec-1": "highlighted"},
    )
    override_by_id = {obj.object_id: obj for obj in override_snap.objects}
    assert override_by_id["rec-1"].color_hex == "#ff00ff"
    assert override_by_id["rec-1"].visual_state == "highlighted"
    assert override_by_id["rec-2"].color_hex == "#38bdf8"


def test_scene_projection_validation_errors() -> None:
    """Invalid color_scheme and max_records < 1 raise ValidationError."""
    service = SceneProjectionService()

    with pytest.raises(ValidationError) as scheme_exc:
        service.build_scene([], color_scheme="neon")
    assert "color_scheme" in scheme_exc.value.field_errors

    with pytest.raises(ValidationError) as max_exc:
        service.load_scene(max_records=0)
    assert "max_records" in max_exc.value.field_errors


def test_load_scene_demo_fallback_and_live_record_service() -> None:
    """load_scene returns 16-object demo layout when empty and live DB records when populated."""
    demo_service = SceneProjectionService(record_service=None)
    demo_snapshot = demo_service.load_scene()
    assert demo_snapshot.total_objects == 16
    assert len(demo_snapshot.groups) == 4
    assert demo_snapshot.source_label == "Built-in Demo Layout"

    repo = _InMemoryRecordRepository()
    record_service = RecordService(repo)
    live_scene_service = SceneProjectionService(record_service=record_service)

    # Empty repository still falls back to built-in 16-item demo layout.
    empty_live_snap = live_scene_service.load_scene()
    assert empty_live_snap.total_objects == 16
    assert empty_live_snap.source_label == "Built-in Demo Layout"

    # Populated repository projects live records.
    record_service.create_record(
        CreateRecordRequest(
            code="LIVE-01",
            title="Live Sensor",
            category="Telemetry",
            status="active",
            priority=3,
        )
    )
    record_service.create_record(
        CreateRecordRequest(
            code="LIVE-02",
            title="Live Gateway",
            category="Network",
            status="flagged",
            priority=4,
        )
    )

    live_snap = live_scene_service.load_scene()
    assert live_snap.source_label == "Local SQLite Database"
    assert live_snap.total_objects == 2
    assert len(live_snap.groups) == 2
    assert {obj.code for obj in live_snap.objects} == {"LIVE-01", "LIVE-02"}
