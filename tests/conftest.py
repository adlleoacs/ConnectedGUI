"""Shared pytest fixtures for the Data Manager test suite."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from application.dto.settings_dto import ApplicationSettingsDto
from infrastructure.configuration.settings import AppConfig, ConfigManager
from infrastructure.dependency_container import DependencyContainer


@pytest.fixture
def tmp_config_manager(tmp_path: Path) -> ConfigManager:
    """Return a ConfigManager pointing to a temporary JSON configuration file."""
    return ConfigManager(config_path=tmp_path / "config" / "settings.json")


@pytest.fixture
def sample_settings_dto(tmp_path: Path) -> ApplicationSettingsDto:
    """Return a sample ApplicationSettingsDto using temporary storage paths."""
    return ApplicationSettingsDto(
        app_name="Data Manager",
        app_version="0.1.0",
        database_path=str(tmp_path / "data" / "datamanager.db"),
        rest_base_url="https://api.example.com/v1",
        rest_timeout_ms=10000,
        rest_auth_configured=False,
        log_level="INFO",
        log_file_path=str(tmp_path / "logs" / "datamanager.log"),
    )


@pytest.fixture
def container(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[DependencyContainer]:
    """Provide an initialized DependencyContainer isolated to temporary paths."""
    for env_var in (
        "DATAMANAGER_DB_PATH",
        "DATAMANAGER_REST_BASE_URL",
        "DATAMANAGER_LOG_LEVEL",
        "DATAMANAGER_REST_API_TOKEN",
    ):
        monkeypatch.delenv(env_var, raising=False)

    config_path = tmp_path / "config" / "settings.json"
    manager = ConfigManager(config_path=config_path)
    app_config = AppConfig()
    app_config.database.path = tmp_path / "data" / "datamanager.db"
    app_config.logging.log_dir = tmp_path / "logs"
    manager.save(app_config)

    dependency_container = DependencyContainer(config_path=config_path)
    dependency_container.initialize()
    try:
        yield dependency_container
    finally:
        dependency_container.shutdown()
