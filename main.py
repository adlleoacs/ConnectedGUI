"""Application entry point and Composition Root wiring."""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtQuick3D import QQuick3D
from PySide6.QtWidgets import QApplication

from infrastructure.dependency_container import DependencyContainer
from infrastructure.error_handling import install_exception_hook
from presentation.windows.main_window import MainWindow


def create_application(
    argv: list[str] | None = None,
) -> tuple[QApplication, DependencyContainer, MainWindow]:
    """Initialize Qt application, dependency container, and main window."""
    if os.environ.get("QT_QPA_PLATFORM") not in {"offscreen", "minimal"}:
        QSurfaceFormat.setDefaultFormat(QQuick3D.idealSurfaceFormat(4))

    existing_app = QApplication.instance()
    if isinstance(existing_app, QApplication):
        app = existing_app
    else:
        app = QApplication(sys.argv if argv is None else argv)

    container = DependencyContainer()
    container.initialize()
    settings_dto = container.get_settings_dto()

    app.setApplicationName("Data Manager")
    app.setOrganizationName("DataManager")
    app.setApplicationVersion(settings_dto.app_version)

    window = MainWindow(
        settings_dto,
        record_service=container.record_service,
        remote_item_service=container.remote_item_service,
        data_sync_workflow=container.data_sync_workflow,
        scene_projection_service=container.scene_projection_service,
    )

    def _forward_error(title: str, message: str) -> None:
        QTimer.singleShot(0, window, lambda: window.show_error(title, message))

    install_exception_hook(container.logger, on_error=_forward_error)
    app.aboutToQuit.connect(container.shutdown)

    return app, container, window


def main() -> int:
    """Launch the Data Manager desktop application."""
    app, _container, window = create_application()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
