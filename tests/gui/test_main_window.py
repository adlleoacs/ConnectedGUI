"""GUI tests for MainWindow shell, navigation, status bar, and error handling."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QToolBar
import pytest
from pytestqt.qtbot import QtBot

from application.dto.settings_dto import ApplicationSettingsDto
from presentation.views.base_view import BaseView
from presentation.windows.main_window import MainWindow


@pytest.fixture
def main_window(
    qtbot: QtBot,
    sample_settings_dto: ApplicationSettingsDto,
) -> MainWindow:
    """Create and display a MainWindow without persisting QSettings state."""
    window = MainWindow(sample_settings_dto, persist_window_state=False)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    return window


def test_main_window_initial_shell_and_route(
    main_window: MainWindow,
    sample_settings_dto: ApplicationSettingsDto,
) -> None:
    """MainWindow initializes title, menus, toolbar, status bar, sidebar, and dashboard."""
    assert main_window.windowTitle() == sample_settings_dto.app_name
    assert main_window.current_route() == "dashboard"
    assert main_window.sidebar.active_route() == "dashboard"

    current_widget = main_window.stacked_widget.currentWidget()
    assert isinstance(current_widget, BaseView)
    assert current_widget.view_id == "dashboard"

    menu_titles = [action.text() for action in main_window.menuBar().actions()]
    assert "&File" in menu_titles
    assert "&View" in menu_titles
    assert "&Help" in menu_titles

    toolbar = main_window.findChild(QToolBar, "MainToolBar")
    assert toolbar is not None
    assert main_window.statusBar().currentMessage() == "Ready"
    assert main_window.sidebar.list_widget.count() == 5


def test_navigate_to_switches_routes_and_rejects_unknown(
    main_window: MainWindow,
    qtbot: QtBot,
) -> None:
    """navigate_to switches across all registered routes and rejects unknown routes."""
    for route_id in ("local_data", "rest_api", "visualization_3d", "settings", "dashboard"):
        with qtbot.waitSignal(main_window.view_changed, timeout=1000) as blocker:
            switched = main_window.navigate_to(route_id)
        assert switched is True
        assert blocker.args == [route_id]
        assert main_window.current_route() == route_id
        assert main_window.sidebar.active_route() == route_id

        active_widget = main_window.stacked_widget.currentWidget()
        assert isinstance(active_widget, BaseView)
        assert active_widget.view_id == route_id

    assert main_window.navigate_to("nonexistent_route") is False
    assert main_window.current_route() == "dashboard"


def test_sidebar_click_navigates_across_routes(
    main_window: MainWindow,
    qtbot: QtBot,
) -> None:
    """Clicking sidebar items navigates MainWindow to the corresponding route."""
    list_widget = main_window.sidebar.list_widget
    routes_by_index: dict[str, int] = {}
    for index in range(list_widget.count()):
        item = list_widget.item(index)
        route_id = item.data(Qt.ItemDataRole.UserRole)
        routes_by_index[route_id] = index

    for route_id in ("local_data", "rest_api", "visualization_3d", "settings", "dashboard"):
        item = list_widget.item(routes_by_index[route_id])
        rect = list_widget.visualItemRect(item)
        qtbot.mouseClick(
            list_widget.viewport(),
            Qt.MouseButton.LeftButton,
            pos=rect.center(),
        )
        assert main_window.current_route() == route_id


def test_dashboard_quick_action_buttons_navigate(
    main_window: MainWindow,
    qtbot: QtBot,
) -> None:
    """Dashboard quick-navigation buttons switch to local_data, rest_api, visualization_3d, and settings."""
    button_targets = [
        ("Open Local Database", "local_data"),
        ("Open REST API", "rest_api"),
        ("Open 3D Visualization", "visualization_3d"),
        ("Open Settings", "settings"),
    ]

    for button_text, expected_route in button_targets:
        assert main_window.navigate_to("dashboard") is True
        dashboard_view = main_window.stacked_widget.currentWidget()
        assert isinstance(dashboard_view, BaseView)
        assert dashboard_view.view_id == "dashboard"

        buttons = {
            btn.text(): btn for btn in dashboard_view.findChildren(QPushButton)
        }
        assert button_text in buttons

        with qtbot.waitSignal(main_window.view_changed, timeout=1000) as blocker:
            qtbot.mouseClick(buttons[button_text], Qt.MouseButton.LeftButton)

        assert blocker.args == [expected_route]
        assert main_window.current_route() == expected_route


def test_set_busy_toggles_status_indicator_and_cancel_signal(
    main_window: MainWindow,
    qtbot: QtBot,
) -> None:
    """set_busy updates StatusIndicatorWidget visibility, label, progress, and cancel."""
    indicator = main_window.status_indicator

    assert indicator.progress_bar.isVisible() is False
    assert indicator.cancel_button.isVisible() is False
    assert indicator.status_label.text() == "Ready"

    main_window.set_busy(True, "Loading...")
    assert indicator.progress_bar.isVisible() is True
    assert indicator.progress_bar.minimum() == 0
    assert indicator.progress_bar.maximum() == 0
    assert indicator.status_label.text() == "Loading..."
    assert indicator.cancel_button.isVisible() is False

    main_window.set_busy(True, "Syncing...", progress=45, cancellable=True)
    assert indicator.progress_bar.isVisible() is True
    assert indicator.progress_bar.maximum() == 100
    assert indicator.progress_bar.value() == 45
    assert indicator.status_label.text() == "Syncing..."
    assert indicator.cancel_button.isVisible() is True

    with qtbot.waitSignal(indicator.cancel_requested, timeout=1000):
        qtbot.mouseClick(indicator.cancel_button, Qt.MouseButton.LeftButton)

    main_window.set_busy(False)
    assert indicator.progress_bar.isVisible() is False
    assert indicator.cancel_button.isVisible() is False
    assert indicator.status_label.text() == "Ready"


def test_view_status_message_requested_updates_status_bar(
    main_window: MainWindow,
) -> None:
    """Emitting status_message_requested from an active view updates QStatusBar."""
    active_view = main_window.stacked_widget.currentWidget()
    assert isinstance(active_view, BaseView)

    active_view.status_message_requested.emit("Records synchronized.", 3000)
    assert main_window.statusBar().currentMessage() == "Records synchronized."


def test_show_error_non_modal_emits_signal_and_updates_status_bar(
    main_window: MainWindow,
    qtbot: QtBot,
) -> None:
    """show_error(..., modal=False) emits error_displayed and shows status without blocking."""
    with qtbot.waitSignal(main_window.error_displayed, timeout=1000) as blocker:
        main_window.show_error("Title", "Message", modal=False)

    assert blocker.args == ["Title", "Message"]
    assert main_window.statusBar().currentMessage() == "Error: Message"
