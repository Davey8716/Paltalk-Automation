"""Status message tab."""
import json
import subprocess
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QFrame, QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget

from paltalk_automation.helper_process import PROJECT_ROOT, helper_command
from .automation import PRESENCE_STATES


def run_status_helper(message, presence, timeout=20, action=None):
    try:
        request = {'message': message, 'presence': presence}
        if action is not None:
            request['action'] = action
        result = subprocess.run(
            helper_command('status_helper_process'), cwd=str(PROJECT_ROOT),
            input=json.dumps(request, ensure_ascii=True),
            text=True, capture_output=True, timeout=timeout,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError('Paltalk did not respond in time. Check its window and try again.') from exc
    try:
        response = json.loads(result.stdout)
        if not isinstance(response, dict) or type(response.get('ok')) is not bool:
            raise ValueError('Invalid helper response')
    except (ValueError, TypeError) as exc:
        raise RuntimeError('The Paltalk status helper stopped without a valid response.') from exc
    if not response['ok']:
        raise RuntimeError(response.get('error') or 'Paltalk could not update the status.')
    if result.returncode:
        raise RuntimeError('The Paltalk status helper exited unexpectedly.')


class StatusWorker(QThread):
    result = Signal(str, bool)

    def __init__(self, message, presence=False):
        super().__init__()
        self.message = message
        self.presence = presence

    def run(self):
        try:
            run_status_helper(self.message, self.presence)
        except Exception as exc:
            self.result.emit(f'Could not update status: {exc}', False)
        else:
            self.result.emit(f'Presence set to {self.message} in Paltalk.' if self.presence else 'Status updated in Paltalk.', True)


class SpeakerWorker(QThread):
    result = Signal(str, bool)

    def run(self):
        try:
            run_status_helper('', False, action='toggle_room_speaker')
        except Exception as exc:
            self.result.emit(f'Could not toggle room speaker: {exc}', False)
        else:
            self.result.emit('Room speaker toggled in Paltalk.', True)


class StatusTab(QWidget):
    presence_changed = Signal(str)
    busy_changed = Signal(bool)
    tray_error = Signal(str)

    def __init__(self, parent=None, is_closing=None):
        super().__init__(parent)
        self.is_closing = is_closing or (lambda: False)
        self.status_worker = None
        self.current_presence = ''
        self.pending_presence = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 10, 38, 32)
        presence_frame = QFrame()
        presence_frame.setObjectName('micTimerSection')
        presence_layout = QVBoxLayout(presence_frame)
        presence_layout.setContentsMargins(10, 8, 10, 8)
        presence_layout.setSpacing(5)
        presence_title = QLabel('Paltalk presence')
        presence_title.setObjectName('micTimeActionsTitle')
        presence_layout.addWidget(presence_title)
        presence_controls = QHBoxLayout()
        self.presence_group = QButtonGroup(self)
        self.presence_buttons = {}
        for state in PRESENCE_STATES:
            button = QRadioButton(state)
            self.presence_group.addButton(button)
            self.presence_buttons[state] = button
            presence_controls.addWidget(button)
            button.clicked.connect(lambda checked, value=state: self.update_presence(value))
        presence_controls.addStretch()
        presence_layout.addLayout(presence_controls)
        presence_hint = QLabel('Selection shows the last presence set from this app.')
        presence_hint.setWordWrap(True)
        presence_layout.addWidget(presence_hint)
        layout.addWidget(presence_frame)
        status_frame = QFrame()
        status_frame.setObjectName('micTimerSection')
        status_layout = QVBoxLayout(status_frame)
        status_layout.setContentsMargins(10, 8, 10, 8)
        status_layout.setSpacing(5)
        status_title = QLabel('Status message')
        status_title.setObjectName('micTimeActionsTitle')
        status_layout.addWidget(status_title)
        label = QLabel('Set your Paltalk status message. Keep the Paltalk window visible.')
        label.setWordWrap(True)
        status_layout.addWidget(label)
        controls = QHBoxLayout()
        self.status_input = QLineEdit()
        self.status_input.setPlaceholderText('Enter a status message')
        self.status_input.setAccessibleName('Paltalk status message')
        self.status_input.setMaximumWidth(350)
        self.status_button = QPushButton('Update status')
        self.clear_status_button = QPushButton('Clear status')
        controls.addWidget(self.status_input)
        controls.addWidget(self.status_button)
        controls.addWidget(self.clear_status_button)
        controls.addStretch()
        status_layout.addLayout(controls)
        self.status_result = QLabel('')
        self.status_result.setWordWrap(True)
        status_layout.addWidget(self.status_result)
        layout.addWidget(status_frame)
        audio_frame = QFrame()
        audio_frame.setObjectName('micTimerSection')
        audio_layout = QVBoxLayout(audio_frame)
        audio_layout.setContentsMargins(10, 8, 10, 8)
        audio_layout.setSpacing(5)
        audio_title = QLabel('Room audio')
        audio_title.setObjectName('micTimeActionsTitle')
        audio_layout.addWidget(audio_title)
        self.speaker_button = QPushButton('Mute / unmute current room')
        audio_layout.addWidget(self.speaker_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(audio_frame)
        layout.addStretch()
        self.status_button.clicked.connect(self.update_status)
        self.clear_status_button.clicked.connect(self.clear_status)
        self.speaker_button.clicked.connect(lambda: self.toggle_room_speaker())
        self.status_input.returnPressed.connect(self.update_status)

    def update_status(self):
        if self.status_worker is not None or self.is_closing():
            return
        message = self.status_input.text()
        if not message.strip():
            self.status_result.setText('Enter a status message.')
            return
        self.status_result.setText('Updating status...')
        self._start_worker(StatusWorker(message))

    def clear_status(self, from_tray=False):
        if self.status_worker is not None or self.is_closing():
            return
        self.status_input.clear()
        self.status_result.setText('Clearing status...')
        worker = StatusWorker('')
        worker.result.connect(lambda text, success: self._clear_result(text, success, from_tray))
        self._start_worker(worker, connect_result=False)

    def _clear_result(self, text, success, from_tray):
        if success:
            self.status_result.setText('Status cleared in Paltalk.')
        else:
            self.status_result.setText(text)
            if from_tray:
                self.tray_error.emit(text)

    def toggle_room_speaker(self, from_tray=False):
        if self.status_worker is not None or self.is_closing():
            return
        self.status_result.setText('Toggling room speaker...')
        worker = SpeakerWorker()
        worker.result.connect(lambda text, success: self._speaker_result(text, success, from_tray))
        self._start_worker(worker, connect_result=False)

    def _speaker_result(self, text, success, from_tray):
        self.status_result.setText(text)
        if not success and from_tray:
            self.tray_error.emit(text)

    def _sync_presence(self):
        self.presence_group.setExclusive(False)
        for state, button in self.presence_buttons.items():
            button.setChecked(state == self.current_presence)
        self.presence_group.setExclusive(True)
        self.presence_changed.emit(self.current_presence)

    def update_presence(self, state, from_tray=False):
        # A radio button or QAction changes its check state before emitting clicked.
        self._sync_presence()
        if self.is_closing() or state not in PRESENCE_STATES:
            return
        if self.status_worker is not None:
            self.pending_presence = (state, from_tray)
            self.status_result.setText(f'Presence {state} queued...')
            return
        self.status_result.setText(f'Changing presence to {state}...')
        worker = StatusWorker(state, presence=True)
        worker.result.connect(lambda text, success: self._presence_result(state, from_tray, text, success))
        self._start_worker(worker, connect_result=False)

    def _presence_result(self, state, from_tray, text, success):
        if success:
            self.current_presence = state
        self._sync_presence()
        self.status_result.setText(text)
        if not success and from_tray:
            self.tray_error.emit(text)

    def _start_worker(self, worker, connect_result=True):
        self.status_worker = worker
        self.status_button.setEnabled(False)
        self.clear_status_button.setEnabled(False)
        self.speaker_button.setEnabled(False)
        self.busy_changed.emit(True)
        if connect_result:
            worker.result.connect(lambda text, success: self.status_result.setText(text))
        worker.finished.connect(self._finished)
        worker.start()

    def _finished(self):
        self.status_worker = None
        self.status_button.setEnabled(not self.is_closing())
        self.clear_status_button.setEnabled(not self.is_closing())
        self.speaker_button.setEnabled(not self.is_closing())
        self.busy_changed.emit(False)
        pending, self.pending_presence = self.pending_presence, None
        if pending and not self.is_closing():
            self.update_presence(*pending)
