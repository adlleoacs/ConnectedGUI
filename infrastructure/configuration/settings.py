"""Typed application configuration and JSON/environment management."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from typing import Any

from application.dto.settings_dto import ApplicationSettingsDto


@dataclass(slots=True)
class DatabaseConfig:
    """SQLite persistence configuration."""

    path: Path = field(default_factory=lambda: Path("data/datamanager.db"))


@dataclass(slots=True)
class RestApiConfig:
    """REST API integration configuration."""

    base_url: str = "https://api.example.com/v1"
    timeout_ms: int = 10000
    auth_type: str = "bearer"
    token_env_var: str = "DATAMANAGER_REST_API_TOKEN"


@dataclass(slots=True)
class LoggingConfig:
    """Application logging configuration."""

    level: str = "INFO"
    log_dir: Path = field(default_factory=lambda: Path("logs"))
    filename: str = "datamanager.log"
    max_bytes: int = 1_048_576
    backup_count: int = 5


@dataclass(slots=True)
class UiConfig:
    """Presentation layer window defaults."""

    window_title: str = "Data Manager"
    default_width: int = 1120
    default_height: int = 720


@dataclass(slots=True)
class AppConfig:
    """Root application configuration."""

    app_name: str = "Data Manager"
    app_version: str = "0.1.0"
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    rest_api: RestApiConfig = field(default_factory=RestApiConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    ui: UiConfig = field(default_factory=UiConfig)


def _is_positive_int(value: Any, *, allow_zero: bool = False) -> bool:
    """Check whether a JSON value is an int (excluding bool) within valid bounds."""
    if not isinstance(value, int) or isinstance(value, bool):
        return False
    return value >= 0 if allow_zero else value > 0


class ConfigManager:
    """Loads, persists (non-secret), and projects application configuration."""

    DEFAULT_CONFIG_PATH = Path("config/settings.json")

    def __init__(self, config_path: Path | None = None) -> None:
        env_path = os.environ.get("DATAMANAGER_CONFIG_PATH")
        self._config_path = (
            config_path
            if config_path is not None
            else (Path(env_path) if env_path else self.DEFAULT_CONFIG_PATH)
        )

    @property
    def config_path(self) -> Path:
        """Return the active JSON configuration file path."""
        return self._config_path

    def load(self) -> AppConfig:
        """Load defaults, overlay JSON config if present, and apply env overrides."""
        config = AppConfig()
        if self._config_path.exists():
            try:
                content = self._config_path.read_text(encoding="utf-8")
                raw = json.loads(content)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RuntimeError(
                    f"Failed to load configuration file '{self._config_path}': {exc}"
                ) from exc
            if not isinstance(raw, dict):
                raise RuntimeError(
                    f"Configuration file '{self._config_path}' must contain a JSON object."
                )
            self._apply_dict(config, raw)
        self._apply_env_overrides(config)
        return config

    def save(self, config: AppConfig) -> None:
        """Persist non-secret configuration values to JSON."""
        self._config_path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "app_name": config.app_name,
            "app_version": config.app_version,
            "database": {
                "path": str(config.database.path),
            },
            "rest_api": {
                "base_url": config.rest_api.base_url,
                "timeout_ms": config.rest_api.timeout_ms,
                "auth_type": config.rest_api.auth_type,
                "token_env_var": config.rest_api.token_env_var,
            },
            "logging": {
                "level": config.logging.level,
                "log_dir": str(config.logging.log_dir),
                "filename": config.logging.filename,
                "max_bytes": config.logging.max_bytes,
                "backup_count": config.logging.backup_count,
            },
            "ui": {
                "window_title": config.ui.window_title,
                "default_width": config.ui.default_width,
                "default_height": config.ui.default_height,
            },
        }
        self._config_path.write_text(
            json.dumps(payload, indent=2) + "\n",
            encoding="utf-8",
        )

    def get_rest_token(self, config: AppConfig) -> str | None:
        """Read the REST authentication token from the configured environment variable."""
        env_var = config.rest_api.token_env_var.strip()
        if not env_var:
            return None
        value = os.environ.get(env_var)
        return value if value else None

    def to_settings_dto(self, config: AppConfig) -> ApplicationSettingsDto:
        """Create a presentation-safe DTO without exposing secret credentials."""
        log_file_path = str(config.logging.log_dir / config.logging.filename)
        return ApplicationSettingsDto(
            app_name=config.app_name,
            app_version=config.app_version,
            database_path=str(config.database.path),
            rest_base_url=config.rest_api.base_url,
            rest_timeout_ms=config.rest_api.timeout_ms,
            rest_auth_configured=bool(self.get_rest_token(config)),
            log_level=config.logging.level,
            log_file_path=log_file_path,
        )

    @staticmethod
    def _apply_dict(config: AppConfig, data: dict[str, Any]) -> None:
        if isinstance(data.get("app_name"), str):
            config.app_name = data["app_name"]
        if isinstance(data.get("app_version"), str):
            config.app_version = data["app_version"]

        db_data = data.get("database")
        if isinstance(db_data, dict) and isinstance(db_data.get("path"), str):
            config.database.path = Path(db_data["path"])

        rest_data = data.get("rest_api")
        if isinstance(rest_data, dict):
            if isinstance(rest_data.get("base_url"), str):
                config.rest_api.base_url = rest_data["base_url"]
            if _is_positive_int(rest_data.get("timeout_ms")):
                config.rest_api.timeout_ms = rest_data["timeout_ms"]
            if isinstance(rest_data.get("auth_type"), str):
                config.rest_api.auth_type = rest_data["auth_type"]
            if isinstance(rest_data.get("token_env_var"), str):
                config.rest_api.token_env_var = rest_data["token_env_var"]

        log_data = data.get("logging")
        if isinstance(log_data, dict):
            if isinstance(log_data.get("level"), str):
                config.logging.level = log_data["level"].upper()
            if isinstance(log_data.get("log_dir"), str):
                config.logging.log_dir = Path(log_data["log_dir"])
            if isinstance(log_data.get("filename"), str):
                config.logging.filename = log_data["filename"]
            if _is_positive_int(log_data.get("max_bytes")):
                config.logging.max_bytes = log_data["max_bytes"]
            if _is_positive_int(log_data.get("backup_count"), allow_zero=True):
                config.logging.backup_count = log_data["backup_count"]

        ui_data = data.get("ui")
        if isinstance(ui_data, dict):
            if isinstance(ui_data.get("window_title"), str):
                config.ui.window_title = ui_data["window_title"]
            if _is_positive_int(ui_data.get("default_width")):
                config.ui.default_width = ui_data["default_width"]
            if _is_positive_int(ui_data.get("default_height")):
                config.ui.default_height = ui_data["default_height"]

    @staticmethod
    def _apply_env_overrides(config: AppConfig) -> None:
        db_path = os.environ.get("DATAMANAGER_DB_PATH")
        if db_path:
            config.database.path = Path(db_path)

        rest_base_url = os.environ.get("DATAMANAGER_REST_BASE_URL")
        if rest_base_url:
            config.rest_api.base_url = rest_base_url

        log_level = os.environ.get("DATAMANAGER_LOG_LEVEL")
        if log_level:
            config.logging.level = log_level.upper()

        log_dir = os.environ.get("DATAMANAGER_LOG_DIR")
        if log_dir:
            config.logging.log_dir = Path(log_dir)
