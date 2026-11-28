"""GUI and QtQuick3D integration tests for Visualization3DView and Scene3DBridge."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QPushButton
from pytestqt.qtbot import QtBot

from application.dto.record_dto import CreateRecordRequest
from application.services.record_service import RecordService
from application.services.scene_projection_service import SceneProjectionService
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    SqliteRecordRepository,
)
from presentation.models.scene_list_model import SceneGroupListModel, SceneObjectListModel
from presentation.views.visualization_3d_view import Visualization3DView
from presentation.workers.task_manager import BackgroundTaskManager


def _find_button(view: Visualization3DView, text: str) -> QPushButton:
    for button in view.findChildren(QPushButton):
        if button.text() == text:
            return button
    raise AssertionError(f"Button with text '{text}' not found.")


@pytest.fixture
def task_manager() -> Iterator[BackgroundTaskManager]:
    """Provide a BackgroundTaskManager that shuts down cleanly after each test."""
    manager = BackgroundTaskManager()
    try:
        yield manager
    finally:
        manager.shutdown(timeout_ms=5000)


@pytest.fixture
def demo_view(qtbot: QtBot, task_manager: BackgroundTaskManager) -> Visualization3DView:
    """Create and display a Visualization3DView backed by the built-in 16-object demo scene."""
    view = Visualization3DView(
        scene_service=SceneProjectionService(None),
        task_manager=task_manager,
    )
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)
    qtbot.waitUntil(
        lambda: view.quick_widget.status() == QQuickWidget.Status.Ready,
        timeout=5000,
    )
    return view


def test_visualization_3d_view_loads_qml_ready_without_errors(
    demo_view: Visualization3DView,
) -> None:
    """Visualization3DView loads Scene3DView.qml with Status.Ready and zero QML errors."""
    assert demo_view.quick_widget.status() == QQuickWidget.Status.Ready
    assert demo_view.quick_widget.errors() == []
    assert demo_view.quick_widget.rootObject() is not None

    demo_view.on_activated()
    assert demo_view.objects_model.rowCount() == 16
    assert demo_view.groups_model.rowCount() == 4
    assert demo_view.bridge.objectCount == 16
    assert demo_view.bridge.groupCount == 4


def test_visualization_3d_camera_mode_orbit_zoom_pan_presets_and_reset(
    qtbot: QtBot,
    demo_view: Visualization3DView,
) -> None:
    """Camera projection switching, orbit clamping, iso/persp zoom, pan, presets, and reset."""
    bridge = demo_view.bridge
    assert bridge.cameraMode == "isometric"
    assert demo_view.projection_combo.currentData() == "isometric"

    # Switch to perspective via combo box, then back via bridge
    persp_idx = demo_view.projection_combo.findData("perspective")
    assert persp_idx >= 0
    demo_view.projection_combo.setCurrentIndex(persp_idx)
    assert bridge.cameraMode == "perspective"

    # Perspective zoom modifies cameraDistance
    initial_dist = bridge.cameraDistance
    bridge.zoom(0.5)
    assert bridge.cameraDistance == pytest.approx(initial_dist * 0.5)
    bridge.zoom(0.01)
    assert bridge.cameraDistance == pytest.approx(140.0)
    bridge.zoom(100.0)
    assert bridge.cameraDistance == pytest.approx(2600.0)

    # Switch back to isometric and verify orthoZoom
    bridge.setCameraMode("isometric")
    assert demo_view.projection_combo.currentData() == "isometric"
    bridge.resetCamera()
    initial_ortho = bridge.orthoZoom
    bridge.zoom(0.5)
    assert bridge.orthoZoom == pytest.approx(initial_ortho / 0.5)

    # Orbit yaw wrap and pitch clamping [-85, -5]
    bridge.orbit(30.0, 10.0)
    assert bridge.orbitYaw == pytest.approx(75.0)
    assert bridge.orbitPitch == pytest.approx(-25.264)

    bridge.orbit(0.0, -200.0)
    assert bridge.orbitPitch == pytest.approx(-85.0)

    bridge.orbit(0.0, 200.0)
    assert bridge.orbitPitch == pytest.approx(-5.0)

    # Pan updates pivot coordinates
    bridge.pan(40.0, -25.0)
    assert (bridge.panX, bridge.panZ) != (0.0, 0.0)

    # Presets: top and front
    bridge.applyPresetView("top")
    assert bridge.orbitYaw == pytest.approx(0.0)
    assert bridge.orbitPitch == pytest.approx(-85.0)
    assert (bridge.panX, bridge.panZ) == (0.0, 0.0)

    bridge.applyPresetView("front")
    assert bridge.orbitYaw == pytest.approx(0.0)
    assert bridge.orbitPitch == pytest.approx(-15.0)

    # Reset Camera button restores defaults
    qtbot.mouseClick(_find_button(demo_view, "Reset Camera"), Qt.MouseButton.LeftButton)
    assert bridge.orbitYaw == pytest.approx(45.0)
    assert bridge.orbitPitch == pytest.approx(-35.264)
    assert bridge.cameraDistance == pytest.approx(750.0)
    assert bridge.orthoZoom == pytest.approx(0.78)
    assert (bridge.panX, bridge.panY, bridge.panZ) == (0.0, 0.0, 0.0)


def test_visualization_3d_selection_models_emit_data_changed_and_populate_inspector(
    demo_view: Visualization3DView,
) -> None:
    """Object/group selection, hierarchy tree, and clearSelection emit dataChanged without reset."""
    demo_view.refresh()

    obj_resets = 0
    grp_resets = 0
    obj_changes: list[tuple[int, int, list[int]]] = []
    grp_changes: list[tuple[int, int, list[int]]] = []

    def _inc_obj_reset() -> None:
        nonlocal obj_resets
        obj_resets += 1

    def _inc_grp_reset() -> None:
        nonlocal grp_resets
        grp_resets += 1

    demo_view.objects_model.modelReset.connect(_inc_obj_reset)
    demo_view.groups_model.modelReset.connect(_inc_grp_reset)
    demo_view.objects_model.dataChanged.connect(
        lambda tl, br, roles: obj_changes.append((tl.row(), br.row(), list(roles)))
    )
    demo_view.groups_model.dataChanged.connect(
        lambda tl, br, roles: grp_changes.append((tl.row(), br.row(), list(roles)))
    )

    first_obj = demo_view.objects_model.objects()[0]
    second_group = demo_view.groups_model.groups()[1]

    # 1. Select object via bridge
    demo_view.bridge.selectObject(first_obj.object_id)
    assert demo_view.bridge.selectedObjectId == first_obj.object_id
    assert any(SceneObjectListModel.IS_SELECTED_ROLE in roles for _t, _b, roles in obj_changes)
    assert demo_view.objects_model.index(0, 0).data(SceneObjectListModel.IS_SELECTED_ROLE) is True
    assert demo_view.inspector_fields["code"].text() == first_obj.code
    assert demo_view.inspector_fields["title"].text() == first_obj.title
    assert demo_view.inspector_fields["group"].text() == first_obj.category
    assert demo_view.inspector_fields["geometry"].text() == first_obj.geometry_type
    assert demo_view.inspector_fields["source"].text() == "Built-in Demo Layout"

    # 2. Select group via bridge
    obj_changes.clear()
    grp_changes.clear()
    demo_view.bridge.selectGroup(second_group.group_id)
    assert demo_view.bridge.selectedGroupId == second_group.group_id
    assert demo_view.bridge.selectedObjectId == ""
    assert any(
        SceneObjectListModel.IS_GROUP_SELECTED_ROLE in roles for _t, _b, roles in obj_changes
    )
    assert any(SceneGroupListModel.IS_SELECTED_ROLE in roles for _t, _b, roles in grp_changes)
    assert demo_view.inspector_fields["group"].text() == second_group.label
    assert f"({second_group.object_count} objects)" in demo_view.inspector_fields["title"].text()

    # 3. Select object via hierarchy_tree
    target_tree_group = demo_view.hierarchy_tree.topLevelItem(0)
    assert target_tree_group is not None
    target_tree_child = target_tree_group.child(1)
    assert target_tree_child is not None
    demo_view.hierarchy_tree.setCurrentItem(target_tree_child)
    selected_from_tree = demo_view.objects_model.get_object(demo_view.bridge.selectedObjectId)
    assert selected_from_tree is not None
    assert demo_view.inspector_fields["code"].text() == selected_from_tree.code

    # 4. Clear selection
    demo_view.bridge.clearSelection()
    assert demo_view.bridge.selectedObjectId == ""
    assert demo_view.bridge.selectedGroupId == ""
    assert demo_view.inspector_fields["code"].text() == "-"
    assert demo_view.inspector_fields["title"].text() == "-"

    assert obj_resets == 0
    assert grp_resets == 0


def test_visualization_3d_color_schemes_and_appearance_overrides(
    demo_view: Visualization3DView,
) -> None:
    """Color scheme switching and custom color / visual state overrides update object appearance."""
    demo_view.refresh()

    # Find a flagged or draft object so status, priority, and category colors differ.
    flagged_obj = next(obj for obj in demo_view.objects_model.objects() if obj.status == "flagged")
    demo_view.bridge.selectObject(flagged_obj.object_id)

    # Status scheme (default)
    assert demo_view.color_scheme_combo.currentData() == "status"
    assert demo_view.objects_model.get_object(flagged_obj.object_id).color_hex == "#f97316"

    # Switch to Priority
    prio_idx = demo_view.color_scheme_combo.findData("priority")
    demo_view.color_scheme_combo.setCurrentIndex(prio_idx)
    prio_color = demo_view.objects_model.get_object(flagged_obj.object_id).color_hex
    assert prio_color != "#f97316"

    # Switch to Category
    cat_idx = demo_view.color_scheme_combo.findData("category")
    demo_view.color_scheme_combo.setCurrentIndex(cat_idx)
    group_dto = demo_view.groups_model.get_group(flagged_obj.group_id)
    assert group_dto is not None
    assert (
        demo_view.objects_model.get_object(flagged_obj.object_id).color_hex == group_dto.color_hex
    )

    # Custom color override + visual state override
    assert demo_view.set_object_custom_color(flagged_obj.object_id, "#123456") is True
    assert demo_view.set_object_visual_state(flagged_obj.object_id, "highlighted") is True

    updated = demo_view.objects_model.get_object(flagged_obj.object_id)
    assert updated is not None
    assert updated.color_hex == "#123456"
    assert updated.visual_state == "highlighted"
    assert demo_view.inspector_fields["visual_state"].text() == "highlighted"

    # Reset object appearance restores scheme defaults
    demo_view.reset_object_appearance(flagged_obj.object_id)
    restored = demo_view.objects_model.get_object(flagged_obj.object_id)
    assert restored is not None
    assert restored.color_hex == group_dto.color_hex
    assert restored.visual_state == "warning"


def test_visualization_3d_dynamic_sqlite_refresh_and_refresh_async(
    qtbot: QtBot,
    tmp_path: Path,
    task_manager: BackgroundTaskManager,
) -> None:
    """Visualization3DView updates groups_model and objects_model from live SQLite records."""
    db_path = tmp_path / "data" / "viz_3d_live.db"
    conn_manager = SqliteConnectionManager(db_path)
    try:
        SqliteMigrator(conn_manager).migrate()
        record_service = RecordService(SqliteRecordRepository(conn_manager))
        scene_service = SceneProjectionService(record_service)

        record_service.bulk_create_records(
            [
                CreateRecordRequest(
                    code="ENG-101",
                    title="Turbine Sensor",
                    category="Engineering",
                    status="active",
                    priority=3,
                ),
                CreateRecordRequest(
                    code="ENG-102",
                    title="Pressure Valve",
                    category="Engineering",
                    status="flagged",
                    priority=4,
                ),
                CreateRecordRequest(
                    code="OPS-201",
                    title="Dispatch Console",
                    category="Operations",
                    status="active",
                    priority=2,
                ),
                CreateRecordRequest(
                    code="FIN-301",
                    title="Cost Ledger",
                    category="Finance",
                    status="draft",
                    priority=1,
                ),
                CreateRecordRequest(
                    code="FIN-302",
                    title="Asset Register",
                    category="Finance",
                    status="archived",
                    priority=2,
                ),
            ]
        )

        view = Visualization3DView(
            scene_service=scene_service,
            task_manager=task_manager,
        )
        qtbot.addWidget(view)
        view.show()
        qtbot.waitExposed(view)
        qtbot.waitUntil(
            lambda: view.quick_widget.status() == QQuickWidget.Status.Ready,
            timeout=5000,
        )

        # Synchronous refresh
        view.refresh()
        assert view.groups_model.rowCount() == 3
        assert view.objects_model.rowCount() == 5
        assert view.bridge.groupCount == 3
        assert view.bridge.objectCount == 5
        assert view.inspector_fields["source"].text() == "Local SQLite Database"

        # Insert 2 more records including a 4th category and run refresh_async()
        record_service.bulk_create_records(
            [
                CreateRecordRequest(
                    code="QA-401",
                    title="Thermal Probe",
                    category="Quality",
                    status="active",
                    priority=3,
                ),
                CreateRecordRequest(
                    code="ENG-103",
                    title="Backup Relay",
                    category="Engineering",
                    status="active",
                    priority=2,
                ),
            ]
        )

        runnable = view.refresh_async()
        assert runnable is not None
        qtbot.waitUntil(
            lambda: (
                task_manager.active_pool_task_count() == 0
                and view.objects_model.rowCount() == 7
                and not view.bridge.isLoading
            ),
            timeout=5000,
        )

        assert view.groups_model.rowCount() == 4
        assert view.objects_model.rowCount() == 7
        assert view.bridge.groupCount == 4
        assert view.bridge.objectCount == 7
        assert {obj.code for obj in view.objects_model.objects()} == {
            "ENG-101",
            "ENG-102",
            "ENG-103",
            "OPS-201",
            "FIN-301",
            "FIN-302",
            "QA-401",
        }
    finally:
        conn_manager.close()
