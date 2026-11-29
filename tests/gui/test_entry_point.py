"""Regression tests for the main.py composition root startup order."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

import main
from infrastructure.configuration.settings import AppConfig, ConfigManager
from infrastructure.dependency_container import DependencyContainer


def test_surface_format_configured_only_after_qapplication_exists(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """QQuick3D.idealSurfaceFormat() segfaults without a QGuiApplication.

    create_application() must construct (or reuse) the QApplication before it
    configures the default QtQuick3D surface format.
    """
    for env_var in (
        "DATAMANAGER_DB_PATH",
        "DATAMANAGER_REST_BASE_URL",
        "DATAMANAGER_LOG_LEVEL",
        "DATAMANAGER_REST_API_TOKEN",
    ):
        monkeypatch.delenv(env_var, raising=False)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)

    config_path = tmp_path / "config" / "settings.json"
    app_config = AppConfig()
    app_config.database.path = tmp_path / "data" / "datamanager.db"
    app_config.logging.log_dir = tmp_path / "logs"
    ConfigManager(config_path=config_path).save(app_config)
    monkeypatch.setattr(
        main, "DependencyContainer", lambda: DependencyContainer(config_path=config_path)
    )

    app_present_at_call: list[bool] = []
    monkeypatch.setattr(
        main,
        "configure_default_surface_format",
        lambda: app_present_at_call.append(QApplication.instance() is not None),
    )

    app, container, window = main.create_application([])
    try:
        assert app is qapp
        assert app_present_at_call == [True]
    finally:
        window.close()
        window.deleteLater()
        container.shutdown()
