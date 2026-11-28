"""Application-layer exception hierarchy and domain error translation."""

from __future__ import annotations

from domain.exceptions.domain_errors import (
    BusinessRuleViolationError,
    DomainError,
    DomainValidationError,
    DuplicateEntityError,
    EntityNotFoundError,
)


class ApplicationError(Exception):
    """Base exception for all application-layer failures."""


class ValidationError(ApplicationError):
    """Raised when input data or business rules fail validation."""

    def __init__(
        self,
        message: str,
        field_errors: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.field_errors: dict[str, str] = dict(field_errors or {})


class NotFoundError(ApplicationError):
    """Raised when a requested resource does not exist."""


class ConflictError(ApplicationError):
    """Raised when an operation conflicts with existing state."""


class DatabaseError(ApplicationError):
    """Raised when a local persistence operation fails."""


class NetworkError(ApplicationError):
    """Raised when a remote API communication fails."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        is_timeout: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code: int | None = status_code
        self.is_timeout: bool = is_timeout


def translate_domain_error(exc: DomainError) -> ApplicationError:
    """Translate a domain-layer exception into an application-layer exception."""
    if isinstance(exc, DomainValidationError):
        return ValidationError(str(exc), field_errors=exc.field_errors)
    if isinstance(exc, BusinessRuleViolationError):
        return ValidationError(str(exc))
    if isinstance(exc, EntityNotFoundError):
        return NotFoundError(str(exc))
    if isinstance(exc, DuplicateEntityError):
        return ConflictError(str(exc))
    return ApplicationError(str(exc))
