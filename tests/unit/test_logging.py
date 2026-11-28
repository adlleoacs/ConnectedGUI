"""Unit tests for centralized application logging."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest

from infrastructure.configuration.settings import LoggingConfig
from infrastructure.logging.logger import (
    ROOT_LOGGER_NAME,
    configure_logging,
    get_logger,
    shutdown_logging,
)


@pytest.fixture(autouse=True)
def _cleanup_logging() -> Iterator[None]:
    """Ensure logging handlers are cleanly shut down before and after each test."""
    shutdown_logging()
    try:
        yield
    finally:
        shutdown_logging()


def test_configure_logging_creates_directory_and_writes_log_file(tmp_path: Path) -> None:
    """configure_logging creates the log directory, rotating file, and records messages."""
    log_dir = tmp_path / "nested" / "logs"
    config = LoggingConfig(
        level="DEBUG",
        log_dir=log_dir,
        filename="app.log",
        max_bytes=4096,
        backup_count=2,
    )

    logger = configure_logging(config)
    logger.info("Application boot message")
    shutdown_logging()

    log_file = log_dir / "app.log"
    assert log_dir.is_dir()
    assert log_file.is_file()
    content = log_file.read_text(encoding="utf-8")
    assert "INFO" in content
    assert "Application boot message" in content


def test_repeated_configure_logging_does_not_duplicate_handlers(tmp_path: Path) -> None:
    """Calling configure_logging multiple times replaces rather than appends handlers."""
    log_dir = tmp_path / "logs"
    config = LoggingConfig(
        level="INFO",
        log_dir=log_dir,
        filename="datamanager.log",
        max_bytes=4096,
        backup_count=1,
    )

    configure_logging(config)
    configure_logging(config)
    logger = configure_logging(config)

    assert len(logger.handlers) == 2
    assert any(isinstance(h, RotatingFileHandler) for h in logger.handlers)
    assert any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler)
        for h in logger.handlers
    )

    logger.warning("Single emission check")
    shutdown_logging()

    lines = (log_dir / "datamanager.log").read_text(encoding="utf-8").splitlines()
    matching = [line for line in lines if "Single emission check" in line]
    assert len(matching) == 1


def test_get_logger_and_shutdown_logging(tmp_path: Path) -> None:
    """get_logger resolves root/child loggers and shutdown_logging closes all handlers."""
    config = LoggingConfig(
        level="INFO",
        log_dir=tmp_path / "logs",
        filename="datamanager.log",
    )
    configure_logging(config)

    root_logger = get_logger()
    blank_name_logger = get_logger("   ")
    child_logger = get_logger("worker.sqlite")

    assert root_logger.name == ROOT_LOGGER_NAME
    assert blank_name_logger is root_logger
    assert child_logger.name == f"{ROOT_LOGGER_NAME}.worker.sqlite"
    assert len(root_logger.handlers) == 2

    shutdown_logging()
    assert logging.getLogger(ROOT_LOGGER_NAME).handlers == []
