"""Authentication strategies for outgoing REST API requests."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Protocol

from PySide6.QtNetwork import QNetworkRequest

from application.exceptions import ValidationError


class AuthStrategy(Protocol):
    """Protocol for applying authentication headers to a Qt network request."""

    def apply_headers(self, request: QNetworkRequest) -> None:
        """Apply authentication headers to the given request."""
        ...


@dataclass(frozen=True, slots=True)
class NoAuth:
    """Authentication strategy that applies no authorization headers."""

    def apply_headers(self, request: QNetworkRequest) -> None:
        """Leave the request headers unchanged."""


@dataclass(frozen=True, slots=True)
class BearerTokenAuth:
    """Authentication strategy applying an HTTP Bearer token header."""

    token: str

    def apply_headers(self, request: QNetworkRequest) -> None:
        """Set the Authorization Bearer header when a non-empty token is present."""
        cleaned = self.token.strip()
        if not cleaned:
            return
        value = f"Bearer {cleaned}".encode("utf-8")
        request.setRawHeader(b"Authorization", value)


@dataclass(frozen=True, slots=True)
class ApiKeyAuth:
    """Authentication strategy applying a custom API key header."""

    token: str
    header_name: str = "X-API-Key"

    def apply_headers(self, request: QNetworkRequest) -> None:
        """Set the configured API key header when key and header name are non-empty."""
        cleaned_token = self.token.strip()
        cleaned_header = self.header_name.strip()
        if not cleaned_token or not cleaned_header:
            return
        request.setRawHeader(
            cleaned_header.encode("utf-8"),
            cleaned_token.encode("utf-8"),
        )


@dataclass(frozen=True, slots=True)
class BasicAuth:
    """Authentication strategy applying HTTP Basic credentials."""

    username: str
    password: str

    def apply_headers(self, request: QNetworkRequest) -> None:
        """Encode username and password into an Authorization Basic header."""
        raw_credentials = f"{self.username}:{self.password}".encode("utf-8")
        encoded = base64.b64encode(raw_credentials)
        request.setRawHeader(b"Authorization", b"Basic " + encoded)


def create_auth_strategy(
    auth_type: str,
    token: str | None = None,
    header_name: str = "X-API-Key",
) -> AuthStrategy:
    """Construct an AuthStrategy from configuration parameters."""
    normalized = (auth_type or "none").strip().lower().replace("-", "_")

    if normalized == "none":
        return NoAuth()

    if normalized not in {"bearer", "api_key", "basic"}:
        raise ValidationError(
            f"Unsupported authentication type: {auth_type}",
            {"auth_type": f"Unsupported authentication type '{auth_type}'."},
        )

    cleaned_token = token.strip() if token is not None else ""
    if not cleaned_token:
        return NoAuth()

    if normalized == "bearer":
        return BearerTokenAuth(token=cleaned_token)
    if normalized == "api_key":
        return ApiKeyAuth(token=cleaned_token, header_name=header_name)

    username, _sep, password = cleaned_token.partition(":")
    return BasicAuth(username=username, password=password)
