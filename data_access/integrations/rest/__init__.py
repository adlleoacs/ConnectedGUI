"""REST API client and integration."""

from __future__ import annotations

from data_access.integrations.rest.authentication import (
    ApiKeyAuth,
    AuthStrategy,
    BasicAuth,
    BearerTokenAuth,
    NoAuth,
    create_auth_strategy,
)
from data_access.integrations.rest.client import (
    CancellableRequestHandle,
    QtRestClient,
)
from data_access.integrations.rest.mappers import (
    dict_to_remote_item,
    remote_item_to_dict,
)

__all__ = [
    "ApiKeyAuth",
    "AuthStrategy",
    "BasicAuth",
    "BearerTokenAuth",
    "CancellableRequestHandle",
    "NoAuth",
    "QtRestClient",
    "create_auth_strategy",
    "dict_to_remote_item",
    "remote_item_to_dict",
]
