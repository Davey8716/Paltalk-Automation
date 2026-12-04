"""Status message tab."""
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .automation import set_status


class StatusWorker(QThread):
    result = Signal(str, bool)

    def __init__(self, message):
        super().__init__()
        self.message = message

    def run(self):
        try:
            set_status(self.message)
        except Exception as exc:
            self.result.emit(f'Could not update status: {exc}', False)
        else:
            self.result.emit('Status updated in Paltalk.', True)


class StatusTab(QWidget):
    def __init__(self, parent=None, is_closing=None):
        super().__init__(parent)
        self.is_closing = is_closing or (lambda: False)
        self.status_worker = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 10, 38, 32)
        label = QLabel('Set your Paltalk status message. Keep the Paltalk window visible.')
        label.setWordWrap(True)
        layout.addWidget(label)
        controls = QHBoxLayout()
        self.status_input = QLineEdit()
        self.status_input.setPlaceholderText('Enter a status message')
        self.status_input.setAccessibleName('Paltalk status message')
        self.status_button = QPushButton('Update status')
        controls.addWidget(self.status_input)
        controls.addWidget(self.status_button)
        layout.addLayout(controls)
        self.status_result = QLabel('')
        self.status_result.setWordWrap(True)
        layout.addWidget(self.status_result)
        layout.addStretch()
        self.status_button.clicked.connect(self.update_status)
        self.status_input.returnPressed.connect(self.update_status)

    def update_status(self):
        if self.status_worker is not None or self.is_closing():
            return
        message = self.status_input.text()
        if not message.strip():
            self.status_result.setText('Enter a status message.')
            return
        self.status_button.setEnabled(False)
        self.status_result.setText('Updating status...')
        worker = StatusWorker(message)
        self.status_worker = worker
        worker.result.connect(lambda text, success: self.status_result.setText(text))
        worker.finished.connect(self._finished)
        worker.start()

    def _finished(self):
        self.status_worker = None
        self.status_button.setEnabled(not self.is_closing())
