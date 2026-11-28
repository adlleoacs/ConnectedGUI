"""Status bar busy/progress indicator widget with optional cancellation."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QWidget,
)


class StatusIndicatorWidget(QWidget):
    """Compact status widget displaying text, progress bar, and cancel button."""

    cancel_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._status_label = QLabel("Ready", self)
        self._progress_bar = QProgressBar(self)
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        self._progress_bar.setMaximumWidth(160)
        self._progress_bar.setVisible(False)

        self._cancel_button = QPushButton("Cancel", self)
        self._cancel_button.setVisible(False)
        self._cancel_button.clicked.connect(self.cancel_requested.emit)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(8)
        layout.addWidget(self._status_label)
        layout.addWidget(self._progress_bar)
        layout.addWidget(self._cancel_button)

    @property
    def status_label(self) -> QLabel:
        """Return the status text label."""
        return self._status_label

    @property
    def progress_bar(self) -> QProgressBar:
        """Return the progress bar widget."""
        return self._progress_bar

    @property
    def cancel_button(self) -> QPushButton:
        """Return the cancel push button."""
        return self._cancel_button

    def set_busy(
        self,
        busy: bool,
        message: str = "",
        progress: int | None = None,
        cancellable: bool = False,
    ) -> None:
        """Switch between active busy/progress state and idle state."""
        if not busy:
            self.set_idle(message or "Ready")
            return

        self._status_label.setText(message or "Working...")
        if progress is None:
            self._progress_bar.setRange(0, 0)
        else:
            self._progress_bar.setRange(0, 100)
            self._progress_bar.setValue(max(0, min(100, int(progress))))

        self._progress_bar.setVisible(True)
        self._cancel_button.setVisible(cancellable)
        self._cancel_button.setEnabled(cancellable)

    def set_idle(self, message: str = "Ready") -> None:
        """Reset the indicator to its idle state."""
        self._status_label.setText(message)
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setVisible(False)
        self._cancel_button.setVisible(False)
