"""Unit tests for the DependencyContainer composition root."""

from __future__ import annotations

from collections.abc import Iterator
import logging
from pathlib import Path
from typing import Any

import pytest

from application.dto.record_dto import CreateRecordRequest
from application.dto.settings_dto import ApplicationSettingsDto
from application.services.record_service import RecordService
from application.services.remote_item_service import RemoteItemService
from application.workflows.data_sync_workflow import DataSyncWorkflow
from infrastructure.configuration.settings import AppConfig, ConfigManager
from infrastructure.dependency_container import DependencyContainer
from infrastructure.logging.logger import ROOT_LOGGER_NAME, shutdown_logging


@pytest.fixture(autouse=True)
def _clean_env_and_logging(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep DependencyContainer tests isolated from external env and global handlers."""
    for env_var in (
        "DATAMANAGER_DB_PATH",
        "DATAMANAGER_REST_BASE_URL",
        "DATAMANAGER_LOG_LEVEL",
        "DATAMANAGER_REST_API_TOKEN",
    ):
        monkeypatch.delenv(env_var, raising=False)
    shutdown_logging()
    try:
        yield
    finally:
        shutdown_logging()


def test_access_before_initialize_raises_runtime_error(tmp_path: Path) -> None:
    """Accessing config, logger, or settings DTO before initialize() raises RuntimeError."""
    dc = DependencyContainer(config_path=tmp_path / "config" / "settings.json")

    assert dc.is_initialized is False

    with pytest.raises(RuntimeError, match="initialized"):
        _ = dc.config

    with pytest.raises(RuntimeError, match="initialized"):
        _ = dc.logger

    with pytest.raises(RuntimeError, match="initialized"):
        dc.get_settings_dto()


def test_initialize_get_settings_dto_and_shutdown_lifecycle(tmp_path: Path) -> None:
    """DependencyContainer transitions cleanly through initialize -> use -> shutdown."""
    config_path = tmp_path / "config" / "settings.json"
    app_config = AppConfig()
    app_config.database.path = tmp_path / "data" / "app.db"
    app_config.logging.log_dir = tmp_path / "logs"
    app_config.logging.level = "DEBUG"
    ConfigManager(config_path=config_path).save(app_config)

    dc = DependencyContainer(config_path=config_path)
    dc.initialize()

    assert dc.is_initialized is True
    assert isinstance(dc.config, AppConfig)
    assert dc.logger.name == ROOT_LOGGER_NAME
    assert len(dc.logger.handlers) == 2

    dto = dc.get_settings_dto()
    assert isinstance(dto, ApplicationSettingsDto)
    assert dto.app_name == "Data Manager"
    assert dto.database_path == str(tmp_path / "data" / "app.db")
    assert dto.log_level == "DEBUG"
    assert dto.log_file_path == str(tmp_path / "logs" / "datamanager.log")
    assert dto.rest_auth_configured is False

    dc.shutdown()

    assert dc.is_initialized is False
    assert logging.getLogger(ROOT_LOGGER_NAME).handlers == []

    with pytest.raises(RuntimeError, match="initialized"):
        _ = dc.config
    with pytest.raises(RuntimeError, match="initialized"):
        _ = dc.logger
    with pytest.raises(RuntimeError, match="initialized"):
        dc.get_settings_dto()


def test_container_fixture_provides_initialized_temp_container(
    container: DependencyContainer,
    tmp_path: Path,
) -> None:
    """Shared container fixture is pre-initialized and isolated to temporary paths."""
    assert container.is_initialized is True
    dto = container.get_settings_dto()
    assert dto.database_path == str(tmp_path / "data" / "datamanager.db")
    assert dto.log_file_path == str(tmp_path / "logs" / "datamanager.log")


def test_record_service_and_data_sync_workflow_lifecycle(tmp_path: Path) -> None:
    """record_service and data_sync_workflow operate against SQLite and reset on shutdown."""
    config_path = tmp_path / "config" / "settings.json"
    app_config = AppConfig()
    app_config.database.path = tmp_path / "data" / "records.db"
    app_config.logging.log_dir = tmp_path / "logs"
    ConfigManager(config_path=config_path).save(app_config)

    dc = DependencyContainer(config_path=config_path)

    with pytest.raises(RuntimeError, match="initialized"):
        _ = dc.record_service
    with pytest.raises(RuntimeError, match="initialized"):
        _ = dc.data_sync_workflow

    dc.initialize()
    try:
        assert isinstance(dc.record_service, RecordService)
        assert isinstance(dc.data_sync_workflow, DataSyncWorkflow)

        created = dc.record_service.create_record(
            CreateRecordRequest(
                code="DC-001",
                title="Container Integration Record",
                category="Operations",
            )
        )
        assert created.id > 0

        generated = dc.data_sync_workflow.generate_sample_records(10, chunk_size=5)
        assert generated == 10
        assert dc.record_service.get_total_count() == 11

        export_file = tmp_path / "exports" / "container_export.json"
        exported = dc.data_sync_workflow.export_records_to_json(export_file)
        assert exported == 11
        assert export_file.exists()
    finally:
        dc.shutdown()

    assert dc.is_initialized is False
    with pytest.raises(RuntimeError, match="initialized"):
        _ = dc.record_service
    with pytest.raises(RuntimeError, match="initialized"):
        _ = dc.data_sync_workflow


def test_remote_item_service_lazy_construction_and_shutdown_reset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    qapp: Any,
) -> None:
    """remote_item_service lazily initializes with Qt and resets cleanly on shutdown."""
    _ = qapp
    monkeypatch.setenv("DATAMANAGER_REST_API_TOKEN", "container-secret-token")

    config_path = tmp_path / "config" / "settings.json"
    app_config = AppConfig()
    app_config.database.path = tmp_path / "data" / "app.db"
    app_config.logging.log_dir = tmp_path / "logs"
    app_config.rest_api.base_url = "http://127.0.0.1:9123/api"
    app_config.rest_api.timeout_ms = 3500
    app_config.rest_api.auth_type = "bearer"
    ConfigManager(config_path=config_path).save(app_config)

    dc = DependencyContainer(config_path=config_path)

    with pytest.raises(RuntimeError, match="initialized"):
        _ = dc.remote_item_service

    dc.initialize()
    try:
        first_service = dc.remote_item_service
        assert isinstance(first_service, RemoteItemService)
        assert dc.remote_item_service is first_service
        assert first_service.base_url == "http://127.0.0.1:9123/api"
        assert first_service.timeout_ms == 3500
        assert first_service.default_endpoint == "/items"
        assert dc.get_settings_dto().rest_auth_configured is True
    finally:
        dc.shutdown()

    assert dc.is_initialized is False
    with pytest.raises(RuntimeError, match="initialized"):
        _ = dc.remote_item_service

    # Re-initializing builds a fresh RemoteItemService instance.
    dc.initialize()
    try:
        reinitialized_service = dc.remote_item_service
        assert isinstance(reinitialized_service, RemoteItemService)
        assert reinitialized_service is not first_service
    finally:
        dc.shutdown()
