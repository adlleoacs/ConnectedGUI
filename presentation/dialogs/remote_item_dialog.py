"""Dialog for creating, replacing (PUT), and patching (PATCH) remote items."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from application.dto.record_dto import (
    CreateRemoteItemRequest,
    PatchRemoteItemRequest,
    RemoteItemDto,
    UpdateRemoteItemRequest,
)
from application.exceptions import ApplicationError, ValidationError

_REMOTE_STATUSES: tuple[str, ...] = ("active", "draft", "archived", "flagged")
_VALID_MODES: frozenset[str] = frozenset({"create", "edit", "patch"})
_MODE_TITLES: dict[str, str] = {
    "create": "Add Remote Item",
    "edit": "Edit Remote Item (PUT)",
    "patch": "Patch Remote Item (PATCH)",
}


class RemoteItemFormDialog(QDialog):
    """Modal dialog supporting create, full edit (PUT), and partial patch (PATCH)."""

    def __init__(
        self,
        mode: str = "create",
        item: RemoteItemDto | None = None,
        parent: QWidget | None = None,
        *,
        on_save: Callable[
            [CreateRemoteItemRequest | UpdateRemoteItemRequest | PatchRemoteItemRequest],
            Any,
        ]
        | None = None,
    ) -> None:
        if mode not in _VALID_MODES:
            expected = sorted(_VALID_MODES)
            raise ValueError(f"Unsupported dialog mode '{mode}'. Expected one of {expected}.")
        if mode in {"edit", "patch"} and item is None:
            raise ValueError(f"RemoteItemDto is required when mode is '{mode}'.")

        super().__init__(parent)
        self._mode = mode
        self._item = item
        self._on_save = on_save

        self.setWindowTitle(_MODE_TITLES[mode])
        self.setModal(True)
        self.resize(460, 380)

        self._setup_ui()
        if item is not None:
            self._populate_from_item(item)

    @property
    def mode(self) -> str:
        """Return the dialog operation mode ('create', 'edit', or 'patch')."""
        return self._mode

    @property
    def title_edit(self) -> QLineEdit:
        """Return the remote item title input."""
        return self._title_edit

    @property
    def category_edit(self) -> QLineEdit:
        """Return the remote item category input."""
        return self._category_edit

    @property
    def status_combo(self) -> QComboBox:
        """Return the remote item status combo box."""
        return self._status_combo

    @property
    def body_edit(self) -> QPlainTextEdit:
        """Return the remote item body input."""
        return self._body_edit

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

        self._title_edit = QLineEdit(self)
        self._title_edit.setPlaceholderText("Item title")

        self._category_edit = QLineEdit(self)
        self._category_edit.setText("general")

        self._status_combo = QComboBox(self)
        self._status_combo.setEditable(True)
        for status in _REMOTE_STATUSES:
            self._status_combo.addItem(status)

        self._body_edit = QPlainTextEdit(self)
        self._body_edit.setPlaceholderText("Item body content...")
        self._body_edit.setMinimumHeight(100)

        form_layout.addRow("Title:", self._title_edit)
        form_layout.addRow("Category:", self._category_edit)
        form_layout.addRow("Status:", self._status_combo)
        form_layout.addRow("Body:", self._body_edit)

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

    def _populate_from_item(self, item: RemoteItemDto) -> None:
        self._title_edit.setText(item.title)
        self._category_edit.setText(item.category)
        idx = self._status_combo.findText(item.status)
        if idx >= 0:
            self._status_combo.setCurrentIndex(idx)
        else:
            self._status_combo.setEditText(item.status)
        self._body_edit.setPlainText(item.body)

    def to_create_request(self) -> CreateRemoteItemRequest:
        """Build a CreateRemoteItemRequest from the current form values."""
        return CreateRemoteItemRequest(
            title=self._title_edit.text(),
            body=self._body_edit.toPlainText(),
            category=self._category_edit.text(),
            status=self._status_combo.currentText(),
        )

    def to_update_request(self) -> UpdateRemoteItemRequest:
        """Build an UpdateRemoteItemRequest from the current form values."""
        if self._item is None:
            raise ValueError("Cannot create UpdateRemoteItemRequest without an existing item.")
        return UpdateRemoteItemRequest(
            id=self._item.id,
            title=self._title_edit.text(),
            body=self._body_edit.toPlainText(),
            category=self._category_edit.text(),
            status=self._status_combo.currentText(),
        )

    def to_patch_request(self) -> PatchRemoteItemRequest:
        """Build a PatchRemoteItemRequest containing only modified fields."""
        if self._item is None:
            raise ValueError("Cannot create PatchRemoteItemRequest without an existing item.")

        title_val = self._title_edit.text()
        category_val = self._category_edit.text()
        status_val = self._status_combo.currentText()
        body_val = self._body_edit.toPlainText()

        return PatchRemoteItemRequest(
            id=self._item.id,
            title=title_val if title_val != self._item.title else None,
            body=body_val if body_val != self._item.body else None,
            category=category_val if category_val != self._item.category else None,
            status=status_val if status_val != self._item.status else None,
        )

    def show_validation_error(
        self,
        message: str,
        field_errors: dict[str, str] | None = None,
    ) -> None:
        """Display an inline validation error message."""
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

    def _build_request_for_mode(
        self,
    ) -> CreateRemoteItemRequest | UpdateRemoteItemRequest | PatchRemoteItemRequest:
        if self._mode == "create":
            return self.to_create_request()
        if self._mode == "edit":
            return self.to_update_request()
        return self.to_patch_request()

    def _on_submit(self) -> None:
        self.clear_validation_error()
        if self._on_save is None:
            self.accept()
            return

        request = self._build_request_for_mode()
        try:
            self._on_save(request)
        except ValidationError as exc:
            self.show_validation_error(str(exc), exc.field_errors)
            return
        except ApplicationError as exc:
            self.show_validation_error(str(exc))
            return

        self.accept()
