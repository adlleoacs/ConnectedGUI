"""Application settings view with read-only summary and runtime REST configuration."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from application.dto.settings_dto import ApplicationSettingsDto
from application.exceptions import ApplicationError
from application.services.remote_item_service import RemoteItemService
from presentation.views.base_view import BaseView

_AUTH_TYPES: tuple[str, ...] = ("none", "bearer", "api_key")


class SettingsView(BaseView):
    """Displays configuration DTO sections and runtime REST endpoint controls."""

    view_id = "settings"
    view_title = "Settings"

    def __init__(
        self,
        settings_dto: ApplicationSettingsDto,
        remote_item_service: RemoteItemService | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings_dto = settings_dto
        self._remote_item_service = remote_item_service
        self._setup_ui()

    @property
    def base_url_input(self) -> QLineEdit:
        """Return the runtime REST Base URL input widget."""
        return self._base_url_input

    @property
    def timeout_spinbox(self) -> QSpinBox:
        """Return the runtime REST timeout spinbox."""
        return self._timeout_spinbox

    @property
    def auth_type_combo(self) -> QComboBox:
        """Return the runtime REST auth type combo box."""
        return self._auth_type_combo

    @property
    def apply_button(self) -> QPushButton:
        """Return the Apply Settings push button."""
        return self._apply_button

    def _setup_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        scroll_area = QScrollArea(self)
        scroll_area.setWidgetResizable(True)

        content = QWidget(scroll_area)
        layout = QVBoxLayout(content)
        layout.setSpacing(12)

        header_label = QLabel("Settings", content)
        header_font = header_label.font()
        header_font.setPointSize(header_font.pointSize() + 5)
        header_font.setBold(True)
        header_label.setFont(header_font)
        layout.addWidget(header_label)

        layout.addWidget(
            self._build_section(
                content,
                "Application",
                [
                    ("Name:", self._settings_dto.app_name),
                    ("Version:", self._settings_dto.app_version),
                ],
            )
        )
        layout.addWidget(
            self._build_section(
                content,
                "SQLite Database",
                [
                    ("Database Path:", self._settings_dto.database_path),
                ],
            )
        )

        auth_status = (
            "Configured via environment"
            if self._settings_dto.rest_auth_configured
            else "Not configured"
        )
        layout.addWidget(
            self._build_section(
                content,
                "REST API Defaults",
                [
                    ("Base URL:", self._settings_dto.rest_base_url),
                    ("Timeout:", f"{self._settings_dto.rest_timeout_ms} ms"),
                    ("Authentication:", auth_status),
                ],
            )
        )
        layout.addWidget(self._build_runtime_rest_section(content))
        layout.addWidget(
            self._build_section(
                content,
                "Logging",
                [
                    ("Log Level:", self._settings_dto.log_level),
                    ("Log File Path:", self._settings_dto.log_file_path),
                ],
            )
        )
        layout.addStretch(1)

        scroll_area.setWidget(content)
        outer_layout.addWidget(scroll_area)

    def _build_runtime_rest_section(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox("Runtime REST Endpoint Configuration", parent)
        form = QFormLayout(group)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        initial_url = (
            self._remote_item_service.base_url
            if self._remote_item_service is not None and self._remote_item_service.base_url
            else self._settings_dto.rest_base_url
        )
        initial_timeout = (
            self._remote_item_service.timeout_ms
            if self._remote_item_service is not None and self._remote_item_service.timeout_ms > 0
            else self._settings_dto.rest_timeout_ms
        )

        self._base_url_input = QLineEdit(initial_url, group)
        self._base_url_input.setPlaceholderText("https://api.example.com/v1")

        self._timeout_spinbox = QSpinBox(group)
        self._timeout_spinbox.setRange(100, 120000)
        self._timeout_spinbox.setSingleStep(500)
        self._timeout_spinbox.setSuffix(" ms")
        self._timeout_spinbox.setValue(max(100, min(120000, initial_timeout)))

        self._auth_type_combo = QComboBox(group)
        for auth_type in _AUTH_TYPES:
            self._auth_type_combo.addItem(auth_type, auth_type)

        self._token_input = QLineEdit(group)
        self._token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._token_input.setPlaceholderText("Optional auth token (not persisted)")

        self._apply_button = QPushButton("Apply Settings", group)
        self._apply_button.setEnabled(self._remote_item_service is not None)
        self._apply_button.clicked.connect(self.apply_rest_settings)

        button_row = QHBoxLayout()
        button_row.addWidget(self._apply_button)
        button_row.addStretch(1)

        form.addRow("Base URL:", self._base_url_input)
        form.addRow("Timeout (ms):", self._timeout_spinbox)
        form.addRow("Auth Type:", self._auth_type_combo)
        form.addRow("Token:", self._token_input)
        form.addRow("", button_row)
        return group

    def apply_rest_settings(self) -> bool:
        """Apply runtime REST configuration to RemoteItemService."""
        if self._remote_item_service is None:
            self.error_occurred.emit("Unavailable", "REST API service is not configured.")
            return False

        base_url = self._base_url_input.text()
        timeout_ms = self._timeout_spinbox.value()
        auth_type = str(self._auth_type_combo.currentData())
        raw_token = self._token_input.text().strip()
        token = raw_token if raw_token else None

        try:
            self._remote_item_service.configure(
                base_url=base_url,
                timeout_ms=timeout_ms,
                auth_type=auth_type,
                token=token,
            )
        except ApplicationError as exc:
            self.error_occurred.emit("Invalid REST Settings", str(exc))
            return False

        self.status_message_requested.emit("REST endpoint settings applied.", 3000)
        return True

    @staticmethod
    def _build_section(
        parent: QWidget,
        title: str,
        rows: list[tuple[str, str]],
    ) -> QGroupBox:
        group = QGroupBox(title, parent)
        form = QFormLayout(group)
        for label_text, value_text in rows:
            value_label = QLabel(value_text, group)
            value_label.setWordWrap(True)
            form.addRow(label_text, value_label)
        return group

    def refresh(self) -> None:
        """Synchronize displayed runtime REST values and emit status confirmation."""
        if self._remote_item_service is not None:
            if self._remote_item_service.base_url:
                self._base_url_input.setText(self._remote_item_service.base_url)
            if self._remote_item_service.timeout_ms > 0:
                self._timeout_spinbox.setValue(
                    max(100, min(120000, self._remote_item_service.timeout_ms))
                )
        self.status_message_requested.emit("Settings display refreshed.", 3000)
