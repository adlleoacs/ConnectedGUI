"""Domain-specific exceptions."""

from __future__ import annotations

from domain.exceptions.domain_errors import (
    BusinessRuleViolationError,
    DomainError,
    DomainValidationError,
    DuplicateEntityError,
    EntityNotFoundError,
)

__all__ = [
    "BusinessRuleViolationError",
    "DomainError",
    "DomainValidationError",
    "DuplicateEntityError",
    "EntityNotFoundError",
]
