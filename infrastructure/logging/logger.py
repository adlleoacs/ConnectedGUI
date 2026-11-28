"""Centralized application logging configuration."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import sys

from infrastructure.configuration.settings import LoggingConfig

ROOT_LOGGER_NAME = "datamanager"
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"

_VALID_LEVELS: dict[str, int] = {
    "CRITICAL": logging.CRITICAL,
    "ERROR": logging.ERROR,
    "WARNING": logging.WARNING,
    "INFO": logging.INFO,
    "DEBUG": logging.DEBUG,
}


def resolve_log_level(level_name: str) -> int:
    """Map a configured level string to a numeric logging level safely."""
    return _VALID_LEVELS.get(level_name.strip().upper(), logging.INFO)


def configure_logging(config: LoggingConfig) -> logging.Logger:
    """Configure console and rotating-file handlers idempotently."""
    logger = logging.getLogger(ROOT_LOGGER_NAME)
    level = resolve_log_level(config.level)
    logger.setLevel(level)
    logger.propagate = False

    # Close and remove existing handlers so repeated calls remain idempotent.
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    formatter = logging.Formatter(LOG_FORMAT)

    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    config.log_dir.mkdir(parents=True, exist_ok=True)
    log_path = config.log_dir / config.filename
    file_handler = RotatingFileHandler(
        filename=log_path,
        maxBytes=config.max_bytes,
        backupCount=config.backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def get_logger(name: str = "") -> logging.Logger:
    """Return the root application logger or a named child logger."""
    cleaned = name.strip()
    if not cleaned:
        return logging.getLogger(ROOT_LOGGER_NAME)
    return logging.getLogger(f"{ROOT_LOGGER_NAME}.{cleaned}")


def shutdown_logging() -> None:
    """Flush and close all handlers attached to the application logger."""
    logger = logging.getLogger(ROOT_LOGGER_NAME)
    for handler in list(logger.handlers):
        handler.flush()
        logger.removeHandler(handler)
        handler.close()
