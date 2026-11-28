"""Dialogs and detail panel for creating, editing, and inspecting local records."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDataWidgetMapper,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from application.dto.record_dto import (
    CreateRecordRequest,
    RecordDto,
    UpdateRecordRequest,
)
from application.exceptions import ApplicationError, ValidationError

_STATUS_OPTIONS: tuple[str, ...] = ("active", "draft", "archived", "flagged")
_PRIORITY_OPTIONS: tuple[tuple[str, int], ...] = (
    ("1 - Low", 1),
    ("2 - Medium", 2),
    ("3 - High", 3),
    ("4 - Critical", 4),
)


class RecordFormDialog(QDialog):
    """Modal dialog for creating or editing a local data record."""

    def __init__(
        self,
        record: RecordDto | None = None,
        parent: QWidget | None = None,
        *,
        on_save: Callable[..., RecordDto] | None = None,
    ) -> None:
        super().__init__(parent)
        self._record = record
        self._on_save = on_save
        self._saved_record: RecordDto | None = None

        self.setWindowTitle("Edit Record" if record is not None else "Add Record")
        self.setModal(True)
        self.resize(460, 440)

        self._setup_ui()
        if record is not None:
            self._populate_from_record(record)

    @property
    def saved_record(self) -> RecordDto | None:
        """Return the RecordDto returned by on_save upon successful submission."""
        return self._saved_record

    @property
    def code_edit(self) -> QLineEdit:
        """Return the record code input widget."""
        return self._code_edit

    @property
    def title_edit(self) -> QLineEdit:
        """Return the record title input widget."""
        return self._title_edit

    @property
    def category_edit(self) -> QLineEdit:
        """Return the record category input widget."""
        return self._category_edit

    @property
    def status_combo(self) -> QComboBox:
        """Return the record status combo box."""
        return self._status_combo

    @property
    def priority_combo(self) -> QComboBox:
        """Return the record priority combo box."""
        return self._priority_combo

    @property
    def tags_edit(self) -> QLineEdit:
        """Return the comma-separated tags input widget."""
        return self._tags_edit

    @property
    def description_edit(self) -> QPlainTextEdit:
        """Return the description plain text edit widget."""
        return self._description_edit

    @property
    def error_label(self) -> QLabel:
        """Return the inline validation error label."""
        return self._error_label

    @property
    def button_box(self) -> QDialogButtonBox:
        """Return the dialog OK/Cancel button box."""
        return self._button_box

    def _setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setSpacing(10)

        form_layout = QFormLayout()
        form_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._code_edit = QLineEdit(self)
        self._code_edit.setPlaceholderText("e.g. REC-001")

        self._title_edit = QLineEdit(self)
        self._title_edit.setPlaceholderText("Record title")

        self._category_edit = QLineEdit(self)
        self._category_edit.setPlaceholderText("e.g. Engineering")

        self._status_combo = QComboBox(self)
        for status in _STATUS_OPTIONS:
            self._status_combo.addItem(status, status)

        self._priority_combo = QComboBox(self)
        for label, value in _PRIORITY_OPTIONS:
            self._priority_combo.addItem(label, value)
        self._priority_combo.setCurrentIndex(1)  # Default: 2 - Medium

        self._tags_edit = QLineEdit(self)
        self._tags_edit.setPlaceholderText("Comma-separated tags (e.g. core, verified)")

        self._description_edit = QPlainTextEdit(self)
        self._description_edit.setPlaceholderText("Optional record description...")
        self._description_edit.setMinimumHeight(90)

        form_layout.addRow("Code:", self._code_edit)
        form_layout.addRow("Title:", self._title_edit)
        form_layout.addRow("Category:", self._category_edit)
        form_layout.addRow("Status:", self._status_combo)
        form_layout.addRow("Priority:", self._priority_combo)
        form_layout.addRow("Tags:", self._tags_edit)
        form_layout.addRow("Description:", self._description_edit)

        self._error_label = QLabel(self)
        self._error_label.setWordWrap(True)
        self._error_label.setStyleSheet("color: #b00020; font-weight: 500;")
        self._error_label.setVisible(False)

        self._button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            Qt.Orientation.Horizontal,
            self,
        )
        self._button_box.accepted.connect(self._on_submit)
        self._button_box.rejected.connect(self.reject)

        root_layout.addLayout(form_layout)
        root_layout.addWidget(self._error_label)
        root_layout.addWidget(self._button_box)

    def _populate_from_record(self, record: RecordDto) -> None:
        self._code_edit.setText(record.code)
        self._title_edit.setText(record.title)
        self._category_edit.setText(record.category)

        status_idx = self._status_combo.findData(record.status)
        if status_idx >= 0:
            self._status_combo.setCurrentIndex(status_idx)

        priority_idx = self._priority_combo.findData(record.priority)
        if priority_idx >= 0:
            self._priority_combo.setCurrentIndex(priority_idx)

        self._tags_edit.setText(", ".join(record.tags))
        self._description_edit.setPlainText(record.description)

    def _parsed_tags(self) -> tuple[str, ...]:
        raw = self._tags_edit.text().strip()
        if not raw:
            return ()
        return tuple(part.strip() for part in raw.split(",") if part.strip())

    def to_create_request(self) -> CreateRecordRequest:
        """Build a CreateRecordRequest from the current form values."""
        return CreateRecordRequest(
            code=self._code_edit.text(),
            title=self._title_edit.text(),
            category=self._category_edit.text(),
            status=str(self._status_combo.currentData()),
            priority=int(self._priority_combo.currentData()),
            description=self._description_edit.toPlainText(),
            tags=self._parsed_tags(),
        )

    def to_update_request(self) -> UpdateRecordRequest:
        """Build an UpdateRecordRequest from the current form values."""
        if self._record is None:
            raise ValueError("Cannot create UpdateRecordRequest without an existing record.")
        return UpdateRecordRequest(
            id=self._record.id,
            code=self._code_edit.text(),
            title=self._title_edit.text(),
            category=self._category_edit.text(),
            status=str(self._status_combo.currentData()),
            priority=int(self._priority_combo.currentData()),
            description=self._description_edit.toPlainText(),
            tags=self._parsed_tags(),
        )

    def show_validation_error(
        self,
        message: str,
        field_errors: dict[str, str] | None = None,
    ) -> None:
        """Display an inline validation or conflict error message."""
        lines = [message]
        if field_errors:
            for field_name, error_text in field_errors.items():
                lines.append(f"- {field_name}: {error_text}")
        self._error_label.setText("\n".join(lines))
        self._error_label.setVisible(True)

    def clear_validation_error(self) -> None:
        """Hide and clear any displayed inline validation error."""
        self._error_label.clear()
        self._error_label.setVisible(False)

    def _on_submit(self) -> None:
        self.clear_validation_error()
        if self._on_save is None:
            self.accept()
            return

        request: CreateRecordRequest | UpdateRecordRequest = (
            self.to_update_request()
            if self._record is not None
            else self.to_create_request()
        )
        try:
            self._saved_record = self._on_save(request)
        except ValidationError as exc:
            self.show_validation_error(str(exc), exc.field_errors)
            return
        except ApplicationError as exc:
            self.show_validation_error(str(exc))
            return

        self.accept()


class RecordDetailPanel(QWidget):
    """Read-only record inspector panel backed by QDataWidgetMapper."""

    _DETAIL_FIELD_COLUMNS: dict[str, int] = {
        "code": 1,
        "title": 2,
        "category": 3,
        "status": 4,
        "priority": 5,
        "updated": 6,
    }

    def __init__(
        self,
        model: QAbstractItemModel | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._mapper = QDataWidgetMapper(self)
        self._setup_ui()
        if model is not None:
            self.set_model(model)

    @property
    def mapper(self) -> QDataWidgetMapper:
        """Return the underlying QDataWidgetMapper instance."""
        return self._mapper

    @property
    def code_field(self) -> QLineEdit:
        """Return the read-only Code field widget."""
        return self._code_field

    @property
    def title_field(self) -> QLineEdit:
        """Return the read-only Title field widget."""
        return self._title_field

    @property
    def category_field(self) -> QLineEdit:
        """Return the read-only Category field widget."""
        return self._category_field

    @property
    def status_field(self) -> QLineEdit:
        """Return the read-only Status field widget."""
        return self._status_field

    @property
    def priority_field(self) -> QLineEdit:
        """Return the read-only Priority field widget."""
        return self._priority_field

    @property
    def updated_field(self) -> QLineEdit:
        """Return the read-only Updated timestamp field widget."""
        return self._updated_field

    def _setup_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        group = QGroupBox("Record Details", self)
        form = QFormLayout(group)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._code_field = self._create_readonly_field(group)
        self._title_field = self._create_readonly_field(group)
        self._category_field = self._create_readonly_field(group)
        self._status_field = self._create_readonly_field(group)
        self._priority_field = self._create_readonly_field(group)
        self._updated_field = self._create_readonly_field(group)

        self._fields: tuple[QLineEdit, ...] = (
            self._code_field,
            self._title_field,
            self._category_field,
            self._status_field,
            self._priority_field,
            self._updated_field,
        )

        form.addRow("Code:", self._code_field)
        form.addRow("Title:", self._title_field)
        form.addRow("Category:", self._category_field)
        form.addRow("Status:", self._status_field)
        form.addRow("Priority:", self._priority_field)
        form.addRow("Updated:", self._updated_field)

        outer_layout.addWidget(group)
        outer_layout.addStretch(1)

    @staticmethod
    def _create_readonly_field(parent: QWidget) -> QLineEdit:
        field = QLineEdit(parent)
        field.setReadOnly(True)
        return field

    def set_model(self, model: QAbstractItemModel) -> None:
        """Bind QDataWidgetMapper columns to the given source or proxy model."""
        self._mapper.clearMapping()
        self._mapper.setModel(model)
        self._mapper.setSubmitPolicy(QDataWidgetMapper.SubmitPolicy.ManualSubmit)
        self._mapper.addMapping(self._code_field, self._DETAIL_FIELD_COLUMNS["code"])
        self._mapper.addMapping(self._title_field, self._DETAIL_FIELD_COLUMNS["title"])
        self._mapper.addMapping(self._category_field, self._DETAIL_FIELD_COLUMNS["category"])
        self._mapper.addMapping(self._status_field, self._DETAIL_FIELD_COLUMNS["status"])
        self._mapper.addMapping(self._priority_field, self._DETAIL_FIELD_COLUMNS["priority"])
        self._mapper.addMapping(self._updated_field, self._DETAIL_FIELD_COLUMNS["updated"])
        self.clear()

    def set_current_index(self, proxy_index: QModelIndex) -> None:
        """Update mapped detail widgets to reflect the selected model index."""
        if not proxy_index.isValid():
            self.clear()
            return
        self._mapper.setRootIndex(proxy_index.parent())
        self._mapper.setCurrentModelIndex(proxy_index)

    def clear(self) -> None:
        """Reset mapper selection and clear all read-only detail fields."""
        self._mapper.setCurrentIndex(-1)
        for field in self._fields:
            field.clear()
