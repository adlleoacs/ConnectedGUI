"""GUI and model tests for RecordTableModel, RecordFilterProxyModel, and LocalDataView."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QMessageBox, QPushButton
from pytestqt.qtbot import QtBot

from application.dto.record_dto import CreateRecordRequest, RecordDto, RecordQuery
from application.exceptions import ValidationError
from application.services.record_service import RecordService
from application.workflows.data_sync_workflow import DataSyncWorkflow
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations.migrator import SqliteMigrator
from data_access.persistence.sqlite.repositories.sqlite_record_repository import (
    SqliteRecordRepository,
)
from presentation.dialogs.record_dialog import RecordFormDialog
from presentation.models.filter_proxy_model import RecordFilterProxyModel
from presentation.models.record_table_model import RecordTableModel
from presentation.views.local_data_view import LocalDataView


def _make_dto(
    record_id: int,
    *,
    code: str | None = None,
    title: str | None = None,
    category: str = "Engineering",
    status: str = "active",
    priority: int = 2,
    description: str = "Record description",
    tags: tuple[str, ...] = ("core",),
    updated_at: str = "2026-01-01T12:00:00+00:00",
) -> RecordDto:
    return RecordDto(
        id=record_id,
        code=code or f"REC-{record_id:04d}",
        title=title or f"Record Title {record_id}",
        category=category,
        status=status,
        priority=priority,
        description=description,
        tags=tags,
        created_at="2026-01-01T10:00:00+00:00",
        updated_at=updated_at,
    )


def _find_button(parent: LocalDataView, text: str) -> QPushButton:
    for button in parent.findChildren(QPushButton):
        if button.text() == text:
            return button
    raise AssertionError(f"Button with text '{text}' not found.")


def _schedule_record_dialog_action(action: Callable[[RecordFormDialog], None]) -> None:
    """Schedule a one-shot callback to interact with a modal RecordFormDialog."""

    def _run() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, RecordFormDialog):
            try:
                action(modal)
            except Exception:
                modal.reject()
                raise

    QTimer.singleShot(0, _run)


@pytest.fixture
def sqlite_wiring(
    tmp_path: Path,
) -> Iterator[tuple[SqliteConnectionManager, RecordService, DataSyncWorkflow]]:
    """Create an isolated migrated SQLite DB wired to RecordService and DataSyncWorkflow."""
    db_path = tmp_path / "data" / "local_gui_test.db"
    manager = SqliteConnectionManager(db_path)
    SqliteMigrator(manager).migrate()
    repository = SqliteRecordRepository(manager)
    service = RecordService(repository)
    workflow = DataSyncWorkflow(service)
    yield manager, service, workflow


def test_record_table_model_incremental_fetch_more() -> None:
    """RecordTableModel loads 450 records incrementally in 200 -> 400 -> 450 batches."""
    model = RecordTableModel()
    records = [_make_dto(idx) for idx in range(1, 451)]

    model.set_records(records, batch_size=200)

    assert model.total_buffered_count() == 450
    assert model.loaded_count() == 200
    assert model.rowCount() == 200
    assert model.canFetchMore() is True

    model.fetchMore()
    assert model.loaded_count() == 400
    assert model.rowCount() == 400
    assert model.canFetchMore() is True

    model.fetchMore()
    assert model.loaded_count() == 450
    assert model.rowCount() == 450
    assert model.canFetchMore() is False

    # Calling fetchMore again when exhausted is a no-op.
    model.fetchMore()
    assert model.rowCount() == 450


def test_record_table_model_granular_insert_update_and_remove(qtbot: QtBot) -> None:
    """insert_record, update_record, and remove_record_by_id emit granular model signals."""
    model = RecordTableModel()
    initial = [_make_dto(1, code="REC-001"), _make_dto(2, code="REC-002")]
    model.set_records(initial, batch_size=200)

    reset_count = 0
    model.modelReset.connect(lambda: nonlocal_reset())

    def nonlocal_reset() -> None:
        nonlocal reset_count
        reset_count += 1

    # Granular insert
    new_record = _make_dto(3, code="REC-003", title="Inserted Record", priority=4)
    with qtbot.waitSignal(model.rowsInserted, timeout=1000) as insert_blocker:
        model.insert_record(new_record)

    assert insert_blocker.args[1:] == [2, 2]
    assert model.rowCount() == 3
    assert model.total_buffered_count() == 3
    assert model.record_at(2) == new_record
    assert model.data(model.index(2, 1)) == "REC-003"
    assert model.data(model.index(2, 5)) == "4 - Critical"

    # Granular update
    updated_record = _make_dto(
        2, code="REC-002", title="Updated Title", status="flagged", priority=3
    )
    with qtbot.waitSignal(model.dataChanged, timeout=1000) as update_blocker:
        updated = model.update_record(updated_record)

    assert updated is True
    assert update_blocker.args[0].row() == 1
    assert update_blocker.args[1].row() == 1
    assert model.data(model.index(1, 2)) == "Updated Title"
    assert model.data(model.index(1, 4)) == "flagged"
    assert model.data(model.index(1, 5)) == "3 - High"
    assert model.data(model.index(1, 0), RecordTableModel.RECORD_ROLE) == updated_record
    assert model.update_record(_make_dto(999)) is False

    # Granular remove
    with qtbot.waitSignal(model.rowsRemoved, timeout=1000) as remove_blocker:
        removed = model.remove_record_by_id(1)

    assert removed is True
    assert remove_blocker.args[1:] == [0, 0]
    assert model.rowCount() == 2
    assert model.total_buffered_count() == 2
    assert [model.record_at(i).id for i in range(model.rowCount())] == [2, 3]
    assert model.remove_record_by_id(999) is False
    assert reset_count == 0


def test_record_filter_proxy_model_filters_and_numeric_sorting() -> None:
    """RecordFilterProxyModel supports text/category/status filters and numeric sorting."""
    source = RecordTableModel()
    records = [
        _make_dto(
            10,
            code="ENG-010",
            title="Pipeline Calibration",
            category="Engineering",
            status="active",
            priority=4,
            description="Sensor calibration workflow",
            tags=("telemetry", "alpha"),
        ),
        _make_dto(
            2,
            code="FIN-002",
            title="Quarterly Ledger",
            category="Finance",
            status="draft",
            priority=1,
            description="Monthly close summary",
            tags=("ledger",),
        ),
        _make_dto(
            1,
            code="ENG-001",
            title="Core Diagnostics",
            category="Engineering",
            status="flagged",
            priority=3,
            description="Node check",
            tags=("critical-tag",),
        ),
        _make_dto(
            20,
            code="OPS-020",
            title="Shift Handover",
            category="Operations",
            status="active",
            priority=2,
            description="Routine handover notes",
            tags=("shift",),
        ),
    ]
    source.set_records(records)

    proxy = RecordFilterProxyModel()
    proxy.setSourceModel(source)

    # Numeric ID sorting (1, 2, 10, 20 — NOT lexicographical 1, 10, 2, 20)
    proxy.sort(0, Qt.SortOrder.AscendingOrder)
    assert [
        proxy.index(r, 0).data(RecordTableModel.RECORD_ROLE).id for r in range(proxy.rowCount())
    ] == [
        1,
        2,
        10,
        20,
    ]
    proxy.sort(0, Qt.SortOrder.DescendingOrder)
    assert [
        proxy.index(r, 0).data(RecordTableModel.RECORD_ROLE).id for r in range(proxy.rowCount())
    ] == [
        20,
        10,
        2,
        1,
    ]

    # Numeric Priority sorting (1, 2, 3, 4)
    proxy.sort(5, Qt.SortOrder.AscendingOrder)
    assert [
        proxy.index(r, 0).data(RecordTableModel.RECORD_ROLE).priority
        for r in range(proxy.rowCount())
    ] == [1, 2, 3, 4]

    # Text search across title, description, and tags (case-insensitive)
    proxy.set_search_text("TELEMETRY")
    assert proxy.rowCount() == 1
    assert proxy.index(0, 1).data() == "ENG-010"

    proxy.set_search_text("handover")
    assert proxy.rowCount() == 1
    assert proxy.index(0, 1).data() == "OPS-020"

    proxy.set_search_text("")
    assert proxy.rowCount() == 4

    # Category filter
    proxy.set_category_filter("Engineering")
    assert proxy.rowCount() == 2
    assert {proxy.index(r, 1).data() for r in range(proxy.rowCount())} == {"ENG-010", "ENG-001"}

    # Combined status filter
    proxy.set_status_filter("flagged")
    assert proxy.rowCount() == 1
    assert proxy.index(0, 1).data() == "ENG-001"

    # Clearing filters restores all rows
    proxy.set_category_filter(None)
    proxy.set_status_filter(None)
    assert proxy.rowCount() == 4


def test_local_data_view_renders_selects_detail_panel_and_filters(
    qtbot: QtBot,
    sqlite_wiring: tuple[SqliteConnectionManager, RecordService, DataSyncWorkflow],
) -> None:
    """LocalDataView renders seeded DB records, updates RecordDetailPanel, and filters/resets."""
    _manager, service, workflow = sqlite_wiring
    service.bulk_create_records(
        [
            CreateRecordRequest(
                code="REC-101",
                title="Pump Telemetry",
                category="Engineering",
                status="active",
                priority=3,
                description="Primary pump telemetry feed",
                tags=("pump", "core"),
            ),
            CreateRecordRequest(
                code="REC-102",
                title="Budget Forecast",
                category="Finance",
                status="draft",
                priority=1,
                description="Annual budget forecast",
                tags=("budget",),
            ),
            CreateRecordRequest(
                code="REC-103",
                title="Valve Audit",
                category="Engineering",
                status="flagged",
                priority=4,
                description="Inspection checklist",
                tags=("valve", "audit"),
            ),
        ]
    )

    view = LocalDataView(record_service=service, data_sync_workflow=workflow, confirm_delete=False)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)
    view.on_activated()

    assert view.table_model.rowCount() == 3
    assert view.proxy_model.rowCount() == 3
    assert view.table_view.model() is view.proxy_model
    assert view.page_label.text() == "Page 1 of 1 (3 total)"

    # Click second row to populate QDataWidgetMapper-backed RecordDetailPanel
    second_idx = view.proxy_model.index(1, 0)
    rect = view.table_view.visualRect(second_idx)
    qtbot.mouseClick(view.table_view.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())

    assert view.detail_panel.code_field.text() == "REC-102"
    assert view.detail_panel.title_field.text() == "Budget Forecast"
    assert view.detail_panel.category_field.text() == "Finance"
    assert view.detail_panel.status_field.text() == "draft"
    assert view.detail_panel.priority_field.text() == "1 - Low"
    assert view.detail_panel.updated_field.text().strip() != ""

    # Filter by category
    eng_idx = view.category_combo.findData("Engineering")
    assert eng_idx > 0
    view.category_combo.setCurrentIndex(eng_idx)
    assert view.proxy_model.rowCount() == 2

    # Filter by status in addition to category
    flagged_idx = view.status_combo.findData("flagged")
    assert flagged_idx > 0
    view.status_combo.setCurrentIndex(flagged_idx)
    assert view.proxy_model.rowCount() == 1
    assert view.proxy_model.index(0, 1).data() == "REC-103"

    # Filter by search text
    view.status_combo.setCurrentIndex(0)
    view.search_input.setText("Telemetry")
    assert view.proxy_model.rowCount() == 1
    assert view.proxy_model.index(0, 1).data() == "REC-101"

    # Reset filters via button click
    reset_btn = _find_button(view, "Reset Filters")
    qtbot.mouseClick(reset_btn, Qt.MouseButton.LeftButton)

    assert view.search_input.text() == ""
    assert view.category_combo.currentIndex() == 0
    assert view.status_combo.currentIndex() == 0
    assert view.proxy_model.rowCount() == 3


def test_local_data_view_pagination_across_more_than_25_records(
    qtbot: QtBot,
    sqlite_wiring: tuple[SqliteConnectionManager, RecordService, DataSyncWorkflow],
) -> None:
    """LocalDataView paginates Next/Previous and page-size changes across 60 records."""
    _manager, service, workflow = sqlite_wiring
    inserted = workflow.generate_sample_records(60)
    assert inserted == 60

    view = LocalDataView(record_service=service, data_sync_workflow=workflow, confirm_delete=False)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)
    view.on_activated()

    next_btn = _find_button(view, "Next")
    prev_btn = _find_button(view, "Previous")

    # Default page size is 50 -> 2 pages (50, 10)
    assert view.table_model.rowCount() == 50
    assert view.page_label.text() == "Page 1 of 2 (60 total)"
    assert prev_btn.isEnabled() is False
    assert next_btn.isEnabled() is True

    qtbot.mouseClick(next_btn, Qt.MouseButton.LeftButton)
    assert view.table_model.rowCount() == 10
    assert view.page_label.text() == "Page 2 of 2 (60 total)"
    assert prev_btn.isEnabled() is True
    assert next_btn.isEnabled() is False

    qtbot.mouseClick(prev_btn, Qt.MouseButton.LeftButton)
    assert view.table_model.rowCount() == 50
    assert view.page_label.text() == "Page 1 of 2 (60 total)"

    # Change page size to 25 -> 3 pages (25, 25, 10)
    idx_25 = view.page_size_combo.findData(25)
    assert idx_25 >= 0
    view.page_size_combo.setCurrentIndex(idx_25)

    assert view.table_model.rowCount() == 25
    assert view.page_label.text() == "Page 1 of 3 (60 total)"
    assert next_btn.isEnabled() is True

    qtbot.mouseClick(next_btn, Qt.MouseButton.LeftButton)
    assert view.table_model.rowCount() == 25
    assert view.page_label.text() == "Page 2 of 3 (60 total)"

    qtbot.mouseClick(next_btn, Qt.MouseButton.LeftButton)
    assert view.table_model.rowCount() == 10
    assert view.page_label.text() == "Page 3 of 3 (60 total)"
    assert next_btn.isEnabled() is False


def test_local_data_view_create_update_and_delete_persist_to_sqlite(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    sqlite_wiring: tuple[SqliteConnectionManager, RecordService, DataSyncWorkflow],
) -> None:
    """Create, Update, and Delete in LocalDataView update SQLite, model, and detail panel."""
    _manager, service, workflow = sqlite_wiring
    view = LocalDataView(record_service=service, data_sync_workflow=workflow, confirm_delete=True)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)
    view.on_activated()

    assert view.table_model.rowCount() == 0

    # 1. Create via Add button + RecordFormDialog
    def _fill_create_dialog(dialog: RecordFormDialog) -> None:
        dialog.code_edit.setText("REC-500")
        dialog.title_edit.setText("Created GUI Record")
        dialog.category_edit.setText("Quality")
        dialog.status_combo.setCurrentIndex(dialog.status_combo.findData("active"))
        dialog.priority_combo.setCurrentIndex(dialog.priority_combo.findData(3))
        dialog.tags_edit.setText("gui, verified")
        dialog.description_edit.setPlainText("Created through LocalDataView")
        ok_btn = dialog.button_box.button(QDialogButtonBox.StandardButton.Ok)
        assert ok_btn is not None
        ok_btn.click()

    _schedule_record_dialog_action(_fill_create_dialog)
    qtbot.mouseClick(_find_button(view, "Add"), Qt.MouseButton.LeftButton)

    assert view.table_model.rowCount() == 1
    assert service.get_total_count() == 1
    created_dto = view.table_model.record_at(0)
    assert created_dto is not None
    assert created_dto.code == "REC-500"
    assert created_dto.title == "Created GUI Record"
    assert view.detail_panel.code_field.text() == "REC-500"
    assert view.detail_panel.priority_field.text() == "3 - High"

    # 2. Update via Edit button + RecordFormDialog
    selection_model = view.table_view.selectionModel()
    assert selection_model is not None
    selection_model.setCurrentIndex(
        view.proxy_model.index(0, 0),
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
    )

    def _fill_edit_dialog(dialog: RecordFormDialog) -> None:
        dialog.title_edit.setText("Edited GUI Record")
        dialog.status_combo.setCurrentIndex(dialog.status_combo.findData("flagged"))
        dialog.priority_combo.setCurrentIndex(dialog.priority_combo.findData(4))
        ok_btn = dialog.button_box.button(QDialogButtonBox.StandardButton.Ok)
        assert ok_btn is not None
        ok_btn.click()

    _schedule_record_dialog_action(_fill_edit_dialog)
    qtbot.mouseClick(_find_button(view, "Edit"), Qt.MouseButton.LeftButton)

    assert view.table_model.rowCount() == 1
    persisted = service.get_record(created_dto.id)
    assert persisted.title == "Edited GUI Record"
    assert persisted.status == "flagged"
    assert persisted.priority == 4
    assert view.detail_panel.title_field.text() == "Edited GUI Record"
    assert view.detail_panel.status_field.text() == "flagged"
    assert view.detail_panel.priority_field.text() == "4 - Critical"

    # 3. Delete: first decline confirmation, then confirm deletion
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *_args, **_kwargs: QMessageBox.StandardButton.No,
    )
    qtbot.mouseClick(_find_button(view, "Delete"), Qt.MouseButton.LeftButton)
    assert view.table_model.rowCount() == 1
    assert service.get_total_count() == 1

    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes,
    )
    qtbot.mouseClick(_find_button(view, "Delete"), Qt.MouseButton.LeftButton)
    assert view.table_model.rowCount() == 0
    assert service.get_total_count() == 0
    assert service.list_records(RecordQuery()).items == ()
    assert view.detail_panel.code_field.text() == ""


def test_record_form_dialog_displays_inline_validation_error(
    qtbot: QtBot,
    sqlite_wiring: tuple[SqliteConnectionManager, RecordService, DataSyncWorkflow],
) -> None:
    """RecordFormDialog displays inline validation errors when on_save raises ValidationError."""
    _manager, service, _workflow = sqlite_wiring

    def _on_save(request: CreateRecordRequest) -> RecordDto:  # type: ignore[override]
        return service.create_record(request)

    dialog = RecordFormDialog(on_save=_on_save)  # type: ignore[arg-type]
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitExposed(dialog)

    # Submit empty form -> RecordService raises ValidationError
    ok_btn = dialog.button_box.button(QDialogButtonBox.StandardButton.Ok)
    assert ok_btn is not None
    qtbot.mouseClick(ok_btn, Qt.MouseButton.LeftButton)

    assert dialog.result() == 0
    assert dialog.saved_record is None
    assert dialog.error_label.isVisible() is True
    assert "validation" in dialog.error_label.text().lower()

    # Verify explicit ValidationError with field_errors renders field details
    def _always_invalid(_request: object) -> RecordDto:
        raise ValidationError(
            "Validation failed",
            {"code": "Code must not be blank.", "title": "Title is required."},
        )

    dialog_with_fields = RecordFormDialog(on_save=_always_invalid)
    qtbot.addWidget(dialog_with_fields)
    dialog_with_fields.show()
    qtbot.waitExposed(dialog_with_fields)

    ok_btn_2 = dialog_with_fields.button_box.button(QDialogButtonBox.StandardButton.Ok)
    assert ok_btn_2 is not None
    qtbot.mouseClick(ok_btn_2, Qt.MouseButton.LeftButton)

    assert dialog_with_fields.result() == 0
    assert dialog_with_fields.error_label.isVisible() is True
    error_text = dialog_with_fields.error_label.text()
    assert "Validation failed" in error_text
    assert "code: Code must not be blank." in error_text
    assert "title: Title is required." in error_text

    # Filling valid data on the first dialog clears the error and accepts
    dialog.code_edit.setText("REC-VAL-1")
    dialog.title_edit.setText("Valid Title")
    dialog.category_edit.setText("Engineering")
    qtbot.mouseClick(ok_btn, Qt.MouseButton.LeftButton)

    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.saved_record is not None
    assert dialog.saved_record.code == "REC-VAL-1"
    assert dialog.error_label.isVisible() is False


def test_local_data_view_debounces_rapid_search_input_and_stops_on_reset(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    sqlite_wiring: tuple[SqliteConnectionManager, RecordService, DataSyncWorkflow],
) -> None:
    """Rapid typing debounces into a single async query and reset_filters stops pending timer."""
    _manager, service, workflow = sqlite_wiring
    service.bulk_create_records(
        [
            CreateRecordRequest(
                code="REC-A1",
                title="Alpha Telemetry",
                category="Engineering",
                status="active",
                priority=2,
            ),
            CreateRecordRequest(
                code="REC-B1",
                title="Beta Diagnostics",
                category="Operations",
                status="active",
                priority=2,
            ),
            CreateRecordRequest(
                code="REC-G1",
                title="Gamma Ledger",
                category="Finance",
                status="draft",
                priority=1,
            ),
        ]
    )

    view = LocalDataView(record_service=service, data_sync_workflow=workflow, confirm_delete=False)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)
    view.on_activated()
    assert view.table_model.rowCount() == 3

    recorded_queries: list[RecordQuery] = []
    original_list_records = service.list_records

    def _spy_list_records(query: RecordQuery | None = None):
        recorded_queries.append(query if query is not None else RecordQuery())
        return original_list_records(query)

    monkeypatch.setattr(service, "list_records", _spy_list_records)

    try:
        # Rapid typing without waiting 180ms between keystrokes must not fire 3 queries
        view.search_input.setText("Al")
        view.search_input.setText("Alp")
        view.search_input.setText("Alpha")
        assert recorded_queries == []

        # Wait for the single debounced async query to complete
        qtbot.waitUntil(
            lambda: (
                len(recorded_queries) == 1
                and view.task_manager.active_pool_task_count() == 0
                and view.table_model.rowCount() == 1
            ),
            timeout=3000,
        )
        assert recorded_queries[0].search_text == "Alpha"
        assert view.proxy_model.rowCount() == 1
        assert view.proxy_model.index(0, 1).data() == "REC-A1"

        # Typing and immediately clicking Reset Filters stops the pending debounce timer
        recorded_queries.clear()
        view.search_input.setText("Beta")
        assert recorded_queries == []
        view.reset_filters()

        assert len(recorded_queries) == 1
        assert recorded_queries[0].search_text == ""
        assert view.table_model.rowCount() == 3

        # Wait past the 180ms debounce window to confirm no stale search query fires
        qtbot.wait(250)
        assert len(recorded_queries) == 1
        assert view.table_model.rowCount() == 3
    finally:
        view.task_manager.shutdown()
