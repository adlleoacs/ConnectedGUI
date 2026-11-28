"""Application settings data transfer object."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ApplicationSettingsDto:
    """Read-only projection of application settings for the Presentation layer."""

    app_name: str
    app_version: str
    database_path: str
    rest_base_url: str
    rest_timeout_ms: int
    rest_auth_configured: bool
    log_level: str
    log_file_path: str
