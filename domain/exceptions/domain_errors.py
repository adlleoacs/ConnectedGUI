"""Domain-layer exception hierarchy."""

from __future__ import annotations


class DomainError(Exception):
    """Base exception for all domain-layer errors."""


class DomainValidationError(DomainError):
    """Raised when domain entity or value object validation fails."""

    def __init__(
        self,
        message: str,
        field_errors: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.field_errors: dict[str, str] = dict(field_errors or {})


class EntityNotFoundError(DomainError):
    """Raised when a requested domain entity does not exist."""


class DuplicateEntityError(DomainError):
    """Raised when attempting to create a duplicate domain entity."""


class BusinessRuleViolationError(DomainError):
    """Raised when an operation violates a domain business invariant."""
