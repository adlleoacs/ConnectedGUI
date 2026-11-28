"""Asynchronous REST client built on PySide6 QNetworkAccessManager."""

from __future__ import annotations

from collections.abc import Callable
import json
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QTimer, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from application.exceptions import NetworkError, NotFoundError, ValidationError
from data_access.integrations.rest.authentication import AuthStrategy, NoAuth

_DEFAULT_PORTS: dict[str, int] = {"http": 80, "https": 443}


def _origin_key(url: QUrl) -> tuple[str, str, int] | None:
    """Return a normalized (scheme, host, effective_port) origin tuple for a valid URL."""
    if not url.isValid():
        return None
    scheme = url.scheme().lower()
    host = url.host().lower()
    if not scheme or not host:
        return None
    effective_port = url.port(_DEFAULT_PORTS.get(scheme, -1))
    return (scheme, host, effective_port)


def _extract_error_details(
    raw_bytes: bytes,
    fallback: str,
) -> tuple[str, dict[str, str]]:
    """Extract a readable message and field errors from an HTTP error payload."""
    if not raw_bytes.strip():
        return fallback, {}

    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return fallback, {}

    if not isinstance(payload, dict):
        return fallback, {}

    message = fallback
    for key in ("detail", "message", "error"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            message = value.strip()
            break

    field_errors: dict[str, str] = {}
    for key in ("field_errors", "errors"):
        raw_fields = payload.get(key)
        if isinstance(raw_fields, dict):
            for field_name, field_msg in raw_fields.items():
                field_errors[str(field_name)] = (
                    field_msg if isinstance(field_msg, str) else str(field_msg)
                )
            break

    return message, field_errors


class CancellableRequestHandle:
    """RequestHandle that aborts an active QNetworkReply and stops its timeout timer."""

    def __init__(
        self,
        reply: QNetworkReply,
        timer: QTimer,
        on_error: Callable[[Exception], None],
        on_cleanup: Callable[[CancellableRequestHandle], None],
        on_success: Callable[[Any], None] | None = None,
    ) -> None:
        self._reply: QNetworkReply | None = reply
        self._timer: QTimer = timer
        self._on_success: Callable[[Any], None] | None = on_success
        self._on_error: Callable[[Exception], None] | None = on_error
        self._on_cleanup: Callable[[CancellableRequestHandle], None] | None = on_cleanup
        self._completed = False
        self._cleaned_up = False

    @property
    def is_completed(self) -> bool:
        """Return whether the request has already reached a terminal state."""
        return self._completed

    def mark_completed(self) -> bool:
        """Transition the request to completed; return True only on first transition."""
        if self._completed:
            return False
        self._completed = True
        return True

    def clear_callbacks(self) -> None:
        """Release callback references so caller closures can be garbage collected."""
        self._on_success = None
        self._on_error = None
        self._on_cleanup = None

    def consume_callbacks(
        self,
    ) -> tuple[Callable[[Any], None] | None, Callable[[Exception], None] | None]:
        """Return and clear the success and error callbacks."""
        on_success = self._on_success
        on_error = self._on_error
        self.clear_callbacks()
        return on_success, on_error

    def stop_timer(self) -> None:
        """Stop the request timeout timer without disposing Qt objects."""
        self._timer.stop()

    def cleanup_qt_objects(self) -> None:
        """Stop the timer and schedule Qt objects for deferred deletion once."""
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._timer.stop()
        self._timer.deleteLater()
        if self._reply is not None:
            self._reply.deleteLater()
            self._reply = None

    def _abort_with_error(self, error: NetworkError) -> None:
        """Abort the reply if still in flight and notify the error callback once."""
        if not self.mark_completed():
            return
        self._timer.stop()
        on_cleanup = self._on_cleanup
        _, on_error = self.consume_callbacks()
        if on_cleanup is not None:
            on_cleanup(self)
        reply = self._reply
        if reply is not None and not reply.isFinished():
            reply.abort()
        self.cleanup_qt_objects()
        if on_error is not None:
            on_error(error)

    def handle_timeout(self) -> None:
        """Abort the request due to elapsed timeout."""
        self._abort_with_error(NetworkError("Request timed out", is_timeout=True))

    def cancel(self) -> None:
        """Cancel the in-flight request if it has not yet completed."""
        self._abort_with_error(NetworkError("Request cancelled"))


class QtRestClient(QObject):
    """Asynchronous JSON REST client backed by QNetworkAccessManager."""

    def __init__(
        self,
        base_url: str = "https://api.example.com/v1",
        timeout_ms: int = 10000,
        auth_strategy: AuthStrategy | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._nam = QNetworkAccessManager(self)
        self._active_handles: set[CancellableRequestHandle] = set()
        self._base_url = ""
        self._timeout_ms = 10000
        self._auth_strategy: AuthStrategy = NoAuth()
        self.configure(base_url, timeout_ms, auth_strategy=auth_strategy)

    @property
    def base_url(self) -> str:
        """Return the configured base URL."""
        return self._base_url

    @property
    def timeout_ms(self) -> int:
        """Return the configured request timeout in milliseconds."""
        return self._timeout_ms

    @property
    def auth_strategy(self) -> AuthStrategy:
        """Return the active authentication strategy."""
        return self._auth_strategy

    @property
    def active_request_count(self) -> int:
        """Return the number of currently in-flight requests."""
        return len(self._active_handles)

    def configure(
        self,
        base_url: str,
        timeout_ms: int,
        auth_strategy: AuthStrategy | None = None,
    ) -> None:
        """Update base URL, timeout, and authentication strategy."""
        if timeout_ms <= 0:
            raise ValidationError(
                "Timeout must be greater than zero.",
                {"timeout_ms": "Timeout must be greater than zero."},
            )
        self._base_url = base_url.strip()
        self._timeout_ms = int(timeout_ms)
        self._auth_strategy = auth_strategy if auth_strategy is not None else NoAuth()

    def get(
        self,
        path: str,
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None],
    ) -> CancellableRequestHandle:
        """Perform an asynchronous HTTP GET request expecting a JSON response."""
        return self._send_request("GET", path, on_success, on_error)

    def post(
        self,
        path: str,
        payload: dict[str, Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None],
    ) -> CancellableRequestHandle:
        """Perform an asynchronous HTTP POST request with a JSON payload."""
        return self._send_request("POST", path, on_success, on_error, payload=payload)

    def put(
        self,
        path: str,
        payload: dict[str, Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None],
    ) -> CancellableRequestHandle:
        """Perform an asynchronous HTTP PUT request with a JSON payload."""
        return self._send_request("PUT", path, on_success, on_error, payload=payload)

    def patch(
        self,
        path: str,
        payload: dict[str, Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None],
    ) -> CancellableRequestHandle:
        """Perform an asynchronous HTTP PATCH request with a JSON payload."""
        return self._send_request("PATCH", path, on_success, on_error, payload=payload)

    def delete(
        self,
        path: str,
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None],
    ) -> CancellableRequestHandle:
        """Perform an asynchronous HTTP DELETE request."""
        return self._send_request("DELETE", path, on_success, on_error)

    def cancel_all(self) -> None:
        """Cancel all active in-flight requests."""
        for handle in list(self._active_handles):
            handle.cancel()

    def _remove_handle(self, handle: CancellableRequestHandle) -> None:
        """Remove a completed or cancelled handle from active tracking."""
        self._active_handles.discard(handle)

    def _resolve_url(self, path: str) -> QUrl:
        """Resolve an endpoint path or absolute URL into a QUrl."""
        cleaned = path.strip()
        if cleaned.startswith(("http://", "https://")):
            return QUrl(cleaned)
        base = self._base_url.rstrip("/")
        if not base:
            raise ValidationError(
                "Base URL must be configured for relative endpoint paths.",
                {"base_url": "Base URL must not be empty."},
            )
        if not cleaned:
            return QUrl(base)
        return QUrl(f"{base}/{cleaned.lstrip('/')}")

    def _is_same_origin(self, target_url: QUrl) -> bool:
        """Return True when target_url shares the configured base_url origin."""
        if not self._base_url:
            return False
        base_origin = _origin_key(QUrl(self._base_url))
        target_origin = _origin_key(target_url)
        return base_origin is not None and target_origin == base_origin

    def _build_request(self, path: str, has_body: bool) -> QNetworkRequest:
        """Build a QNetworkRequest with JSON headers and same-origin authentication."""
        resolved_url = self._resolve_url(path)
        request = QNetworkRequest(resolved_url)
        request.setRawHeader(b"Accept", b"application/json")
        if has_body:
            request.setHeader(
                QNetworkRequest.KnownHeaders.ContentTypeHeader,
                "application/json",
            )
        if self._is_same_origin(resolved_url):
            self._auth_strategy.apply_headers(request)
        return request

    def _dispatch_reply(
        self,
        method: str,
        request: QNetworkRequest,
        payload: dict[str, Any] | None,
    ) -> QNetworkReply:
        """Dispatch the HTTP method via QNetworkAccessManager."""
        if method == "GET":
            return self._nam.get(request)
        if method == "DELETE":
            return self._nam.deleteResource(request)

        body_bytes = json.dumps(payload).encode("utf-8")
        byte_array = QByteArray(body_bytes)
        if method == "POST":
            return self._nam.post(request, byte_array)
        if method == "PUT":
            return self._nam.put(request, byte_array)
        if method == "PATCH":
            buffer = QBuffer()
            buffer.setData(byte_array)
            buffer.open(QIODevice.OpenModeFlag.ReadOnly)
            reply = self._nam.sendCustomRequest(request, b"PATCH", buffer)
            # Keep buffer alive until Qt deletes the associated QNetworkReply.
            buffer.setParent(reply)
            return reply

        raise ValueError(f"Unsupported HTTP method: {method}")

    def _send_request(
        self,
        method: str,
        path: str,
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None],
        payload: dict[str, Any] | None = None,
    ) -> CancellableRequestHandle:
        """Create and track an asynchronous HTTP request with timeout handling."""
        request = self._build_request(path, has_body=payload is not None)
        reply = self._dispatch_reply(method, request, payload)

        timer = QTimer(self)
        timer.setSingleShot(True)
        handle = CancellableRequestHandle(
            reply=reply,
            timer=timer,
            on_error=on_error,
            on_cleanup=self._remove_handle,
            on_success=on_success,
        )
        self._active_handles.add(handle)

        timer.timeout.connect(handle.handle_timeout)
        reply.finished.connect(
            lambda: self._on_reply_finished(handle, reply)
        )
        timer.start(self._timeout_ms)
        return handle

    def _on_reply_finished(
        self,
        handle: CancellableRequestHandle,
        reply: QNetworkReply,
    ) -> None:
        """Process a finished QNetworkReply and invoke the appropriate callback."""
        if not handle.mark_completed():
            handle.clear_callbacks()
            handle.cleanup_qt_objects()
            return

        handle.stop_timer()
        self._remove_handle(handle)
        on_success, on_error = handle.consume_callbacks()

        status_attr = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        status_code = int(status_attr) if status_attr is not None else None
        network_error = reply.error()
        error_string = reply.errorString()
        raw_bytes = bytes(reply.readAll().data())

        handle.cleanup_qt_objects()

        if status_code is not None and status_code >= 400:
            fallback = error_string or f"HTTP {status_code}"
            message, field_errors = _extract_error_details(raw_bytes, fallback)
            if on_error is not None:
                if status_code == 404:
                    on_error(NotFoundError(message))
                elif status_code in (400, 422):
                    on_error(ValidationError(message, field_errors=field_errors))
                else:
                    on_error(NetworkError(message, status_code=status_code))
            return

        if network_error != QNetworkReply.NetworkError.NoError:
            is_timeout = network_error == QNetworkReply.NetworkError.TimeoutError
            if on_error is not None:
                on_error(
                    NetworkError(
                        error_string or "Network request failed",
                        status_code=status_code,
                        is_timeout=is_timeout,
                    )
                )
            return

        if status_code == 204 or not raw_bytes.strip():
            if on_success is not None:
                on_success(None)
            return

        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            if on_error is not None:
                on_error(
                    NetworkError(
                        "Invalid JSON response from server",
                        status_code=status_code,
                    )
                )
            return

        if on_success is not None:
            on_success(parsed)
