"""Dashboard overview view displaying live module metrics and quick navigation."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from application.dto.settings_dto import ApplicationSettingsDto
from application.exceptions import ApplicationError
from application.services.record_service import RecordService
from application.services.remote_item_service import RemoteItemService
from presentation.views.base_view import BaseView


class DashboardView(BaseView):
    """Landing dashboard summarizing live SQLite metrics, REST endpoint, and navigation."""

    view_id = "dashboard"
    view_title = "Dashboard"

    def __init__(
        self,
        settings_dto: ApplicationSettingsDto,
        record_service: RecordService | None = None,
        remote_item_service: RemoteItemService | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings_dto = settings_dto
        self._record_service = record_service
        self._remote_item_service = remote_item_service
        self._setup_ui()
        self._refresh_metrics()

    @property
    def total_records_label(self) -> QLabel:
        """Return the label displaying total SQLite record count."""
        return self._total_records_label

    @property
    def category_count_label(self) -> QLabel:
        """Return the label displaying SQLite category count."""
        return self._category_count_label

    @property
    def rest_endpoint_label(self) -> QLabel:
        """Return the label displaying the active REST base URL."""
        return self._rest_endpoint_label

    def _setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setSpacing(16)

        welcome_title = QLabel(f"Welcome to {self._settings_dto.app_name}", self)
        title_font = welcome_title.font()
        title_font.setPointSize(title_font.pointSize() + 6)
        title_font.setBold(True)
        welcome_title.setFont(title_font)

        welcome_subtitle = QLabel(
            f"Version {self._settings_dto.app_version} — "
            "Modular desktop workspace for local SQLite storage and REST API integration.",
            self,
        )
        welcome_subtitle.setWordWrap(True)

        root_layout.addWidget(welcome_title)
        root_layout.addWidget(welcome_subtitle)

        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(12)
        cards_layout.addWidget(self._build_sqlite_card())
        cards_layout.addWidget(self._build_rest_card())
        root_layout.addLayout(cards_layout)

        root_layout.addWidget(self._build_config_summary_card())
        root_layout.addWidget(self._build_quick_navigation_group())
        root_layout.addStretch(1)

    def _build_sqlite_card(self) -> QGroupBox:
        group = QGroupBox("Local SQLite Module", self)
        layout = QVBoxLayout(group)

        status_text = (
            "Status: Connected"
            if self._record_service is not None
            else "Status: Not connected"
        )
        self._sqlite_status_label = QLabel(status_text, group)
        self._total_records_label = QLabel("Total Records: 0", group)
        self._category_count_label = QLabel("Categories: 0", group)
        detail_label = QLabel(
            f"Database path: {self._settings_dto.database_path}",
            group,
        )
        detail_label.setWordWrap(True)

        layout.addWidget(self._sqlite_status_label)
        layout.addWidget(self._total_records_label)
        layout.addWidget(self._category_count_label)
        layout.addWidget(detail_label)
        layout.addStretch(1)
        return group

    def _build_rest_card(self) -> QGroupBox:
        group = QGroupBox("REST API Module", self)
        layout = QVBoxLayout(group)

        status_text = (
            "Status: Connected"
            if self._remote_item_service is not None
            else "Status: Not connected"
        )
        self._rest_status_label = QLabel(status_text, group)
        self._rest_endpoint_label = QLabel(
            f"Base URL: {self._effective_base_url()}",
            group,
        )
        self._rest_endpoint_label.setWordWrap(True)
        self._rest_timeout_label = QLabel(
            f"Timeout: {self._effective_timeout_ms()} ms",
            group,
        )
        default_ep = (
            self._remote_item_service.default_endpoint
            if self._remote_item_service is not None
            else "/items"
        )
        ep_label = QLabel(f"Default endpoint: {default_ep}", group)

        layout.addWidget(self._rest_status_label)
        layout.addWidget(self._rest_endpoint_label)
        layout.addWidget(self._rest_timeout_label)
        layout.addWidget(ep_label)
        layout.addStretch(1)
        return group

    def _build_config_summary_card(self) -> QGroupBox:
        group = QGroupBox("Configuration Summary", self)
        form = QFormLayout(group)
        auth_status = (
            "Configured via environment"
            if self._settings_dto.rest_auth_configured
            else "Not configured"
        )
        form.addRow("Application:", QLabel(self._settings_dto.app_name, group))
        form.addRow("Version:", QLabel(self._settings_dto.app_version, group))
        form.addRow("Database Path:", QLabel(self._settings_dto.database_path, group))
        self._config_base_url_label = QLabel(self._effective_base_url(), group)
        form.addRow("REST Base URL:", self._config_base_url_label)
        form.addRow("REST Authentication:", QLabel(auth_status, group))
        form.addRow("Log Level:", QLabel(self._settings_dto.log_level, group))
        return group

    def _build_quick_navigation_group(self) -> QGroupBox:
        group = QGroupBox("Quick Navigation", self)
        layout = QHBoxLayout(group)

        local_button = QPushButton("Open Local Database", group)
        local_button.clicked.connect(lambda: self.navigation_requested.emit("local_data"))

        rest_button = QPushButton("Open REST API", group)
        rest_button.clicked.connect(lambda: self.navigation_requested.emit("rest_api"))

        viz_button = QPushButton("Open 3D Visualization", group)
        viz_button.clicked.connect(lambda: self.navigation_requested.emit("visualization_3d"))

        settings_button = QPushButton("Open Settings", group)
        settings_button.clicked.connect(lambda: self.navigation_requested.emit("settings"))

        layout.addWidget(local_button)
        layout.addWidget(rest_button)
        layout.addWidget(viz_button)
        layout.addWidget(settings_button)
        layout.addStretch(1)
        return group

    def _effective_base_url(self) -> str:
        if self._remote_item_service is not None and self._remote_item_service.base_url:
            return self._remote_item_service.base_url
        return self._settings_dto.rest_base_url

    def _effective_timeout_ms(self) -> int:
        if self._remote_item_service is not None and self._remote_item_service.timeout_ms > 0:
            return self._remote_item_service.timeout_ms
        return self._settings_dto.rest_timeout_ms

    def _refresh_metrics(self) -> None:
        if self._record_service is not None:
            try:
                total = self._record_service.get_total_count()
                categories = self._record_service.list_categories()
                self._total_records_label.setText(f"Total Records: {total}")
                self._category_count_label.setText(f"Categories: {len(categories)}")
            except ApplicationError as exc:
                self.error_occurred.emit("Dashboard Refresh Error", str(exc))
        else:
            self._total_records_label.setText("Total Records: N/A")
            self._category_count_label.setText("Categories: N/A")

        base_url = self._effective_base_url()
        timeout_ms = self._effective_timeout_ms()
        self._rest_endpoint_label.setText(f"Base URL: {base_url}")
        self._rest_timeout_label.setText(f"Timeout: {timeout_ms} ms")
        self._config_base_url_label.setText(base_url)

    def on_activated(self) -> None:
        """Refresh dashboard metrics whenever the dashboard view becomes active."""
        self._refresh_metrics()

    def refresh(self) -> None:
        """Reload live SQLite and REST summary metrics and emit status confirmation."""
        self._refresh_metrics()
        self.status_message_requested.emit("Dashboard refreshed.", 3000)
