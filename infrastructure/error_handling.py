"""Centralized uncaught exception handling for the desktop application."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from types import TracebackType

ErrorCallback = Callable[[str, str], None]
Excepthook = Callable[[type[BaseException], BaseException, TracebackType | None], object]


def install_exception_hook(
    logger: logging.Logger,
    on_error: ErrorCallback | None = None,
) -> Excepthook:
    """Install a global sys.excepthook and return the previous hook."""
    previous_hook = sys.excepthook

    def _handle_exception(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_traceback: TracebackType | None,
    ) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            previous_hook(exc_type, exc_value, exc_traceback)
            return

        logger.exception(
            "Unhandled application exception",
            exc_info=(exc_type, exc_value, exc_traceback),
        )
        if on_error is not None:
            message = str(exc_value) or exc_type.__name__
            on_error("Unexpected Application Error", message)

    sys.excepthook = _handle_exception
    return previous_hook
