"""Unit tests for application configuration loading, saving, and env overrides."""

from __future__ import annotations

from dataclasses import fields
import json
from pathlib import Path

import pytest

from application.dto.settings_dto import ApplicationSettingsDto
from infrastructure.configuration.settings import AppConfig, ConfigManager


@pytest.fixture(autouse=True)
def _clear_datamanager_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure environment overrides do not leak across configuration tests."""
    for env_var in (
        "DATAMANAGER_DB_PATH",
        "DATAMANAGER_REST_BASE_URL",
        "DATAMANAGER_LOG_LEVEL",
        "DATAMANAGER_REST_API_TOKEN",
    ):
        monkeypatch.delenv(env_var, raising=False)


def test_default_app_config_values() -> None:
    """AppConfig exposes expected defaults for all subsections."""
    config = AppConfig()

    assert config.app_name == "Data Manager"
    assert config.app_version == "0.1.0"
    assert config.database.path == Path("data/datamanager.db")
    assert config.rest_api.base_url == "https://api.example.com/v1"
    assert config.rest_api.timeout_ms == 10000
    assert config.rest_api.auth_type == "bearer"
    assert config.rest_api.token_env_var == "DATAMANAGER_REST_API_TOKEN"
    assert config.logging.level == "INFO"
    assert config.logging.log_dir == Path("logs")
    assert config.logging.filename == "datamanager.log"
    assert config.logging.max_bytes == 1_048_576
    assert config.logging.backup_count == 5
    assert config.ui.window_title == "Data Manager"
    assert config.ui.default_width == 1120
    assert config.ui.default_height == 720


def test_config_manager_save_and_load_round_trip(
    tmp_config_manager: ConfigManager,
    tmp_path: Path,
) -> None:
    """Saving and loading configuration preserves all non-secret fields."""
    custom = AppConfig()
    custom.app_name = "Data Manager Custom"
    custom.app_version = "1.2.3"
    custom.database.path = tmp_path / "storage" / "custom.db"
    custom.rest_api.base_url = "https://service.example.org/api"
    custom.rest_api.timeout_ms = 25000
    custom.rest_api.auth_type = "token"
    custom.rest_api.token_env_var = "CUSTOM_API_TOKEN"
    custom.logging.level = "WARNING"
    custom.logging.log_dir = tmp_path / "custom_logs"
    custom.logging.filename = "custom.log"
    custom.logging.max_bytes = 2048
    custom.logging.backup_count = 3
    custom.ui.window_title = "Custom Title"
    custom.ui.default_width = 1280
    custom.ui.default_height = 800

    tmp_config_manager.save(custom)
    assert tmp_config_manager.config_path.is_file()

    reloaded_manager = ConfigManager(config_path=tmp_config_manager.config_path)
    loaded = reloaded_manager.load()

    assert loaded.app_name == "Data Manager Custom"
    assert loaded.app_version == "1.2.3"
    assert loaded.database.path == tmp_path / "storage" / "custom.db"
    assert loaded.rest_api.base_url == "https://service.example.org/api"
    assert loaded.rest_api.timeout_ms == 25000
    assert loaded.rest_api.auth_type == "token"
    assert loaded.rest_api.token_env_var == "CUSTOM_API_TOKEN"
    assert loaded.logging.level == "WARNING"
    assert loaded.logging.log_dir == tmp_path / "custom_logs"
    assert loaded.logging.filename == "custom.log"
    assert loaded.logging.max_bytes == 2048
    assert loaded.logging.backup_count == 3
    assert loaded.ui.window_title == "Custom Title"
    assert loaded.ui.default_width == 1280
    assert loaded.ui.default_height == 800


def test_environment_variable_overrides(
    tmp_config_manager: ConfigManager,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Environment variables override values loaded from JSON configuration."""
    saved_config = AppConfig()
    saved_config.database.path = tmp_path / "from_json.db"
    saved_config.rest_api.base_url = "https://json.example.com/v1"
    saved_config.logging.level = "INFO"
    tmp_config_manager.save(saved_config)

    override_db = tmp_path / "from_env.db"
    monkeypatch.setenv("DATAMANAGER_DB_PATH", str(override_db))
    monkeypatch.setenv("DATAMANAGER_REST_BASE_URL", "https://env.example.com/v2")
    monkeypatch.setenv("DATAMANAGER_LOG_LEVEL", "debug")

    loaded = tmp_config_manager.load()

    assert loaded.database.path == override_db
    assert loaded.rest_api.base_url == "https://env.example.com/v2"
    assert loaded.logging.level == "DEBUG"


def test_get_rest_token_reads_environment_variable(
    tmp_config_manager: ConfigManager,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """get_rest_token reads DATAMANAGER_REST_API_TOKEN and returns None when missing/empty."""
    config = AppConfig()

    assert tmp_config_manager.get_rest_token(config) is None

    monkeypatch.setenv("DATAMANAGER_REST_API_TOKEN", "")
    assert tmp_config_manager.get_rest_token(config) is None

    monkeypatch.setenv("DATAMANAGER_REST_API_TOKEN", "test-bearer-secret")
    assert tmp_config_manager.get_rest_token(config) == "test-bearer-secret"


def test_secret_token_never_persisted_and_dto_redacts_raw_secret(
    tmp_config_manager: ConfigManager,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Saved JSON never stores the token value, and DTO exposes only a boolean flag."""
    secret_value = "secret-api-token-value-98765"
    config = AppConfig()
    config.database.path = tmp_path / "data" / "app.db"
    config.logging.log_dir = tmp_path / "logs"

    dto_unconfigured = tmp_config_manager.to_settings_dto(config)
    assert isinstance(dto_unconfigured, ApplicationSettingsDto)
    assert dto_unconfigured.rest_auth_configured is False

    monkeypatch.setenv("DATAMANAGER_REST_API_TOKEN", secret_value)
    tmp_config_manager.save(config)

    raw_json = tmp_config_manager.config_path.read_text(encoding="utf-8")
    assert secret_value not in raw_json
    parsed = json.loads(raw_json)
    assert parsed["rest_api"]["token_env_var"] == "DATAMANAGER_REST_API_TOKEN"

    dto_configured = tmp_config_manager.to_settings_dto(config)
    assert dto_configured.rest_auth_configured is True
    for dto_field in fields(ApplicationSettingsDto):
        assert secret_value not in str(getattr(dto_configured, dto_field.name))
