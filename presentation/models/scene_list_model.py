"""Qt list models and QML bridge for 3D scene objects, groups, and camera state."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    Signal,
    Slot,
)

from application.dto.scene_dto import SceneGroupDto, SceneObjectDto

_ROOT_INDEX = QModelIndex()


class SceneObjectListModel(QAbstractListModel):
    """List model exposing SceneObjectDto items and selection state to QtQuick3D."""

    OBJECT_ID_ROLE = int(Qt.ItemDataRole.UserRole) + 1
    RECORD_ID_ROLE = int(Qt.ItemDataRole.UserRole) + 2
    CODE_ROLE = int(Qt.ItemDataRole.UserRole) + 3
    TITLE_ROLE = int(Qt.ItemDataRole.UserRole) + 4
    CATEGORY_ROLE = int(Qt.ItemDataRole.UserRole) + 5
    GROUP_ID_ROLE = int(Qt.ItemDataRole.UserRole) + 6
    STATUS_ROLE = int(Qt.ItemDataRole.UserRole) + 7
    PRIORITY_ROLE = int(Qt.ItemDataRole.UserRole) + 8
    DESCRIPTION_ROLE = int(Qt.ItemDataRole.UserRole) + 9
    GEOMETRY_TYPE_ROLE = int(Qt.ItemDataRole.UserRole) + 10
    POS_X_ROLE = int(Qt.ItemDataRole.UserRole) + 11
    POS_Y_ROLE = int(Qt.ItemDataRole.UserRole) + 12
    POS_Z_ROLE = int(Qt.ItemDataRole.UserRole) + 13
    SCALE_X_ROLE = int(Qt.ItemDataRole.UserRole) + 14
    SCALE_Y_ROLE = int(Qt.ItemDataRole.UserRole) + 15
    SCALE_Z_ROLE = int(Qt.ItemDataRole.UserRole) + 16
    COLOR_HEX_ROLE = int(Qt.ItemDataRole.UserRole) + 17
    VISUAL_STATE_ROLE = int(Qt.ItemDataRole.UserRole) + 18
    IS_SELECTED_ROLE = int(Qt.ItemDataRole.UserRole) + 19
    IS_GROUP_SELECTED_ROLE = int(Qt.ItemDataRole.UserRole) + 20

    _ROLE_NAMES: dict[int, bytes] = {
        OBJECT_ID_ROLE: b"objectId",
        RECORD_ID_ROLE: b"recordId",
        CODE_ROLE: b"code",
        TITLE_ROLE: b"title",
        CATEGORY_ROLE: b"category",
        GROUP_ID_ROLE: b"groupId",
        STATUS_ROLE: b"status",
        PRIORITY_ROLE: b"priority",
        DESCRIPTION_ROLE: b"description",
        GEOMETRY_TYPE_ROLE: b"geometryType",
        POS_X_ROLE: b"posX",
        POS_Y_ROLE: b"posY",
        POS_Z_ROLE: b"posZ",
        SCALE_X_ROLE: b"scaleX",
        SCALE_Y_ROLE: b"scaleY",
        SCALE_Z_ROLE: b"scaleZ",
        COLOR_HEX_ROLE: b"colorHex",
        VISUAL_STATE_ROLE: b"visualState",
        IS_SELECTED_ROLE: b"isSelected",
        IS_GROUP_SELECTED_ROLE: b"isGroupSelected",
    }

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._objects: list[SceneObjectDto] = []
        self._selected_object_id: str = ""
        self._selected_group_id: str = ""

    def roleNames(self) -> dict[int, QByteArray]:
        """Return QML role name mappings."""
        return {role: QByteArray(name) for role, name in self._ROLE_NAMES.items()}

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX,
    ) -> int:
        """Return the number of 3D scene objects."""
        if parent.isValid():
            return 0
        return len(self._objects)

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> object:
        """Return role data for a scene object row."""
        if not index.isValid():
            return None
        row = index.row()
        if not (0 <= row < len(self._objects)):
            return None

        obj = self._objects[row]
        if role == self.OBJECT_ID_ROLE:
            return obj.object_id
        if role == self.RECORD_ID_ROLE:
            return obj.record_id
        if role == self.CODE_ROLE:
            return obj.code
        if role == self.TITLE_ROLE:
            return obj.title
        if role == self.CATEGORY_ROLE:
            return obj.category
        if role == self.GROUP_ID_ROLE:
            return obj.group_id
        if role == self.STATUS_ROLE:
            return obj.status
        if role == self.PRIORITY_ROLE:
            return obj.priority
        if role == self.DESCRIPTION_ROLE:
            return obj.description
        if role == self.GEOMETRY_TYPE_ROLE:
            return obj.geometry_type
        if role == self.POS_X_ROLE:
            return obj.pos_x
        if role == self.POS_Y_ROLE:
            return obj.pos_y
        if role == self.POS_Z_ROLE:
            return obj.pos_z
        if role == self.SCALE_X_ROLE:
            return obj.scale_x
        if role == self.SCALE_Y_ROLE:
            return obj.scale_y
        if role == self.SCALE_Z_ROLE:
            return obj.scale_z
        if role == self.COLOR_HEX_ROLE:
            return obj.color_hex
        if role == self.VISUAL_STATE_ROLE:
            return obj.visual_state
        if role == self.IS_SELECTED_ROLE:
            return bool(self._selected_object_id) and obj.object_id == self._selected_object_id
        if role == self.IS_GROUP_SELECTED_ROLE:
            return bool(self._selected_group_id) and obj.group_id == self._selected_group_id
        if role == Qt.ItemDataRole.DisplayRole:
            return obj.title
        return None

    def set_objects(self, objects: Sequence[SceneObjectDto]) -> None:
        """Replace all scene objects in the model."""
        self.beginResetModel()
        self._objects = list(objects)
        self.endResetModel()

    def set_selected_object_id(self, object_id: str) -> None:
        """Update selected object ID and emit dataChanged for affected rows only."""
        if object_id == self._selected_object_id:
            return
        previous_id = self._selected_object_id
        self._selected_object_id = object_id

        for row, obj in enumerate(self._objects):
            if (previous_id and obj.object_id == previous_id) or (
                object_id and obj.object_id == object_id
            ):
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [self.IS_SELECTED_ROLE])

    def set_selected_group_id(self, group_id: str) -> None:
        """Update selected group ID and emit dataChanged for affected rows only."""
        if group_id == self._selected_group_id:
            return
        previous_id = self._selected_group_id
        self._selected_group_id = group_id

        for row, obj in enumerate(self._objects):
            if (previous_id and obj.group_id == previous_id) or (
                group_id and obj.group_id == group_id
            ):
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [self.IS_GROUP_SELECTED_ROLE])

    def update_object_appearance(
        self,
        object_id: str,
        *,
        color_hex: str | None = None,
        visual_state: str | None = None,
    ) -> bool:
        """Update color and/or visual state for a single object without model reset."""
        for row, obj in enumerate(self._objects):
            if obj.object_id == object_id:
                changed_roles: list[int] = []
                updated = obj
                if color_hex is not None and color_hex != obj.color_hex:
                    updated = replace(updated, color_hex=color_hex)
                    changed_roles.append(self.COLOR_HEX_ROLE)
                if visual_state is not None and visual_state != obj.visual_state:
                    updated = replace(updated, visual_state=visual_state)
                    changed_roles.append(self.VISUAL_STATE_ROLE)
                if changed_roles:
                    self._objects[row] = updated
                    idx = self.index(row, 0)
                    self.dataChanged.emit(idx, idx, changed_roles)
                return True
        return False

    def get_object(self, object_id: str) -> SceneObjectDto | None:
        """Return the SceneObjectDto matching object_id, or None."""
        for obj in self._objects:
            if obj.object_id == object_id:
                return obj
        return None

    def objects(self) -> list[SceneObjectDto]:
        """Return a shallow copy of the current scene objects."""
        return list(self._objects)


class SceneGroupListModel(QAbstractListModel):
    """List model exposing SceneGroupDto base platforms to QtQuick3D."""

    GROUP_ID_ROLE = int(Qt.ItemDataRole.UserRole) + 1
    LABEL_ROLE = int(Qt.ItemDataRole.UserRole) + 2
    CENTER_X_ROLE = int(Qt.ItemDataRole.UserRole) + 3
    CENTER_Z_ROLE = int(Qt.ItemDataRole.UserRole) + 4
    PLATE_WIDTH_ROLE = int(Qt.ItemDataRole.UserRole) + 5
    PLATE_DEPTH_ROLE = int(Qt.ItemDataRole.UserRole) + 6
    COLOR_HEX_ROLE = int(Qt.ItemDataRole.UserRole) + 7
    OBJECT_COUNT_ROLE = int(Qt.ItemDataRole.UserRole) + 8
    IS_SELECTED_ROLE = int(Qt.ItemDataRole.UserRole) + 9

    _ROLE_NAMES: dict[int, bytes] = {
        GROUP_ID_ROLE: b"groupId",
        LABEL_ROLE: b"label",
        CENTER_X_ROLE: b"centerX",
        CENTER_Z_ROLE: b"centerZ",
        PLATE_WIDTH_ROLE: b"plateWidth",
        PLATE_DEPTH_ROLE: b"plateDepth",
        COLOR_HEX_ROLE: b"colorHex",
        OBJECT_COUNT_ROLE: b"objectCount",
        IS_SELECTED_ROLE: b"isSelected",
    }

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._groups: list[SceneGroupDto] = []
        self._selected_group_id: str = ""

    def roleNames(self) -> dict[int, QByteArray]:
        """Return QML role name mappings."""
        return {role: QByteArray(name) for role, name in self._ROLE_NAMES.items()}

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX,
    ) -> int:
        """Return the number of scene group platforms."""
        if parent.isValid():
            return 0
        return len(self._groups)

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> object:
        """Return role data for a scene group row."""
        if not index.isValid():
            return None
        row = index.row()
        if not (0 <= row < len(self._groups)):
            return None

        group = self._groups[row]
        if role == self.GROUP_ID_ROLE:
            return group.group_id
        if role == self.LABEL_ROLE:
            return group.label
        if role == self.CENTER_X_ROLE:
            return group.center_x
        if role == self.CENTER_Z_ROLE:
            return group.center_z
        if role == self.PLATE_WIDTH_ROLE:
            return group.width
        if role == self.PLATE_DEPTH_ROLE:
            return group.depth
        if role == self.COLOR_HEX_ROLE:
            return group.color_hex
        if role == self.OBJECT_COUNT_ROLE:
            return group.object_count
        if role == self.IS_SELECTED_ROLE:
            return bool(self._selected_group_id) and group.group_id == self._selected_group_id
        if role == Qt.ItemDataRole.DisplayRole:
            return group.label
        return None

    def set_groups(self, groups: Sequence[SceneGroupDto]) -> None:
        """Replace all scene groups in the model."""
        self.beginResetModel()
        self._groups = list(groups)
        self.endResetModel()

    def set_selected_group_id(self, group_id: str) -> None:
        """Update selected group ID and emit dataChanged for affected rows only."""
        if group_id == self._selected_group_id:
            return
        previous_id = self._selected_group_id
        self._selected_group_id = group_id

        for row, group in enumerate(self._groups):
            if (previous_id and group.group_id == previous_id) or (
                group_id and group.group_id == group_id
            ):
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [self.IS_SELECTED_ROLE])

    def groups(self) -> list[SceneGroupDto]:
        """Return a shallow copy of the current scene groups."""
        return list(self._groups)

    def get_group(self, group_id: str) -> SceneGroupDto | None:
        """Return the SceneGroupDto matching group_id, or None."""
        for group in self._groups:
            if group.group_id == group_id:
                return group
        return None


class Scene3DBridge(QObject):
    """QObject bridge exposing camera, selection, and scene state properties/slots to QML."""

    cameraChanged = Signal()
    selectionChanged = Signal()
    stateChanged = Signal()
    objectSelected = Signal(str)
    groupSelected = Signal(str)

    _DEFAULT_MODE = "isometric"
    _DEFAULT_YAW = 45.0
    _DEFAULT_PITCH = -35.264
    _DEFAULT_DISTANCE = 750.0
    _DEFAULT_ORTHO_ZOOM = 0.78

    def __init__(
        self,
        objects_model: SceneObjectListModel | None = None,
        groups_model: SceneGroupListModel | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._objects_model = objects_model
        self._groups_model = groups_model

        self._camera_mode: str = self._DEFAULT_MODE
        self._orbit_yaw: float = self._DEFAULT_YAW
        self._orbit_pitch: float = self._DEFAULT_PITCH
        self._camera_distance: float = self._DEFAULT_DISTANCE
        self._ortho_zoom: float = self._DEFAULT_ORTHO_ZOOM
        self._pan_x: float = 0.0
        self._pan_y: float = 0.0
        self._pan_z: float = 0.0

        self._selected_object_id: str = ""
        self._selected_group_id: str = ""
        self._has_selected_object: bool = False
        self._selected_halo_x: float = 0.0
        self._selected_halo_y: float = 0.0
        self._selected_halo_z: float = 0.0
        self._is_loading: bool = False
        self._grid_visible: bool = True
        self._object_count: int = 0
        self._group_count: int = 0

        if objects_model is not None:
            objects_model.modelReset.connect(self._on_objects_model_reset)

    def set_models(
        self,
        objects_model: SceneObjectListModel,
        groups_model: SceneGroupListModel,
    ) -> None:
        """Attach object and group list models so selection updates propagate automatically."""
        if self._objects_model is not None:
            self._objects_model.modelReset.disconnect(self._on_objects_model_reset)
        self._objects_model = objects_model
        self._groups_model = groups_model
        objects_model.modelReset.connect(self._on_objects_model_reset)
        self._sync_selected_halo()

    if TYPE_CHECKING:

        @property
        def cameraMode(self) -> str:
            """Return active projection mode ('isometric' or 'perspective')."""
            ...

        @property
        def orbitYaw(self) -> float:
            """Return camera orbit yaw angle in degrees."""
            ...

        @property
        def orbitPitch(self) -> float:
            """Return camera orbit pitch angle in degrees."""
            ...

        @property
        def cameraDistance(self) -> float:
            """Return perspective camera distance from the pivot."""
            ...

        @property
        def orthoZoom(self) -> float:
            """Return orthographic magnification factor."""
            ...

        @property
        def panX(self) -> float:
            """Return camera pivot X coordinate."""
            ...

        @property
        def panY(self) -> float:
            """Return camera pivot Y coordinate."""
            ...

        @property
        def panZ(self) -> float:
            """Return camera pivot Z coordinate."""
            ...

        @property
        def selectedObjectId(self) -> str:
            """Return currently selected object ID, or empty string."""
            ...

        @property
        def selectedGroupId(self) -> str:
            """Return currently selected group ID, or empty string."""
            ...

        @property
        def hasSelectedObject(self) -> bool:
            """Return True when a valid scene object is currently selected."""
            ...

        @property
        def selectedHaloX(self) -> float:
            """Return X coordinate of the shared selection halo."""
            ...

        @property
        def selectedHaloY(self) -> float:
            """Return Y coordinate of the shared selection halo."""
            ...

        @property
        def selectedHaloZ(self) -> float:
            """Return Z coordinate of the shared selection halo."""
            ...

        @property
        def isLoading(self) -> bool:
            """Return True while scene data is loading."""
            ...

        @property
        def gridVisible(self) -> bool:
            """Return True when reference floor grid lines are visible."""
            ...

        @property
        def objectCount(self) -> int:
            """Return total number of objects currently in the scene."""
            ...

        @property
        def groupCount(self) -> int:
            """Return total number of groups currently in the scene."""
            ...

    else:

        @Property(str, notify=cameraChanged)
        def cameraMode(self) -> str:
            """Return active projection mode ('isometric' or 'perspective')."""
            return self._camera_mode

        @Property(float, notify=cameraChanged)
        def orbitYaw(self) -> float:
            """Return camera orbit yaw angle in degrees."""
            return self._orbit_yaw

        @Property(float, notify=cameraChanged)
        def orbitPitch(self) -> float:
            """Return camera orbit pitch angle in degrees."""
            return self._orbit_pitch

        @Property(float, notify=cameraChanged)
        def cameraDistance(self) -> float:
            """Return perspective camera distance from the pivot."""
            return self._camera_distance

        @Property(float, notify=cameraChanged)
        def orthoZoom(self) -> float:
            """Return orthographic magnification factor."""
            return self._ortho_zoom

        @Property(float, notify=cameraChanged)
        def panX(self) -> float:
            """Return camera pivot X coordinate."""
            return self._pan_x

        @Property(float, notify=cameraChanged)
        def panY(self) -> float:
            """Return camera pivot Y coordinate."""
            return self._pan_y

        @Property(float, notify=cameraChanged)
        def panZ(self) -> float:
            """Return camera pivot Z coordinate."""
            return self._pan_z

        @Property(str, notify=selectionChanged)
        def selectedObjectId(self) -> str:
            """Return currently selected object ID, or empty string."""
            return self._selected_object_id

        @Property(str, notify=selectionChanged)
        def selectedGroupId(self) -> str:
            """Return currently selected group ID, or empty string."""
            return self._selected_group_id

        @Property(bool, notify=selectionChanged)
        def hasSelectedObject(self) -> bool:
            """Return True when a valid scene object is currently selected."""
            return self._has_selected_object

        @Property(float, notify=selectionChanged)
        def selectedHaloX(self) -> float:
            """Return X coordinate of the shared selection halo."""
            return self._selected_halo_x

        @Property(float, notify=selectionChanged)
        def selectedHaloY(self) -> float:
            """Return Y coordinate of the shared selection halo."""
            return self._selected_halo_y

        @Property(float, notify=selectionChanged)
        def selectedHaloZ(self) -> float:
            """Return Z coordinate of the shared selection halo."""
            return self._selected_halo_z

        @Property(bool, notify=stateChanged)
        def isLoading(self) -> bool:
            """Return True while scene data is loading."""
            return self._is_loading

        @Property(bool, notify=stateChanged)
        def gridVisible(self) -> bool:
            """Return True when reference floor grid lines are visible."""
            return self._grid_visible

        @Property(int, notify=stateChanged)
        def objectCount(self) -> int:
            """Return total number of objects currently in the scene."""
            return self._object_count

        @Property(int, notify=stateChanged)
        def groupCount(self) -> int:
            """Return total number of groups currently in the scene."""
            return self._group_count

    @Slot(str)
    def setCameraMode(self, mode: str) -> None:
        """Switch camera projection mode between 'isometric' and 'perspective'."""
        normalized = mode.strip().lower()
        if normalized not in {"isometric", "perspective"}:
            return
        if normalized == self._camera_mode:
            return
        self._camera_mode = normalized
        self.cameraChanged.emit()

    @Slot(float, float)
    def orbit(self, delta_yaw: float, delta_pitch: float) -> None:
        """Rotate camera orbit yaw (wrapped) and pitch (clamped to [-85, -5])."""
        self._orbit_yaw = ((self._orbit_yaw + delta_yaw + 180.0) % 360.0) - 180.0
        self._orbit_pitch = max(-85.0, min(-5.0, self._orbit_pitch + delta_pitch))
        self.cameraChanged.emit()

    @Slot(float)
    def zoom(self, factor: float) -> None:
        """Zoom perspective distance and orthographic magnification proportionally."""
        if factor <= 0.0:
            return
        self._camera_distance = max(140.0, min(2600.0, self._camera_distance * factor))
        self._ortho_zoom = max(0.15, min(4.0, self._ortho_zoom / factor))
        self.cameraChanged.emit()

    @Slot(float, float)
    def pan(self, delta_x: float, delta_y: float) -> None:
        """Pan camera pivot along horizontal camera yaw basis vectors."""
        yaw_rad = math.radians(self._orbit_yaw)
        cos_y = math.cos(yaw_rad)
        sin_y = math.sin(yaw_rad)
        self._pan_x += (-delta_x * cos_y) + (delta_y * sin_y)
        self._pan_z += (delta_x * sin_y) + (delta_y * cos_y)
        self.cameraChanged.emit()

    @Slot()
    def resetCamera(self) -> None:
        """Restore default isometric camera angles, zoom, and pivot."""
        self._orbit_yaw = self._DEFAULT_YAW
        self._orbit_pitch = self._DEFAULT_PITCH
        self._camera_distance = self._DEFAULT_DISTANCE
        self._ortho_zoom = self._DEFAULT_ORTHO_ZOOM
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._pan_z = 0.0
        self.cameraChanged.emit()

    @Slot(str)
    def applyPresetView(self, preset: str) -> None:
        """Apply a named camera preset ('isometric', 'perspective', 'top', 'front')."""
        normalized = preset.strip().lower()
        if normalized == "isometric":
            self._camera_mode = "isometric"
            self._orbit_yaw = self._DEFAULT_YAW
            self._orbit_pitch = self._DEFAULT_PITCH
            self._camera_distance = self._DEFAULT_DISTANCE
            self._ortho_zoom = self._DEFAULT_ORTHO_ZOOM
        elif normalized == "perspective":
            self._camera_mode = "perspective"
            self._orbit_yaw = 38.0
            self._orbit_pitch = -28.0
            self._camera_distance = self._DEFAULT_DISTANCE
            self._ortho_zoom = self._DEFAULT_ORTHO_ZOOM
        elif normalized == "top":
            self._orbit_yaw = 0.0
            self._orbit_pitch = -85.0
        elif normalized == "front":
            self._orbit_yaw = 0.0
            self._orbit_pitch = -15.0
        else:
            return

        self._pan_x = 0.0
        self._pan_y = 0.0
        self._pan_z = 0.0
        self.cameraChanged.emit()

    @Slot(str)
    def selectObject(self, object_id: str) -> None:
        """Select a 3D scene object by ID, clearing any active group highlight."""
        cleaned = object_id.strip()
        changed = cleaned != self._selected_object_id or bool(self._selected_group_id)
        self._selected_object_id = cleaned
        self._selected_group_id = ""

        if self._objects_model is not None:
            self._objects_model.set_selected_object_id(cleaned)
            self._objects_model.set_selected_group_id("")
        if self._groups_model is not None:
            self._groups_model.set_selected_group_id("")

        self._sync_selected_halo()

        if changed:
            self.selectionChanged.emit()
        if cleaned:
            self.objectSelected.emit(cleaned)

    @Slot(str)
    def selectGroup(self, group_id: str) -> None:
        """Select a 3D group platform by ID and notify linked models."""
        cleaned = group_id.strip()
        changed = cleaned != self._selected_group_id or bool(self._selected_object_id)
        self._selected_group_id = cleaned
        self._selected_object_id = ""

        if self._objects_model is not None:
            self._objects_model.set_selected_object_id("")
            self._objects_model.set_selected_group_id(cleaned)
        if self._groups_model is not None:
            self._groups_model.set_selected_group_id(cleaned)

        self._sync_selected_halo()

        if changed:
            self.selectionChanged.emit()
        if cleaned:
            self.groupSelected.emit(cleaned)

    @Slot()
    def clearSelection(self) -> None:
        """Clear both object and group selections."""
        if not self._selected_object_id and not self._selected_group_id:
            return
        self._selected_object_id = ""
        self._selected_group_id = ""
        if self._objects_model is not None:
            self._objects_model.set_selected_object_id("")
            self._objects_model.set_selected_group_id("")
        if self._groups_model is not None:
            self._groups_model.set_selected_group_id("")
        self._sync_selected_halo()
        self.selectionChanged.emit()

    @Slot(bool)
    def setGridVisible(self, visible: bool) -> None:
        """Toggle visibility of the reference floor grid."""
        flag = bool(visible)
        if flag == self._grid_visible:
            return
        self._grid_visible = flag
        self.stateChanged.emit()

    def set_loading(self, loading: bool) -> None:
        """Update loading state flag and notify QML HUD."""
        flag = bool(loading)
        if flag == self._is_loading:
            return
        self._is_loading = flag
        self.stateChanged.emit()

    def set_counts(self, objects: int, groups: int) -> None:
        """Update displayed object and group counts."""
        obj_val = max(0, int(objects))
        grp_val = max(0, int(groups))
        if obj_val == self._object_count and grp_val == self._group_count:
            return
        self._object_count = obj_val
        self._group_count = grp_val
        self.stateChanged.emit()

    def _on_objects_model_reset(self) -> None:
        if self._sync_selected_halo():
            self.selectionChanged.emit()

    def _sync_selected_halo(self) -> bool:
        obj = (
            self._objects_model.get_object(self._selected_object_id)
            if self._selected_object_id and self._objects_model is not None
            else None
        )
        if obj is not None:
            next_has = True
            next_x = obj.pos_x
            next_y = obj.pos_y + (obj.scale_y * 50.0) + 18.0
            next_z = obj.pos_z
        else:
            next_has = False
            next_x = 0.0
            next_y = 0.0
            next_z = 0.0

        changed = (
            next_has != self._has_selected_object
            or next_x != self._selected_halo_x
            or next_y != self._selected_halo_y
            or next_z != self._selected_halo_z
        )
        self._has_selected_object = next_has
        self._selected_halo_x = next_x
        self._selected_halo_y = next_y
        self._selected_halo_z = next_z
        return changed
