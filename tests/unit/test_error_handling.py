"""Unit tests for global uncaught exception hook handling."""

from __future__ import annotations

import logging
import sys
from types import TracebackType
from unittest.mock import MagicMock

from infrastructure.error_handling import install_exception_hook


def test_install_exception_hook_logs_and_invokes_callback() -> None:
    """Uncaught non-interrupt exceptions are logged and forwarded to on_error."""
    original_hook = sys.excepthook
    mock_logger = MagicMock(spec=logging.Logger)
    recorded_errors: list[tuple[str, str]] = []

    def _on_error(title: str, message: str) -> None:
        recorded_errors.append((title, message))

    try:
        previous = install_exception_hook(mock_logger, on_error=_on_error)
        assert previous is original_hook
        assert sys.excepthook is not original_hook

        exc = RuntimeError("Something failed")
        sys.excepthook(RuntimeError, exc, None)

        mock_logger.exception.assert_called_once_with(
            "Unhandled application exception",
            exc_info=(RuntimeError, exc, None),
        )
        assert recorded_errors == [("Unexpected Application Error", "Something failed")]

        # Empty exception message falls back to exception class name.
        empty_exc = ValueError()
        sys.excepthook(ValueError, empty_exc, None)
        assert recorded_errors[-1] == ("Unexpected Application Error", "ValueError")
    finally:
        sys.excepthook = original_hook


def test_install_exception_hook_forwards_keyboard_interrupt_to_previous_hook() -> None:
    """KeyboardInterrupt delegates to the previous hook without calling on_error."""
    original_hook = sys.excepthook
    previous_calls: list[tuple[type[BaseException], BaseException, TracebackType | None]] = []

    def _sentinel_previous(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: TracebackType | None,
    ) -> None:
        previous_calls.append((exc_type, exc_value, exc_tb))

    mock_logger = MagicMock(spec=logging.Logger)
    on_error_mock = MagicMock()

    try:
        sys.excepthook = _sentinel_previous
        previous = install_exception_hook(mock_logger, on_error=on_error_mock)
        assert previous is _sentinel_previous

        interrupt = KeyboardInterrupt()
        sys.excepthook(KeyboardInterrupt, interrupt, None)

        assert previous_calls == [(KeyboardInterrupt, interrupt, None)]
        mock_logger.exception.assert_not_called()
        on_error_mock.assert_not_called()
    finally:
        sys.excepthook = original_hook


def test_install_exception_hook_works_without_on_error_callback() -> None:
    """Uncaught exceptions are still logged cleanly when on_error is None."""
    original_hook = sys.excepthook
    mock_logger = MagicMock(spec=logging.Logger)

    try:
        install_exception_hook(mock_logger, on_error=None)
        exc = KeyError("missing_key")
        sys.excepthook(KeyError, exc, None)

        mock_logger.exception.assert_called_once_with(
            "Unhandled application exception",
            exc_info=(KeyError, exc, None),
        )
    finally:
        sys.excepthook = original_hook
