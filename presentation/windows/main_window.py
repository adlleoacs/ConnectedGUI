"""Main application window coordinating navigation, menus, views, and status."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QSettings, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QMainWindow,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QToolBar,
    QWidget,
)

from application.dto.settings_dto import ApplicationSettingsDto
from application.services.record_service import RecordService
from application.services.remote_item_service import RemoteItemService
from application.services.scene_projection_service import SceneProjectionService
from application.workflows.data_sync_workflow import DataSyncWorkflow
from presentation.views.base_view import BaseView
from presentation.views.dashboard_view import DashboardView
from presentation.views.local_data_view import LocalDataView
from presentation.views.rest_api_view import RestApiView
from presentation.views.settings_view import SettingsView
from presentation.views.visualization_3d_view import Visualization3DView
from presentation.widgets.navigation_sidebar import NavigationSidebar
from presentation.widgets.status_indicator import StatusIndicatorWidget
from presentation.workers.task_manager import BackgroundTaskManager


class MainWindow(QMainWindow):
    """Primary desktop shell managing navigation, views, menus, and window state."""

    _SETTINGS_ORGANIZATION = "DataManager"
    _SETTINGS_APPLICATION = "DataManagerApp"
    _GEOMETRY_KEY = "window/geometry"
    _STATE_KEY = "window/state"

    view_changed = Signal(str)
    error_displayed = Signal(str, str)
    cancel_requested = Signal()

    def __init__(
        self,
        settings_dto: ApplicationSettingsDto,
        persist_window_state: bool = True,
        parent: QWidget | None = None,
        *,
        record_service: RecordService | None = None,
        remote_item_service: RemoteItemService | None = None,
        data_sync_workflow: DataSyncWorkflow | None = None,
        scene_projection_service: SceneProjectionService | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings_dto = settings_dto
        self._persist_window_state = persist_window_state
        self._record_service = record_service
        self._remote_item_service = remote_item_service
        self._data_sync_workflow = data_sync_workflow
        self._scene_projection_service = scene_projection_service
        self._views: dict[str, BaseView] = {}
        self._route_actions: dict[str, QAction] = {}
        self._current_route: str = ""
        self._task_manager = BackgroundTaskManager(self)

        self.setWindowTitle(settings_dto.app_name)
        self.resize(1120, 720)

        self._setup_central_workspace()
        self._setup_actions_and_bars()
        self._setup_status_bar()
        self._register_default_views()

        if self._persist_window_state:
            self._restore_window_state()

        self.navigate_to("dashboard")

    @property
    def sidebar(self) -> NavigationSidebar:
        """Return the navigation sidebar widget."""
        return self._sidebar

    @property
    def stacked_widget(self) -> QStackedWidget:
        """Return the central stacked view container."""
        return self._stacked_widget

    @property
    def status_indicator(self) -> StatusIndicatorWidget:
        """Return the status bar busy/progress indicator widget."""
        return self._status_indicator

    @property
    def task_manager(self) -> BackgroundTaskManager:
        """Return the BackgroundTaskManager coordinating window background tasks."""
        return self._task_manager

    @property
    def visualization_3d_view(self) -> Visualization3DView:
        """Return the 3D visualization view."""
        return self._visualization_3d_view

    def _setup_central_workspace(self) -> None:
        self._splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._sidebar = NavigationSidebar(self._splitter)
        self._sidebar.setMinimumWidth(180)
        self._sidebar.route_selected.connect(self.navigate_to)

        self._stacked_widget = QStackedWidget(self._splitter)

        self._splitter.addWidget(self._sidebar)
        self._splitter.addWidget(self._stacked_widget)
        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setSizes([220, 900])

        self.setCentralWidget(self._splitter)

    def _setup_actions_and_bars(self) -> None:
        style = self.style()

        self._refresh_action = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_BrowserReload),
            "&Refresh",
            self,
        )
        self._refresh_action.setShortcut(QKeySequence("F5"))
        self._refresh_action.setStatusTip("Refresh the active view")
        self._refresh_action.triggered.connect(self.refresh_current_view)

        self._exit_action = QAction("E&xit", self)
        self._exit_action.setShortcut(QKeySequence("Ctrl+Q"))
        self._exit_action.setStatusTip("Close the application")
        self._exit_action.triggered.connect(self.close)

        self._about_action = QAction("&About", self)
        self._about_action.setStatusTip("About this application")
        self._about_action.triggered.connect(self._show_about_dialog)

        self._view_action_group = QActionGroup(self)
        self._view_action_group.setExclusive(True)

        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu("&File")
        file_menu.addAction(self._refresh_action)
        file_menu.addSeparator()
        file_menu.addAction(self._exit_action)

        self._view_menu = menu_bar.addMenu("&View")

        help_menu = menu_bar.addMenu("&Help")
        help_menu.addAction(self._about_action)

        self._toolbar = QToolBar("Navigation", self)
        self._toolbar.setObjectName("MainToolBar")
        self._toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self._toolbar)

    def _setup_status_bar(self) -> None:
        self._status_indicator = StatusIndicatorWidget(self)
        self._status_indicator.cancel_requested.connect(self._on_status_cancel_requested)
        status_bar = self.statusBar()
        status_bar.addPermanentWidget(self._status_indicator)
        status_bar.showMessage("Ready")

    def _register_default_views(self) -> None:
        style = self.style()
        self._dashboard_view = DashboardView(
            self._settings_dto,
            record_service=self._record_service,
            remote_item_service=self._remote_item_service,
            parent=self,
        )
        self._local_data_view = LocalDataView(
            record_service=self._record_service,
            data_sync_workflow=self._data_sync_workflow,
            parent=self,
            task_manager=self._task_manager,
        )
        self._rest_api_view = RestApiView(
            self._settings_dto,
            remote_item_service=self._remote_item_service,
            parent=self,
        )
        scene_service = (
            self._scene_projection_service
            if self._scene_projection_service is not None
            else SceneProjectionService(self._record_service)
        )
        self._visualization_3d_view = Visualization3DView(
            scene_service=scene_service,
            task_manager=self._task_manager,
            parent=self,
        )
        self._settings_view = SettingsView(
            self._settings_dto,
            remote_item_service=self._remote_item_service,
            parent=self,
        )
        route_specs: list[tuple[BaseView, QStyle.StandardPixmap]] = [
            (self._dashboard_view, QStyle.StandardPixmap.SP_DesktopIcon),
            (self._local_data_view, QStyle.StandardPixmap.SP_DriveHDIcon),
            (self._rest_api_view, QStyle.StandardPixmap.SP_DriveNetIcon),
            (self._visualization_3d_view, QStyle.StandardPixmap.SP_FileDialogContentsView),
            (self._settings_view, QStyle.StandardPixmap.SP_FileDialogDetailedView),
        ]

        for view, icon_pixmap in route_specs:
            icon = style.standardIcon(icon_pixmap)
            self._views[view.view_id] = view
            self._stacked_widget.addWidget(view)
            self._sidebar.add_item(view.view_id, view.view_title, icon)

            view.status_message_requested.connect(self.show_status)
            view.error_occurred.connect(self.show_error)
            view.navigation_requested.connect(self.navigate_to)
            view.busy_state_changed.connect(self.set_busy)

            action = QAction(icon, view.view_title, self)
            action.setCheckable(True)
            action.triggered.connect(
                lambda _checked=False, route_id=view.view_id: self.navigate_to(route_id)
            )
            self._view_action_group.addAction(action)
            self._route_actions[view.view_id] = action
            self._view_menu.addAction(action)
            self._toolbar.addAction(action)

        self._toolbar.addSeparator()
        self._toolbar.addAction(self._refresh_action)

    def navigate_to(self, route_id: str) -> bool:
        """Switch the active view to ``route_id`` and run lifecycle hooks."""
        target_view = self._views.get(route_id)
        if target_view is None:
            return False

        if self._current_route == route_id:
            self._sync_navigation_indicators(route_id)
            return True

        previous_view = self._views.get(self._current_route)
        if previous_view is not None:
            previous_view.on_deactivated()

        self._stacked_widget.setCurrentWidget(target_view)
        self._current_route = route_id
        self._sync_navigation_indicators(route_id)
        target_view.on_activated()
        self.view_changed.emit(route_id)
        return True

    def current_route(self) -> str:
        """Return the currently active view route identifier."""
        return self._current_route

    def set_busy(
        self,
        busy: bool,
        message: str = "",
        progress: int | None = None,
        cancellable: bool = False,
    ) -> None:
        """Update the status bar busy and progress indicator."""
        self._status_indicator.set_busy(
            busy,
            message=message,
            progress=progress,
            cancellable=cancellable,
        )

    def show_status(self, message: str, timeout_ms: int = 4000) -> None:
        """Display a transient message in the main status bar."""
        self.statusBar().showMessage(message, timeout_ms)

    def show_error(self, title: str, message: str, modal: bool = True) -> None:
        """Notify listeners, update the status bar, and optionally show a modal dialog."""
        self.error_displayed.emit(title, message)
        self.show_status(f"Error: {message}", 5000)
        if modal:
            QMessageBox.critical(self, title, message)

    def refresh_current_view(self) -> None:
        """Trigger refresh on the currently active view."""
        view = self._views.get(self._current_route)
        if view is not None:
            view.refresh()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Shut down background tasks and persist window geometry/state before closing."""
        self._task_manager.shutdown()
        if self._remote_item_service is not None:
            self._remote_item_service.cancel_all()
        if self._persist_window_state:
            self._save_window_state()
        super().closeEvent(event)

    def _on_status_cancel_requested(self) -> None:
        self.cancel_requested.emit()
        self._task_manager.cancel_all()
        if self._rest_api_view.has_active_request():
            self._rest_api_view.cancel_active_request()
        elif self._remote_item_service is not None:
            self._remote_item_service.cancel_all()

    def _sync_navigation_indicators(self, route_id: str) -> None:
        self._sidebar.set_active_route(route_id)
        action = self._route_actions.get(route_id)
        if action is not None and not action.isChecked():
            action.setChecked(True)

    def _show_about_dialog(self) -> None:
        QMessageBox.about(
            self,
            f"About {self._settings_dto.app_name}",
            (
                f"{self._settings_dto.app_name} v{self._settings_dto.app_version}\n\n"
                "Modular PySide6 desktop application for local SQLite persistence "
                "and REST API integration."
            ),
        )

    def _restore_window_state(self) -> None:
        settings = QSettings(self._SETTINGS_ORGANIZATION, self._SETTINGS_APPLICATION)
        geometry = settings.value(self._GEOMETRY_KEY)
        if isinstance(geometry, QByteArray) and not geometry.isEmpty():
            self.restoreGeometry(geometry)

        state = settings.value(self._STATE_KEY)
        if isinstance(state, QByteArray) and not state.isEmpty():
            self.restoreState(state)

    def _save_window_state(self) -> None:
        settings = QSettings(self._SETTINGS_ORGANIZATION, self._SETTINGS_APPLICATION)
        settings.setValue(self._GEOMETRY_KEY, self.saveGeometry())
        settings.setValue(self._STATE_KEY, self.saveState())
