"""Interactive Local SQLite database management view."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QModelIndex, QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from application.dto.record_dto import PagedResult, RecordDto, RecordQuery
from application.exceptions import ApplicationError
from application.services.record_service import RecordService
from application.workflows.data_sync_workflow import DataSyncWorkflow
from presentation.dialogs.record_dialog import RecordDetailPanel, RecordFormDialog
from presentation.models.filter_proxy_model import RecordFilterProxyModel
from presentation.models.record_table_model import RecordTableModel
from presentation.views.base_view import BaseView
from presentation.workers.base_worker import FunctionRunnable, WorkerThreadController
from presentation.workers.task_manager import BackgroundTaskManager

_STATUS_FILTERS: tuple[str, ...] = ("active", "draft", "archived", "flagged")
_PAGE_SIZES: tuple[int, ...] = (25, 50, 100, 250)


class LocalDataView(BaseView):
    """Local SQLite CRUD workspace with filtering, sorting, pagination, and detail mapping."""

    view_id = "local_data"
    view_title = "Local Database"

    def __init__(
        self,
        record_service: RecordService | None = None,
        data_sync_workflow: DataSyncWorkflow | None = None,
        parent: QWidget | None = None,
        *,
        confirm_delete: bool = True,
        task_manager: BackgroundTaskManager | None = None,
        sample_batch_count: int = 2500,
    ) -> None:
        super().__init__(parent)
        self._record_service = record_service
        self._data_sync_workflow = data_sync_workflow
        self._confirm_delete = confirm_delete
        self._task_manager = (
            task_manager if task_manager is not None else BackgroundTaskManager(self)
        )
        self._sample_batch_count = max(1, int(sample_batch_count))

        self._current_page: int = 1
        self._page_size: int = 50
        self._total_count: int = 0
        self._total_pages: int = 1
        self._page_load_generation: int = 0

        self._search_debounce_timer = QTimer(self)
        self._search_debounce_timer.setSingleShot(True)
        self._search_debounce_timer.setInterval(180)
        self._search_debounce_timer.timeout.connect(self._on_debounced_search)

        self._table_model = RecordTableModel(self)
        self._proxy_model = RecordFilterProxyModel(self)
        self._proxy_model.setSourceModel(self._table_model)

        self._setup_ui()
        self._update_action_states()

    @property
    def task_manager(self) -> BackgroundTaskManager:
        """Return the BackgroundTaskManager coordinating async view operations."""
        return self._task_manager

    @property
    def table_model(self) -> RecordTableModel:
        """Return the underlying RecordTableModel."""
        return self._table_model

    @property
    def proxy_model(self) -> RecordFilterProxyModel:
        """Return the RecordFilterProxyModel driving the table view."""
        return self._proxy_model

    @property
    def table_view(self) -> QTableView:
        """Return the QTableView displaying local records."""
        return self._table_view

    @property
    def detail_panel(self) -> RecordDetailPanel:
        """Return the QDataWidgetMapper-backed RecordDetailPanel."""
        return self._detail_panel

    @property
    def search_input(self) -> QLineEdit:
        """Return the free-text search input widget."""
        return self._search_input

    @property
    def category_combo(self) -> QComboBox:
        """Return the category filter combo box."""
        return self._category_combo

    @property
    def status_combo(self) -> QComboBox:
        """Return the status filter combo box."""
        return self._status_combo

    @property
    def page_label(self) -> QLabel:
        """Return the pagination summary label."""
        return self._page_label

    @property
    def page_size_combo(self) -> QComboBox:
        """Return the page size selector combo box."""
        return self._page_size_combo

    def _setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setSpacing(10)

        root_layout.addLayout(self._build_header())
        root_layout.addLayout(self._build_filter_bar())
        root_layout.addLayout(self._build_action_bar())
        root_layout.addWidget(self._build_workspace_splitter(), 1)
        root_layout.addLayout(self._build_pagination_bar())

    def _build_header(self) -> QHBoxLayout:
        header_layout = QHBoxLayout()
        header_label = QLabel("Local Database", self)
        header_font = header_label.font()
        header_font.setPointSize(header_font.pointSize() + 5)
        header_font.setBold(True)
        header_label.setFont(header_font)
        header_layout.addWidget(header_label)
        header_layout.addStretch(1)
        return header_layout

    def _build_filter_bar(self) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setSpacing(8)

        self._search_input = QLineEdit(self)
        self._search_input.setPlaceholderText("Search code, title, category, description, tags...")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._on_search_text_changed)

        self._category_combo = QComboBox(self)
        self._category_combo.addItem("All Categories", None)
        self._category_combo.currentIndexChanged.connect(self._on_filters_changed)

        self._status_combo = QComboBox(self)
        self._status_combo.addItem("All Statuses", None)
        for status in _STATUS_FILTERS:
            self._status_combo.addItem(status, status)
        self._status_combo.currentIndexChanged.connect(self._on_filters_changed)

        self._reset_filters_button = QPushButton("Reset Filters", self)
        self._reset_filters_button.clicked.connect(self.reset_filters)

        layout.addWidget(QLabel("Search:", self))
        layout.addWidget(self._search_input, 2)
        layout.addWidget(QLabel("Category:", self))
        layout.addWidget(self._category_combo, 1)
        layout.addWidget(QLabel("Status:", self))
        layout.addWidget(self._status_combo, 1)
        layout.addWidget(self._reset_filters_button)
        return layout

    def _build_action_bar(self) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setSpacing(8)

        self._add_button = QPushButton("Add", self)
        self._add_button.clicked.connect(self.add_record)

        self._edit_button = QPushButton("Edit", self)
        self._edit_button.clicked.connect(self.edit_selected_record)

        self._delete_button = QPushButton("Delete", self)
        self._delete_button.clicked.connect(self.delete_selected_record)

        self._refresh_button = QPushButton("Refresh", self)
        self._refresh_button.clicked.connect(self.refresh)

        self._generate_button = QPushButton("Generate Sample Data", self)
        self._generate_button.clicked.connect(lambda: self.generate_sample_data_async())

        self._export_button = QPushButton("Export JSON", self)
        self._export_button.clicked.connect(self._on_export_clicked)

        layout.addWidget(self._add_button)
        layout.addWidget(self._edit_button)
        layout.addWidget(self._delete_button)
        layout.addWidget(self._refresh_button)
        layout.addStretch(1)
        layout.addWidget(self._generate_button)
        layout.addWidget(self._export_button)
        return layout

    def _build_workspace_splitter(self) -> QSplitter:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)

        self._table_view = QTableView(splitter)
        self._table_view.setModel(self._proxy_model)
        self._table_view.setSortingEnabled(True)
        self._table_view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table_view.setAlternatingRowColors(True)
        self._table_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table_view.horizontalHeader().setStretchLastSection(True)
        self._table_view.verticalHeader().setVisible(False)
        self._table_view.doubleClicked.connect(lambda _idx: self.edit_selected_record())

        selection_model = self._table_view.selectionModel()
        if selection_model is not None:
            selection_model.currentRowChanged.connect(self._on_current_row_changed)

        self._detail_panel = RecordDetailPanel(self._proxy_model, splitter)
        self._detail_panel.setMinimumWidth(260)

        splitter.addWidget(self._table_view)
        splitter.addWidget(self._detail_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([660, 280])
        return splitter

    def _build_pagination_bar(self) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setSpacing(8)

        self._prev_button = QPushButton("Previous", self)
        self._prev_button.clicked.connect(self.previous_page)

        self._page_label = QLabel("Page 1 of 1 (0 total)", self)

        self._next_button = QPushButton("Next", self)
        self._next_button.clicked.connect(self.next_page)

        self._page_size_combo = QComboBox(self)
        for size in _PAGE_SIZES:
            self._page_size_combo.addItem(str(size), size)
        default_idx = self._page_size_combo.findData(self._page_size)
        if default_idx >= 0:
            self._page_size_combo.setCurrentIndex(default_idx)
        self._page_size_combo.currentIndexChanged.connect(self._on_page_size_changed)

        layout.addWidget(self._prev_button)
        layout.addWidget(self._page_label)
        layout.addWidget(self._next_button)
        layout.addStretch(1)
        layout.addWidget(QLabel("Page Size:", self))
        layout.addWidget(self._page_size_combo)
        return layout

    def on_activated(self) -> None:
        """Load initial page of local records when the view becomes active."""
        if self._record_service is not None:
            self.refresh()

    def refresh(self) -> None:
        """Reload records and categories synchronously from RecordService."""
        self._search_debounce_timer.stop()
        self._page_load_generation += 1
        if self._record_service is None:
            self.status_message_requested.emit(
                "Local Database service is not connected.",
                3000,
            )
            return

        query = self._build_current_query()

        try:
            paged = self._record_service.list_records(query)
            categories = self._record_service.list_categories()
        except ApplicationError as exc:
            self.error_occurred.emit("Local Database Error", str(exc))
            return

        self._apply_loaded_page(paged, categories)

    def load_page_async(self) -> FunctionRunnable | None:
        """Load the current page of records asynchronously via QThreadPool."""
        if self._record_service is None:
            self.status_message_requested.emit(
                "Local Database service is not connected.",
                3000,
            )
            return None

        self._page_load_generation += 1
        generation = self._page_load_generation
        service = self._record_service
        query = self._build_current_query()

        def _fetch() -> tuple[PagedResult[RecordDto], list[str]]:
            return (service.list_records(query), service.list_categories())

        def _on_success(payload: tuple[PagedResult[RecordDto], list[str]]) -> None:
            if generation != self._page_load_generation:
                return
            paged, categories = payload
            self._apply_loaded_page(paged, categories)

        def _on_error(exc: Exception) -> None:
            if generation != self._page_load_generation:
                return
            self.error_occurred.emit("Local Database Error", str(exc))

        return self._task_manager.run_in_pool(
            _fetch,
            on_success=_on_success,
            on_error=_on_error,
            context=self,
        )

    def _build_current_query(self) -> RecordQuery:
        return RecordQuery(
            search_text=self._search_input.text().strip(),
            category=self._category_combo.currentData(),
            status=self._status_combo.currentData(),
            page=self._current_page,
            page_size=self._page_size,
        )

    def _apply_loaded_page(
        self,
        paged: PagedResult[RecordDto],
        categories: list[str],
    ) -> None:
        self._total_count = paged.total_count
        self._total_pages = paged.total_pages
        self._current_page = min(paged.page, self._total_pages)

        self._sync_category_options(categories)
        self._table_model.set_records(paged.items, batch_size=max(200, self._page_size))
        self._detail_panel.clear()
        self._update_pagination_controls()
        self._update_action_states()
        self.status_message_requested.emit(
            f"Loaded {len(paged.items)} of {paged.total_count} local records.",
            3000,
        )

    def reset_filters(self) -> None:
        """Clear all active search, category, and status filters."""
        self._search_debounce_timer.stop()
        with (
            QSignalBlocker(self._search_input),
            QSignalBlocker(self._category_combo),
            QSignalBlocker(self._status_combo),
        ):
            self._search_input.clear()
            self._category_combo.setCurrentIndex(0)
            self._status_combo.setCurrentIndex(0)

        self._proxy_model.set_search_text("")
        self._proxy_model.set_category_filter(None)
        self._proxy_model.set_status_filter(None)
        self._current_page = 1
        if self._record_service is not None:
            self.refresh()

    def previous_page(self) -> None:
        """Navigate to the previous page if available."""
        if self._current_page > 1:
            self._current_page -= 1
            self.refresh()

    def next_page(self) -> None:
        """Navigate to the next page if available."""
        if self._current_page < self._total_pages:
            self._current_page += 1
            self.refresh()

    def add_record(self) -> RecordDto | None:
        """Open RecordFormDialog to create a new local record."""
        if self._record_service is None:
            self.error_occurred.emit("Unavailable", "Local record service is not configured.")
            return None

        dialog = RecordFormDialog(parent=self, on_save=self._record_service.create_record)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.saved_record is None:
            return None

        created = dialog.saved_record
        self._table_model.insert_record(created)
        self._total_count += 1
        self._refresh_categories_quietly()
        self._update_pagination_controls()
        self._select_source_row(self._table_model.rowCount() - 1)
        self._update_action_states()
        self.status_message_requested.emit(f"Created record '{created.code}'.", 3000)
        return created

    def edit_selected_record(self) -> RecordDto | None:
        """Open RecordFormDialog to edit the currently selected record."""
        if self._record_service is None:
            self.error_occurred.emit("Unavailable", "Local record service is not configured.")
            return None

        selected = self.selected_record()
        if selected is None:
            self.status_message_requested.emit("Select a record to edit.", 3000)
            return None

        dialog = RecordFormDialog(
            record=selected,
            parent=self,
            on_save=self._record_service.update_record,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.saved_record is None:
            return None

        updated = dialog.saved_record
        self._table_model.update_record(updated)
        self._refresh_categories_quietly()
        current_idx = self._table_view.currentIndex()
        if current_idx.isValid():
            self._detail_panel.set_current_index(current_idx)
        self._update_action_states()
        self.status_message_requested.emit(f"Updated record '{updated.code}'.", 3000)
        return updated

    def delete_selected_record(self) -> bool:
        """Delete the currently selected record after optional confirmation."""
        if self._record_service is None:
            self.error_occurred.emit("Unavailable", "Local record service is not configured.")
            return False

        selected = self.selected_record()
        if selected is None:
            self.status_message_requested.emit("Select a record to delete.", 3000)
            return False

        if self._confirm_delete:
            answer = QMessageBox.question(
                self,
                "Confirm Delete",
                f"Delete record '{selected.code}' ({selected.title})?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return False

        try:
            self._record_service.delete_record(selected.id)
        except ApplicationError as exc:
            self.error_occurred.emit("Delete Failed", str(exc))
            return False

        self._table_model.remove_record_by_id(selected.id)
        self._total_count = max(0, self._total_count - 1)
        self._update_pagination_controls()
        current_idx = self._table_view.currentIndex()
        if current_idx.isValid():
            self._detail_panel.set_current_index(current_idx)
        else:
            self._detail_panel.clear()
        self._update_action_states()
        self.status_message_requested.emit(f"Deleted record '{selected.code}'.", 3000)
        return True

    def generate_sample_data_async(
        self,
        count: int | None = None,
    ) -> WorkerThreadController | None:
        """Generate sample records asynchronously on a dedicated worker thread."""
        if self._data_sync_workflow is None:
            self.error_occurred.emit("Unavailable", "Data sync workflow is not configured.")
            return None

        workflow = self._data_sync_workflow
        effective_count = self._sample_batch_count if count is None else count

        self.busy_state_changed.emit(
            True,
            f"Generating {effective_count} sample records...",
            0,
            True,
        )

        def _task(
            report_progress: Callable[[int, int, str], None],
            is_cancelled: Callable[[], bool],
        ) -> int:
            return workflow.generate_sample_records(
                effective_count,
                on_progress=report_progress,
                is_cancelled=is_cancelled,
            )

        def _on_progress(current: int, total: int, message: str) -> None:
            pct = max(0, min(100, int((current / total) * 100))) if total > 0 else 0
            self.busy_state_changed.emit(True, message, pct, True)

        def _on_result(inserted: int) -> None:
            self._current_page = 1
            self.refresh()
            self.status_message_requested.emit(f"Generated {inserted} sample records.", 4000)

        def _on_cancelled(partial_inserted: int) -> None:
            self._current_page = 1
            self.refresh()
            self.status_message_requested.emit(
                f"Sample generation cancelled ({partial_inserted} records created).",
                4000,
            )

        def _on_error(exc: Exception) -> None:
            self.error_occurred.emit("Sample Generation Failed", str(exc))

        def _on_finished() -> None:
            self.busy_state_changed.emit(False, "", None, False)
            self._update_action_states()

        controller = self._task_manager.start_long_task(
            _task,
            on_progress=_on_progress,
            on_result=_on_result,
            on_cancelled=_on_cancelled,
            on_error=_on_error,
            on_finished=_on_finished,
            context=self,
        )
        self._update_action_states()
        return controller

    def generate_sample_data(self, count: int = 500) -> int:
        """Generate sample records synchronously via DataSyncWorkflow."""
        if self._data_sync_workflow is None:
            self.error_occurred.emit("Unavailable", "Data sync workflow is not configured.")
            return 0

        self.busy_state_changed.emit(True, f"Generating {count} sample records...", None, False)
        try:
            inserted = self._data_sync_workflow.generate_sample_records(count)
        except ApplicationError as exc:
            self.error_occurred.emit("Sample Generation Failed", str(exc))
            return 0
        finally:
            self.busy_state_changed.emit(False, "Ready", None, False)

        self._current_page = 1
        self.refresh()
        self.status_message_requested.emit(f"Generated {inserted} sample records.", 4000)
        return inserted

    def export_json_async(self, output_path: Path) -> WorkerThreadController | None:
        """Export all local records to JSON asynchronously on a dedicated worker thread."""
        if self._data_sync_workflow is None:
            self.error_occurred.emit("Unavailable", "Data sync workflow is not configured.")
            return None

        workflow = self._data_sync_workflow
        self.busy_state_changed.emit(True, "Exporting records to JSON...", 0, True)

        def _task(
            report_progress: Callable[[int, int, str], None],
            is_cancelled: Callable[[], bool],
        ) -> int:
            return workflow.export_records_to_json(
                output_path,
                on_progress=report_progress,
                is_cancelled=is_cancelled,
            )

        def _on_progress(current: int, total: int, message: str) -> None:
            pct = max(0, min(100, int((current / total) * 100))) if total > 0 else 0
            self.busy_state_changed.emit(True, message, pct, True)

        def _on_result(exported: int) -> None:
            self.status_message_requested.emit(
                f"Exported {exported} records to {output_path.name}.",
                4000,
            )

        def _on_cancelled(_partial: int) -> None:
            self.status_message_requested.emit("JSON export cancelled.", 4000)

        def _on_error(exc: Exception) -> None:
            self.error_occurred.emit("Export Failed", str(exc))

        def _on_finished() -> None:
            self.busy_state_changed.emit(False, "", None, False)
            self._update_action_states()

        controller = self._task_manager.start_long_task(
            _task,
            on_progress=_on_progress,
            on_result=_on_result,
            on_cancelled=_on_cancelled,
            on_error=_on_error,
            on_finished=_on_finished,
            context=self,
        )
        self._update_action_states()
        return controller

    def export_to_path(self, output_path: Path) -> int:
        """Export all local records to a JSON file synchronously using DataSyncWorkflow."""
        if self._data_sync_workflow is None:
            self.error_occurred.emit("Unavailable", "Data sync workflow is not configured.")
            return 0

        self.busy_state_changed.emit(True, "Exporting records to JSON...", None, False)
        try:
            exported = self._data_sync_workflow.export_records_to_json(output_path)
        except (ApplicationError, OSError) as exc:
            self.error_occurred.emit("Export Failed", str(exc))
            return 0
        finally:
            self.busy_state_changed.emit(False, "Ready", None, False)

        self.status_message_requested.emit(
            f"Exported {exported} records to {output_path.name}.",
            4000,
        )
        return exported

    def cancel_active_tasks(self) -> None:
        """Request cooperative cancellation on all active background tasks."""
        self._task_manager.cancel_all()

    def selected_record(self) -> RecordDto | None:
        """Return the RecordDto for the currently selected table row, or None."""
        proxy_index = self._table_view.currentIndex()
        if not proxy_index.isValid():
            return None
        source_index = self._proxy_model.mapToSource(proxy_index)
        return self._table_model.record_at(source_index.row())

    def _on_export_clicked(self) -> None:
        if self._data_sync_workflow is None:
            self.error_occurred.emit("Unavailable", "Data sync workflow is not configured.")
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Local Records to JSON",
            "records_export.json",
            "JSON Files (*.json);;All Files (*)",
        )
        if file_path:
            self.export_json_async(Path(file_path))

    def _on_search_text_changed(self, text: str) -> None:
        self._proxy_model.set_search_text(text)
        if self._record_service is not None:
            self._search_debounce_timer.start()

    def _on_debounced_search(self) -> None:
        self._current_page = 1
        if self._record_service is not None:
            self.load_page_async()

    def _on_filters_changed(self) -> None:
        self._search_debounce_timer.stop()
        self._proxy_model.set_search_text(self._search_input.text())
        self._proxy_model.set_category_filter(self._category_combo.currentData())
        self._proxy_model.set_status_filter(self._status_combo.currentData())
        self._current_page = 1
        if self._record_service is not None:
            self.refresh()

    def _on_page_size_changed(self) -> None:
        selected_size = self._page_size_combo.currentData()
        if isinstance(selected_size, int) and selected_size > 0:
            self._page_size = selected_size
            self._current_page = 1
            if self._record_service is not None:
                self.refresh()

    def _on_current_row_changed(
        self,
        current: QModelIndex,
        _previous: QModelIndex,
    ) -> None:
        self._detail_panel.set_current_index(current)
        self._update_action_states()

    def _select_source_row(self, source_row: int) -> None:
        if not (0 <= source_row < self._table_model.rowCount()):
            return
        source_index = self._table_model.index(source_row, 0)
        proxy_index = self._proxy_model.mapFromSource(source_index)
        if not proxy_index.isValid():
            return
        selection_model = self._table_view.selectionModel()
        if selection_model is not None:
            selection_model.setCurrentIndex(
                proxy_index,
                QItemSelectionModel.SelectionFlag.ClearAndSelect
                | QItemSelectionModel.SelectionFlag.Rows,
            )
        self._detail_panel.set_current_index(proxy_index)

    def _refresh_categories_quietly(self) -> None:
        if self._record_service is None:
            return
        try:
            categories = self._record_service.list_categories()
        except ApplicationError:
            return
        self._sync_category_options(categories)

    def _sync_category_options(self, categories: list[str]) -> None:
        current_value = self._category_combo.currentData()
        with QSignalBlocker(self._category_combo):
            self._category_combo.clear()
            self._category_combo.addItem("All Categories", None)
            for category in categories:
                self._category_combo.addItem(category, category)
            if current_value is not None:
                idx = self._category_combo.findData(current_value)
                self._category_combo.setCurrentIndex(idx if idx >= 0 else 0)

    def _update_pagination_controls(self) -> None:
        self._total_pages = max(1, (self._total_count + self._page_size - 1) // self._page_size)
        self._current_page = min(max(1, self._current_page), self._total_pages)
        self._page_label.setText(
            f"Page {self._current_page} of {self._total_pages} ({self._total_count} total)"
        )
        has_service = self._record_service is not None
        self._prev_button.setEnabled(has_service and self._current_page > 1)
        self._next_button.setEnabled(has_service and self._current_page < self._total_pages)

    def _update_action_states(self) -> None:
        has_service = self._record_service is not None
        has_workflow = self._data_sync_workflow is not None
        has_selection = self.selected_record() is not None
        has_long_task = self._task_manager.active_long_task_count() > 0

        self._add_button.setEnabled(has_service)
        self._edit_button.setEnabled(has_service and has_selection)
        self._delete_button.setEnabled(has_service and has_selection)
        self._refresh_button.setEnabled(has_service)
        self._generate_button.setEnabled(has_workflow and not has_long_task)
        self._export_button.setEnabled(has_workflow and not has_long_task)
