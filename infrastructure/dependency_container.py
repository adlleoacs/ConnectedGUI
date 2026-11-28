"""Composition root for application configuration, logging, repositories, and services."""

from __future__ import annotations

import logging
from pathlib import Path

from application.dto.settings_dto import ApplicationSettingsDto
from application.services.record_service import RecordService
from application.services.remote_item_service import RemoteItemService
from application.services.scene_projection_service import SceneProjectionService
from application.workflows.data_sync_workflow import DataSyncWorkflow
from data_access.integrations.rest.authentication import create_auth_strategy
from data_access.integrations.rest.client import QtRestClient
from data_access.integrations.rest.repositories.rest_item_repository import (
    RestItemRepository,
)
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    SqliteRecordRepository,
)
from infrastructure.configuration.settings import AppConfig, ConfigManager
from infrastructure.logging.logger import configure_logging, shutdown_logging


class DependencyContainer:
    """Manages initialization, wiring, and shutdown of application dependencies."""

    def __init__(self, config_path: Path | None = None) -> None:
        self._config_manager = ConfigManager(config_path=config_path)
        self._config: AppConfig | None = None
        self._logger: logging.Logger | None = None
        self._sqlite_manager: SqliteConnectionManager | None = None
        self._record_repository: SqliteRecordRepository | None = None
        self._record_service: RecordService | None = None
        self._data_sync_workflow: DataSyncWorkflow | None = None
        self._scene_projection_service: SceneProjectionService | None = None
        self._rest_client: QtRestClient | None = None
        self._rest_repository: RestItemRepository | None = None
        self._remote_item_service: RemoteItemService | None = None
        self._initialized = False

    @property
    def is_initialized(self) -> bool:
        """Return whether the container has been initialized."""
        return self._initialized

    @property
    def config(self) -> AppConfig:
        """Return the loaded application configuration."""
        if not self._initialized or self._config is None:
            raise RuntimeError("DependencyContainer must be initialized before use.")
        return self._config

    @property
    def logger(self) -> logging.Logger:
        """Return the configured root application logger."""
        if not self._initialized or self._logger is None:
            raise RuntimeError("DependencyContainer must be initialized before use.")
        return self._logger

    @property
    def record_service(self) -> RecordService:
        """Return the SQLite-backed RecordService."""
        if not self._initialized or self._record_service is None:
            raise RuntimeError("DependencyContainer must be initialized before use.")
        return self._record_service

    @property
    def data_sync_workflow(self) -> DataSyncWorkflow:
        """Return the DataSyncWorkflow wired to RecordService."""
        if not self._initialized or self._data_sync_workflow is None:
            raise RuntimeError("DependencyContainer must be initialized before use.")
        return self._data_sync_workflow

    @property
    def scene_projection_service(self) -> SceneProjectionService:
        """Return the SceneProjectionService wired to RecordService."""
        if not self._initialized or self._scene_projection_service is None:
            raise RuntimeError("DependencyContainer must be initialized before use.")
        return self._scene_projection_service

    @property
    def remote_item_service(self) -> RemoteItemService:
        """Return the REST-backed RemoteItemService (lazily constructed on first access)."""
        if not self._initialized or self._config is None:
            raise RuntimeError("DependencyContainer must be initialized before use.")
        if self._remote_item_service is None:
            token = self._config_manager.get_rest_token(self._config)
            auth_strategy = create_auth_strategy(
                self._config.rest_api.auth_type,
                token=token,
            )
            self._rest_client = QtRestClient(
                base_url=self._config.rest_api.base_url,
                timeout_ms=self._config.rest_api.timeout_ms,
                auth_strategy=auth_strategy,
            )
            self._rest_repository = RestItemRepository(self._rest_client)
            self._remote_item_service = RemoteItemService(
                gateway=self._rest_repository,
                default_endpoint="/items",
                base_url=self._config.rest_api.base_url,
                timeout_ms=self._config.rest_api.timeout_ms,
            )
        return self._remote_item_service

    def initialize(self) -> None:
        """Load configuration, initialize logging, and prepare data access services."""
        self._config = self._config_manager.load()
        self._logger = configure_logging(self._config.logging)

        self._sqlite_manager = SqliteConnectionManager(self._config.database.path)
        migrator = SqliteMigrator(self._sqlite_manager)
        applied = migrator.migrate()
        if applied:
            self._logger.info("Applied SQLite migrations: %s", applied)

        self._record_repository = SqliteRecordRepository(self._sqlite_manager)
        self._record_service = RecordService(self._record_repository)
        self._data_sync_workflow = DataSyncWorkflow(self._record_service)
        self._scene_projection_service = SceneProjectionService(self._record_service)

        self._initialized = True
        self._logger.info(
            "Initialized %s v%s",
            self._config.app_name,
            self._config.app_version,
        )

    def get_settings_dto(self) -> ApplicationSettingsDto:
        """Return a presentation-safe DTO of the current settings."""
        return self._config_manager.to_settings_dto(self.config)

    def shutdown(self) -> None:
        """Release infrastructure, network, and database resources cleanly."""
        if self._logger is not None and self._initialized:
            self._logger.info("Shutting down application container")

        if self._remote_item_service is not None:
            self._remote_item_service.cancel_all()
        elif self._rest_client is not None:
            self._rest_client.cancel_all()

        if self._sqlite_manager is not None:
            self._sqlite_manager.close()

        self._remote_item_service = None
        self._rest_repository = None
        self._rest_client = None
        self._scene_projection_service = None
        self._data_sync_workflow = None
        self._record_service = None
        self._record_repository = None
        self._sqlite_manager = None

        shutdown_logging()
        self._initialized = False
