"""Unit tests pinning every role of SceneObjectListModel and SceneGroupListModel."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtWidgets import QApplication

from application.dto.scene_dto import SceneGroupDto, SceneObjectDto
from presentation.models.scene_list_model import SceneGroupListModel, SceneObjectListModel


def _sample_object() -> SceneObjectDto:
    return SceneObjectDto(
        object_id="obj-1",
        record_id=42,
        code="CMP-42",
        title="Compute Node 42",
        category="Compute",
        group_id="compute",
        status="active",
        priority=3,
        description="Primary compute unit",
        tags=("rack-a", "core"),
        geometry_type="cylinder",
        pos_x=10.5,
        pos_y=57.5,
        pos_z=-24.0,
        scale_x=0.54,
        scale_y=1.15,
        scale_z=0.54,
        color_hex="#22c55e",
        visual_state="highlighted",
    )


def _sample_group() -> SceneGroupDto:
    return SceneGroupDto(
        group_id="compute",
        label="Compute",
        center_x=12.0,
        center_z=-8.0,
        width=148.0,
        depth=148.0,
        color_hex="#38bdf8",
        object_count=3,
    )


def test_scene_object_list_model_returns_exact_data_for_every_role(
    qapp: QApplication,
) -> None:
    """Every role in SceneObjectListModel._ROLE_NAMES, DisplayRole, and invalid index works."""
    assert qapp is not None
    dto = _sample_object()
    other = SceneObjectDto(
        object_id="obj-2",
        record_id=43,
        code="CMP-43",
        title="Compute Node 43",
        category="Storage",
        group_id="storage",
        status="draft",
        priority=1,
        description="Secondary unit",
        tags=(),
        geometry_type="cube",
        pos_x=0.0,
        pos_y=27.5,
        pos_z=0.0,
        scale_x=0.5,
        scale_y=0.55,
        scale_z=0.5,
        color_hex="#38bdf8",
        visual_state="normal",
    )

    model = SceneObjectListModel()
    model.set_objects([dto, other])
    model.set_selected_object_id("obj-1")
    model.set_selected_group_id("compute")

    expected_by_role_name: dict[bytes, object] = {
        b"objectId": dto.object_id,
        b"recordId": dto.record_id,
        b"code": dto.code,
        b"title": dto.title,
        b"category": dto.category,
        b"groupId": dto.group_id,
        b"status": dto.status,
        b"priority": dto.priority,
        b"description": dto.description,
        b"geometryType": dto.geometry_type,
        b"posX": dto.pos_x,
        b"posY": dto.pos_y,
        b"posZ": dto.pos_z,
        b"scaleX": dto.scale_x,
        b"scaleY": dto.scale_y,
        b"scaleZ": dto.scale_z,
        b"colorHex": dto.color_hex,
        b"visualState": dto.visual_state,
        b"isSelected": True,
        b"isGroupSelected": True,
    }

    role_names = model.roleNames()
    assert set(role_names.keys()) == set(SceneObjectListModel._ROLE_NAMES.keys())

    idx0 = model.index(0, 0)
    idx1 = model.index(1, 0)
    for role, qname in role_names.items():
        name_bytes = bytes(qname.data())
        assert model.data(idx0, role) == expected_by_role_name[name_bytes]

    assert model.data(idx1, SceneObjectListModel.IS_SELECTED_ROLE) is False
    assert model.data(idx1, SceneObjectListModel.IS_GROUP_SELECTED_ROLE) is False
    assert model.data(idx0, int(Qt.ItemDataRole.DisplayRole)) == dto.title
    assert model.data(idx0, int(Qt.ItemDataRole.UserRole) + 999) is None
    assert model.data(QModelIndex(), SceneObjectListModel.OBJECT_ID_ROLE) is None


def test_scene_group_list_model_returns_exact_data_for_every_role(
    qapp: QApplication,
) -> None:
    """Every role in SceneGroupListModel._ROLE_NAMES, DisplayRole, and invalid index works."""
    assert qapp is not None
    dto = _sample_group()
    other = SceneGroupDto(
        group_id="storage",
        label="Storage",
        center_x=200.0,
        center_z=100.0,
        width=96.0,
        depth=96.0,
        color_hex="#34d399",
        object_count=1,
    )

    model = SceneGroupListModel()
    model.set_groups([dto, other])
    model.set_selected_group_id("compute")

    expected_by_role_name: dict[bytes, object] = {
        b"groupId": dto.group_id,
        b"label": dto.label,
        b"centerX": dto.center_x,
        b"centerZ": dto.center_z,
        b"plateWidth": dto.width,
        b"plateDepth": dto.depth,
        b"colorHex": dto.color_hex,
        b"objectCount": dto.object_count,
        b"isSelected": True,
    }

    role_names = model.roleNames()
    assert set(role_names.keys()) == set(SceneGroupListModel._ROLE_NAMES.keys())

    idx0 = model.index(0, 0)
    idx1 = model.index(1, 0)
    for role, qname in role_names.items():
        name_bytes = bytes(qname.data())
        assert model.data(idx0, role) == expected_by_role_name[name_bytes]

    assert model.data(idx1, SceneGroupListModel.IS_SELECTED_ROLE) is False
    assert model.data(idx0, int(Qt.ItemDataRole.DisplayRole)) == dto.label
    assert model.data(idx0, int(Qt.ItemDataRole.UserRole) + 999) is None
    assert model.data(QModelIndex(), SceneGroupListModel.GROUP_ID_ROLE) is None


@pytest.mark.parametrize("row", [-1, 5])
def test_scene_models_out_of_range_row_returns_none(
    qapp: QApplication,
    row: int,
) -> None:
    """Out-of-bounds indices return None gracefully."""
    assert qapp is not None
    obj_model = SceneObjectListModel()
    obj_model.set_objects([_sample_object()])
    grp_model = SceneGroupListModel()
    grp_model.set_groups([_sample_group()])

    assert obj_model.data(obj_model.index(row, 0), SceneObjectListModel.TITLE_ROLE) is None
    assert grp_model.data(grp_model.index(row, 0), SceneGroupListModel.LABEL_ROLE) is None
