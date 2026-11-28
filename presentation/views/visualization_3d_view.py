"""Interactive 3D scene visualization view powered by QtQuick3D and SceneProjectionService."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from application.dto.scene_dto import SceneObjectDto, SceneSnapshotDto
from application.exceptions import ApplicationError
from application.services.scene_projection_service import SceneProjectionService
from presentation.models.scene_list_model import (
    Scene3DBridge,
    SceneGroupListModel,
    SceneObjectListModel,
)
from presentation.views.base_view import BaseView
from presentation.workers.base_worker import FunctionRunnable
from presentation.workers.task_manager import BackgroundTaskManager

_PROJECTION_MODES: tuple[tuple[str, str], ...] = (
    ("Isometric", "isometric"),
    ("Perspective", "perspective"),
)
_COLOR_SCHEMES: tuple[tuple[str, str], ...] = (
    ("Status", "status"),
    ("Priority", "priority"),
    ("Category", "category"),
)
_VISUAL_STATES: tuple[tuple[str, str], ...] = (
    ("Normal", "normal"),
    ("Highlighted", "highlighted"),
    ("Warning", "warning"),
    ("Muted", "muted"),
)


def _ensure_qtquick_graphics_api() -> None:
    """Configure Software QtQuick rendering backend for headless/offscreen platforms."""
    if QGuiApplication.platformName() in {"offscreen", "minimal"}:
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)


class Visualization3DView(BaseView):
    """QtQuick3D 3D scene explorer with camera controls, hierarchy tree, and inspector."""

    view_id = "visualization_3d"
    view_title = "3D Visualization"

    def __init__(
        self,
        scene_service: SceneProjectionService | None = None,
        task_manager: BackgroundTaskManager | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._scene_service = (
            scene_service if scene_service is not None else SceneProjectionService(None)
        )
        self._task_manager = (
            task_manager if task_manager is not None else BackgroundTaskManager(self)
        )

        self._color_overrides: dict[str, str] = {}
        self._state_overrides: dict[str, str] = {}
        self._last_snapshot: SceneSnapshotDto | None = None
        self._refresh_generation: int = 0
        self._tree_items_by_key: dict[tuple[str, str], QTreeWidgetItem] = {}

        self._objects_model = SceneObjectListModel(self)
        self._groups_model = SceneGroupListModel(self)
        self._bridge = Scene3DBridge(
            objects_model=self._objects_model,
            groups_model=self._groups_model,
            parent=self,
        )

        self._setup_ui()
        self._connect_bridge_signals()
        self._update_inspector()

    @property
    def quick_widget(self) -> QQuickWidget:
        """Return the embedded QQuickWidget hosting Scene3DView.qml."""
        return self._quick_widget

    @property
    def bridge(self) -> Scene3DBridge:
        """Return the QML Scene3DBridge controller."""
        return self._bridge

    @property
    def objects_model(self) -> SceneObjectListModel:
        """Return the SceneObjectListModel bound to QML."""
        return self._objects_model

    @property
    def groups_model(self) -> SceneGroupListModel:
        """Return the SceneGroupListModel bound to QML."""
        return self._groups_model

    @property
    def hierarchy_tree(self) -> QTreeWidget:
        """Return the scene hierarchy QTreeWidget."""
        return self._hierarchy_tree

    @property
    def projection_combo(self) -> QComboBox:
        """Return the camera projection mode selector."""
        return self._projection_combo

    @property
    def color_scheme_combo(self) -> QComboBox:
        """Return the color scheme selector."""
        return self._color_scheme_combo

    @property
    def group_combo(self) -> QComboBox:
        """Return the group focus filter selector."""
        return self._group_combo

    @property
    def visual_state_combo(self) -> QComboBox:
        """Return the selected object visual state selector."""
        return self._visual_state_combo

    @property
    def inspector_fields(self) -> dict[str, QLabel]:
        """Return the dictionary of inspector QLabel read-only fields."""
        return self._inspector_fields

    def _setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setSpacing(10)

        header_layout = QHBoxLayout()
        header_label = QLabel("3D Visualization", self)
        header_font = header_label.font()
        header_font.setPointSize(header_font.pointSize() + 5)
        header_font.setBold(True)
        header_label.setFont(header_font)
        header_layout.addWidget(header_label)
        header_layout.addStretch(1)
        root_layout.addLayout(header_layout)

        root_layout.addLayout(self._build_toolbar())
        root_layout.addWidget(self._build_workspace_splitter(), 1)

    def _build_toolbar(self) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setSpacing(8)

        self._projection_combo = QComboBox(self)
        for label, mode in _PROJECTION_MODES:
            self._projection_combo.addItem(label, mode)
        self._projection_combo.currentIndexChanged.connect(self._on_projection_changed)

        self._reset_camera_btn = QPushButton("Reset Camera", self)
        self._reset_camera_btn.clicked.connect(self._bridge.resetCamera)

        self._top_view_btn = QPushButton("Top View", self)
        self._top_view_btn.clicked.connect(lambda: self._bridge.applyPresetView("top"))

        self._zoom_in_btn = QPushButton("Zoom In", self)
        self._zoom_in_btn.clicked.connect(lambda: self._bridge.zoom(0.85))

        self._zoom_out_btn = QPushButton("Zoom Out", self)
        self._zoom_out_btn.clicked.connect(lambda: self._bridge.zoom(1.18))

        self._grid_checkbox = QCheckBox("Grid", self)
        self._grid_checkbox.setChecked(True)
        self._grid_checkbox.toggled.connect(self._bridge.setGridVisible)

        self._color_scheme_combo = QComboBox(self)
        for label, scheme in _COLOR_SCHEMES:
            self._color_scheme_combo.addItem(label, scheme)
        self._color_scheme_combo.currentIndexChanged.connect(lambda _idx: self.refresh())

        self._group_combo = QComboBox(self)
        self._group_combo.addItem("All Groups", "")
        self._group_combo.currentIndexChanged.connect(self._on_group_combo_changed)

        self._sync_btn = QPushButton("Sync Scene", self)
        self._sync_btn.clicked.connect(self.refresh)

        layout.addWidget(QLabel("Projection:", self))
        layout.addWidget(self._projection_combo)
        layout.addWidget(self._reset_camera_btn)
        layout.addWidget(self._top_view_btn)
        layout.addWidget(self._zoom_in_btn)
        layout.addWidget(self._zoom_out_btn)
        layout.addWidget(self._grid_checkbox)
        layout.addWidget(QLabel("Color By:", self))
        layout.addWidget(self._color_scheme_combo)
        layout.addWidget(QLabel("Group:", self))
        layout.addWidget(self._group_combo)
        layout.addStretch(1)
        layout.addWidget(self._sync_btn)
        return layout

    def _build_workspace_splitter(self) -> QSplitter:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)

        _ensure_qtquick_graphics_api()
        self._quick_widget = QQuickWidget(splitter)
        self._quick_widget.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self._quick_widget.setMinimumSize(420, 360)

        # Keep QML context objects alive until QQuickWidget tears down its QML tree.
        self._objects_model.setParent(self._quick_widget)
        self._groups_model.setParent(self._quick_widget)
        self._bridge.setParent(self._quick_widget)

        context = self._quick_widget.rootContext()
        context.setContextProperty("bridge", self._bridge)
        context.setContextProperty("objectsModel", self._objects_model)
        context.setContextProperty("groupsModel", self._groups_model)

        self._quick_widget.statusChanged.connect(self._on_qml_status_changed)
        qml_path = Path(__file__).resolve().parent.parent / "qml" / "Scene3DView.qml"
        self._quick_widget.setSource(QUrl.fromLocalFile(str(qml_path)))

        inspector_scroll = QScrollArea(splitter)
        inspector_scroll.setWidgetResizable(True)
        inspector_scroll.setMinimumWidth(280)

        inspector_container = QWidget(inspector_scroll)
        inspector_layout = QVBoxLayout(inspector_container)
        inspector_layout.setSpacing(10)

        self._hierarchy_tree = QTreeWidget(inspector_container)
        self._hierarchy_tree.setHeaderLabels(["Scene Hierarchy"])
        self._hierarchy_tree.setMinimumHeight(180)
        self._hierarchy_tree.currentItemChanged.connect(self._on_tree_item_changed)

        inspector_layout.addWidget(self._hierarchy_tree, 1)
        inspector_layout.addWidget(self._build_inspector_group(inspector_container))
        inspector_layout.addWidget(self._build_appearance_group(inspector_container))

        inspector_scroll.setWidget(inspector_container)

        splitter.addWidget(self._quick_widget)
        splitter.addWidget(inspector_scroll)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([760, 300])
        return splitter

    def _build_inspector_group(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox("Selected Object", parent)
        form = QFormLayout(group)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        field_specs: tuple[tuple[str, str], ...] = (
            ("code", "Code:"),
            ("title", "Title:"),
            ("group", "Group / Category:"),
            ("status", "Status:"),
            ("priority", "Priority:"),
            ("geometry", "Geometry:"),
            ("coordinates", "Coordinates:"),
            ("visual_state", "Visual State:"),
            ("tags", "Tags:"),
            ("description", "Description:"),
            ("source", "Source:"),
        )

        self._inspector_fields: dict[str, QLabel] = {}
        for key, label_text in field_specs:
            value_label = QLabel("-", group)
            value_label.setWordWrap(True)
            self._inspector_fields[key] = value_label
            form.addRow(label_text, value_label)

        return group

    def _build_appearance_group(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox("Appearance Overrides", parent)
        layout = QVBoxLayout(group)
        layout.setSpacing(8)

        state_row = QHBoxLayout()
        state_row.addWidget(QLabel("Visual State:", group))
        self._visual_state_combo = QComboBox(group)
        for label, state_value in _VISUAL_STATES:
            self._visual_state_combo.addItem(label, state_value)
        self._visual_state_combo.currentIndexChanged.connect(self._on_visual_state_changed)
        state_row.addWidget(self._visual_state_combo, 1)
        layout.addLayout(state_row)

        buttons_row = QHBoxLayout()
        self._custom_color_btn = QPushButton("Pick Color...", group)
        self._custom_color_btn.clicked.connect(self._on_pick_color_clicked)

        self._reset_appearance_btn = QPushButton("Reset Appearance", group)
        self._reset_appearance_btn.clicked.connect(self._on_reset_appearance_clicked)

        buttons_row.addWidget(self._custom_color_btn)
        buttons_row.addWidget(self._reset_appearance_btn)
        layout.addLayout(buttons_row)
        return group

    def _connect_bridge_signals(self) -> None:
        self._bridge.cameraChanged.connect(self._sync_projection_combo_from_bridge)
        self._bridge.objectSelected.connect(self._on_bridge_object_selected)
        self._bridge.groupSelected.connect(self._on_bridge_group_selected)
        self._bridge.selectionChanged.connect(self._on_bridge_selection_changed)

    def on_activated(self) -> None:
        """Build or refresh the 3D scene projection when the view becomes active."""
        self.refresh()

    def refresh(self) -> None:
        """Load records synchronously from SceneProjectionService and update the 3D scene."""
        self._refresh_generation += 1
        scheme = self._current_color_scheme()
        self._bridge.set_loading(True)
        self.busy_state_changed.emit(True, "Building 3D scene...", None, False)

        try:
            snapshot = self._scene_service.load_scene(
                color_scheme=scheme,
                color_overrides=dict(self._color_overrides),
                state_overrides=dict(self._state_overrides),
            )
            self._apply_snapshot(snapshot)
        except ApplicationError as exc:
            self.error_occurred.emit("3D Scene Error", str(exc))
            return
        finally:
            self._bridge.set_loading(False)
            self.busy_state_changed.emit(False, "Ready", None, False)

        self.status_message_requested.emit(
            f"3D scene loaded: {snapshot.total_objects} objects in "
            f"{len(snapshot.groups)} groups ({snapshot.source_label}).",
            3000,
        )

    def refresh_async(self) -> FunctionRunnable | None:
        """Project the 3D scene asynchronously on QThreadPool and apply on GUI thread."""
        self._refresh_generation += 1
        generation = self._refresh_generation
        scheme = self._current_color_scheme()
        color_overrides = dict(self._color_overrides)
        state_overrides = dict(self._state_overrides)
        service = self._scene_service

        self._bridge.set_loading(True)
        self.busy_state_changed.emit(True, "Building 3D scene...", None, False)

        def _build() -> SceneSnapshotDto:
            return service.load_scene(
                color_scheme=scheme,
                color_overrides=color_overrides,
                state_overrides=state_overrides,
            )

        def _on_success(snapshot: SceneSnapshotDto) -> None:
            if generation != self._refresh_generation:
                return
            self._apply_snapshot(snapshot)
            self.status_message_requested.emit(
                f"3D scene loaded: {snapshot.total_objects} objects in "
                f"{len(snapshot.groups)} groups ({snapshot.source_label}).",
                3000,
            )

        def _on_error(exc: Exception) -> None:
            if generation != self._refresh_generation:
                return
            self.error_occurred.emit("3D Scene Error", str(exc))

        def _on_finished() -> None:
            if generation != self._refresh_generation:
                return
            self._bridge.set_loading(False)
            self.busy_state_changed.emit(False, "Ready", None, False)

        return self._task_manager.run_in_pool(
            _build,
            on_success=_on_success,
            on_error=_on_error,
            on_finished=_on_finished,
            context=self,
        )

    def set_object_custom_color(self, object_id: str, color_hex: str) -> bool:
        """Apply and remember a custom hex color override for a specific 3D object."""
        cleaned_id = object_id.strip()
        cleaned_color = color_hex.strip()
        if not cleaned_id or not cleaned_color:
            return False
        self._color_overrides[cleaned_id] = cleaned_color
        updated = self._objects_model.update_object_appearance(
            cleaned_id,
            color_hex=cleaned_color,
        )
        if updated and cleaned_id == self._bridge.selectedObjectId:
            self._update_inspector()
        return updated

    def set_object_visual_state(self, object_id: str, visual_state: str) -> bool:
        """Apply and remember a visual state override for a specific 3D object."""
        cleaned_id = object_id.strip()
        cleaned_state = visual_state.strip().lower()
        if not cleaned_id or not cleaned_state:
            return False
        self._state_overrides[cleaned_id] = cleaned_state
        updated = self._objects_model.update_object_appearance(
            cleaned_id,
            visual_state=cleaned_state,
        )
        if updated and cleaned_id == self._bridge.selectedObjectId:
            self._update_inspector()
        return updated

    def reset_object_appearance(self, object_id: str) -> None:
        """Clear color and visual-state overrides for object_id and refresh defaults."""
        cleaned_id = object_id.strip()
        if not cleaned_id:
            return
        self._color_overrides.pop(cleaned_id, None)
        self._state_overrides.pop(cleaned_id, None)
        self.refresh()

    def _apply_snapshot(self, snapshot: SceneSnapshotDto) -> None:
        previous_object_id = self._bridge.selectedObjectId
        previous_group_id = self._bridge.selectedGroupId

        self._last_snapshot = snapshot
        self._groups_model.set_groups(snapshot.groups)
        self._objects_model.set_objects(snapshot.objects)
        self._bridge.set_counts(snapshot.total_objects, len(snapshot.groups))

        self._populate_group_combo(snapshot, previous_group_id)
        self._populate_hierarchy_tree(snapshot)

        if previous_object_id and self._objects_model.get_object(previous_object_id) is not None:
            self._bridge.selectObject(previous_object_id)
        elif previous_group_id and self._groups_model.get_group(previous_group_id) is not None:
            self._bridge.selectGroup(previous_group_id)
        else:
            self._bridge.clearSelection()

        self._update_inspector()

    def _populate_group_combo(
        self,
        snapshot: SceneSnapshotDto,
        selected_group_id: str,
    ) -> None:
        with QSignalBlocker(self._group_combo):
            self._group_combo.clear()
            self._group_combo.addItem("All Groups", "")
            for group in snapshot.groups:
                self._group_combo.addItem(f"{group.label} ({group.object_count})", group.group_id)
            if selected_group_id:
                idx = self._group_combo.findData(selected_group_id)
                self._group_combo.setCurrentIndex(idx if idx >= 0 else 0)

    def _populate_hierarchy_tree(self, snapshot: SceneSnapshotDto) -> None:
        self._tree_items_by_key.clear()
        objects_by_group: dict[str, list[SceneObjectDto]] = {}
        for obj in snapshot.objects:
            objects_by_group.setdefault(obj.group_id, []).append(obj)

        with QSignalBlocker(self._hierarchy_tree):
            self._hierarchy_tree.clear()
            for group in snapshot.groups:
                group_item = QTreeWidgetItem(
                    [f"{group.label} ({group.object_count})"]
                )
                group_item.setData(0, Qt.ItemDataRole.UserRole, ("group", group.group_id))
                self._tree_items_by_key[("group", group.group_id)] = group_item

                for obj in objects_by_group.get(group.group_id, []):
                    child = QTreeWidgetItem([f"{obj.code} — {obj.title}"])
                    child.setData(0, Qt.ItemDataRole.UserRole, ("object", obj.object_id))
                    group_item.addChild(child)
                    self._tree_items_by_key[("object", obj.object_id)] = child

                self._hierarchy_tree.addTopLevelItem(group_item)
                group_item.setExpanded(True)

    def _current_color_scheme(self) -> str:
        data = self._color_scheme_combo.currentData()
        return str(data) if data else "status"

    def _on_qml_status_changed(self, status: QQuickWidget.Status) -> None:
        if status == QQuickWidget.Status.Error:
            errors = "; ".join(err.toString() for err in self._quick_widget.errors())
            self.error_occurred.emit(
                "3D Viewport Error",
                errors or "Failed to load Scene3DView.qml",
            )

    def _on_projection_changed(self) -> None:
        mode = self._projection_combo.currentData()
        if isinstance(mode, str):
            self._bridge.setCameraMode(mode)

    def _sync_projection_combo_from_bridge(self) -> None:
        idx = self._projection_combo.findData(self._bridge.cameraMode)
        if idx >= 0 and idx != self._projection_combo.currentIndex():
            with QSignalBlocker(self._projection_combo):
                self._projection_combo.setCurrentIndex(idx)

    def _on_group_combo_changed(self) -> None:
        group_id = str(self._group_combo.currentData() or "")
        if group_id:
            self._bridge.selectGroup(group_id)
        else:
            self._bridge.clearSelection()

    def _on_tree_item_changed(
        self,
        current: QTreeWidgetItem | None,
        _previous: QTreeWidgetItem | None,
    ) -> None:
        if current is None:
            return
        payload = current.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(payload, tuple) or len(payload) != 2:
            return
        kind, target_id = payload
        if kind == "object":
            self._bridge.selectObject(str(target_id))
        elif kind == "group":
            self._bridge.selectGroup(str(target_id))

    def _on_bridge_object_selected(self, object_id: str) -> None:
        item = self._tree_items_by_key.get(("object", object_id))
        if item is not None:
            with QSignalBlocker(self._hierarchy_tree):
                self._hierarchy_tree.setCurrentItem(item)
        with QSignalBlocker(self._group_combo):
            self._group_combo.setCurrentIndex(0)

    def _on_bridge_group_selected(self, group_id: str) -> None:
        item = self._tree_items_by_key.get(("group", group_id))
        if item is not None:
            with QSignalBlocker(self._hierarchy_tree):
                self._hierarchy_tree.setCurrentItem(item)
        idx = self._group_combo.findData(group_id)
        if idx >= 0 and idx != self._group_combo.currentIndex():
            with QSignalBlocker(self._group_combo):
                self._group_combo.setCurrentIndex(idx)

    def _on_bridge_selection_changed(self) -> None:
        if not self._bridge.selectedObjectId and not self._bridge.selectedGroupId:
            with QSignalBlocker(self._hierarchy_tree):
                self._hierarchy_tree.clearSelection()
                selection_model = self._hierarchy_tree.selectionModel()
                if selection_model is not None:
                    selection_model.clearCurrentIndex()
            with QSignalBlocker(self._group_combo):
                self._group_combo.setCurrentIndex(0)
        self._update_inspector()

    def _on_visual_state_changed(self) -> None:
        object_id = self._bridge.selectedObjectId
        if not object_id:
            return
        state_value = str(self._visual_state_combo.currentData() or "normal")
        self.set_object_visual_state(object_id, state_value)

    def _on_pick_color_clicked(self) -> None:
        object_id = self._bridge.selectedObjectId
        if not object_id:
            return
        obj = self._objects_model.get_object(object_id)
        initial = QColor(obj.color_hex) if obj is not None else QColor("#38bdf8")
        chosen = QColorDialog.getColor(initial, self, "Select Object Color")
        if chosen.isValid():
            self.set_object_custom_color(object_id, chosen.name())

    def _on_reset_appearance_clicked(self) -> None:
        object_id = self._bridge.selectedObjectId
        if object_id:
            self.reset_object_appearance(object_id)
            return
        if self._color_overrides or self._state_overrides:
            self._color_overrides.clear()
            self._state_overrides.clear()
            self.refresh()

    def _update_inspector(self) -> None:
        source_text = (
            self._last_snapshot.source_label
            if self._last_snapshot is not None
            else "-"
        )
        object_id = self._bridge.selectedObjectId
        group_id = self._bridge.selectedGroupId

        obj = self._objects_model.get_object(object_id) if object_id else None
        if obj is not None:
            self._inspector_fields["code"].setText(obj.code)
            self._inspector_fields["title"].setText(obj.title)
            self._inspector_fields["group"].setText(obj.category)
            self._inspector_fields["status"].setText(obj.status)
            self._inspector_fields["priority"].setText(str(obj.priority))
            self._inspector_fields["geometry"].setText(obj.geometry_type)
            self._inspector_fields["coordinates"].setText(
                f"({obj.pos_x:.1f}, {obj.pos_y:.1f}, {obj.pos_z:.1f})"
            )
            self._inspector_fields["visual_state"].setText(obj.visual_state)
            self._inspector_fields["tags"].setText(", ".join(obj.tags) if obj.tags else "-")
            self._inspector_fields["description"].setText(obj.description or "-")
            self._inspector_fields["source"].setText(source_text)

            with QSignalBlocker(self._visual_state_combo):
                idx = self._visual_state_combo.findData(obj.visual_state)
                if idx >= 0:
                    self._visual_state_combo.setCurrentIndex(idx)
            self._visual_state_combo.setEnabled(True)
            self._custom_color_btn.setEnabled(True)
            self._reset_appearance_btn.setEnabled(True)
            return

        group = self._groups_model.get_group(group_id) if group_id else None
        for key in (
            "code",
            "title",
            "group",
            "status",
            "priority",
            "geometry",
            "coordinates",
            "visual_state",
            "tags",
            "description",
        ):
            self._inspector_fields[key].setText("-")
        self._inspector_fields["source"].setText(source_text)

        if group is not None:
            self._inspector_fields["group"].setText(group.label)
            self._inspector_fields["title"].setText(f"Group ({group.object_count} objects)")
            self._inspector_fields["coordinates"].setText(
                f"({group.center_x:.1f}, 0.0, {group.center_z:.1f})"
            )

        self._visual_state_combo.setEnabled(False)
        self._custom_color_btn.setEnabled(False)
        self._reset_appearance_btn.setEnabled(
            bool(self._color_overrides or self._state_overrides)
        )
