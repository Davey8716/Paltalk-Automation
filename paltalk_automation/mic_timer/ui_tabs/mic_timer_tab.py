"""Mic timer tab and its worker lifecycle."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from paltalk_automation.mic_timer.backend.mic_timer_worker import MicTimerWorker


class MicTimerTab(QWidget):
    def __init__(self, parent=None, is_closing=None):
        super().__init__(parent)
        self.is_closing = is_closing or (lambda: False)
        self.mic_timer_worker = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 10, 38, 32)
        layout.setSpacing(5)
        layout.addWidget(QLabel('Time the person shown in Talking Now. Keep the room member list visible and unobscured.'))
        controls = QHBoxLayout()
        self.mic_timer_start = QPushButton('Start mic timer')
        self.mic_timer_stop = QPushButton('Stop mic timer')
        self.mic_timer_clear = QPushButton('Clear logs')
        self.mic_timer_stop.setEnabled(False)
        controls.addWidget(self.mic_timer_start)
        controls.addWidget(self.mic_timer_stop)
        controls.addWidget(self.mic_timer_clear)
        controls.addStretch()
        layout.addLayout(controls)
        self.mic_timer_status = QLabel('Start the timer to monitor the visible room.')
        self.mic_timer_status.setObjectName('micTimerStatus')
        self.mic_timer_status.setMinimumHeight(48)
        self.mic_timer_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.mic_timer_status.setWordWrap(True)
        layout.addWidget(self.mic_timer_status)
        self.mic_timer_rooms = {}
        self.mic_timer_logs = []
        room_section = QWidget()
        columns = QHBoxLayout(room_section)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(8)
        columns.setAlignment(Qt.AlignmentFlag.AlignTop)
        for index in range(3):
            column = QVBoxLayout()
            column.setSpacing(3)
            column.setAlignment(Qt.AlignmentFlag.AlignTop)
            column.addWidget(QLabel(f'Room {index + 1}'))
            log = QPlainTextEdit()
            log.setReadOnly(True)
            log.setMaximumHeight(180)
            log.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            log.document().setMaximumBlockCount(2000)
            column.addWidget(log)
            self.mic_timer_logs.append(log)
            columns.addLayout(column)
        room_section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout.addWidget(room_section)
        announcement = QHBoxLayout()
        announcement.addWidget(QLabel('Chat message:'))
        self.mic_message = QLineEdit()
        self.mic_message.setPlaceholderText('Message to post when a speaker reaches the selected time')
        announcement.addWidget(self.mic_message, 1)
        announcement.addWidget(QLabel('Mic time:'))
        self.mic_time = QComboBox()
        for seconds in (30, 60, 120, 180, 240, 300, 600, 900, 1200, 1800, 3600):
            label = f'{seconds} seconds' if seconds < 60 else f'{seconds // 60} minute' + ('s' if seconds != 60 else '')
            self.mic_time.addItem(label, seconds)
        announcement.addWidget(self.mic_time)
        layout.addLayout(announcement)
        self.mic_restrict = QCheckBox('Restrict the speaker at the mic time limit, then remove the restriction after 5 seconds')
        layout.addWidget(self.mic_restrict)
        layout.addStretch(1)
        self.mic_timer_start.clicked.connect(self.start_mic_timer)
        self.mic_timer_stop.clicked.connect(self.stop_mic_timer)
        self.mic_timer_clear.clicked.connect(self.clear_mic_timer_logs)
        self.mic_message.textChanged.connect(self.update_announcement)
        self.mic_time.currentIndexChanged.connect(self.update_announcement)
        self.mic_restrict.toggled.connect(self.update_announcement)

    def update_announcement(self, *_):
        if self.mic_timer_worker:
            self.mic_timer_worker.set_announcement(self.mic_message.text(), self.mic_time.currentData(), self.mic_restrict.isChecked())

    def clear_mic_timer_logs(self):
        for log in self.mic_timer_logs:
            log.clear()

    def log_mic_timer_room(self, room, message):
        room = tuple(room)
        if room not in self.mic_timer_rooms:
            if len(self.mic_timer_rooms) >= len(self.mic_timer_logs):
                self.mic_timer_status.setText('More than three rooms detected; only the first three have logs. Restart the timer to reassign them.')
                return
            self.mic_timer_rooms[room] = len(self.mic_timer_rooms)
        log = self.mic_timer_logs[self.mic_timer_rooms[room]]
        prefix = 'Mic timer: '
        display = message.removeprefix(prefix).replace(' — approximately ', ' — ')
        if display.endswith(' seconds on mic.'):
            cursor = log.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.select(QTextCursor.SelectionType.LineUnderCursor)
            previous = cursor.selectedText()
            if previous.endswith(' seconds on mic.') and previous.rsplit(' — ', 1)[0] == display.rsplit(' — ', 1)[0]:
                cursor.insertText(display)
                return
        log.appendPlainText(display)

    def start_mic_timer(self):
        if self.mic_timer_worker:
            return
        self.mic_timer_worker = MicTimerWorker(self.mic_message.text().strip(), self.mic_time.currentData(), self.mic_restrict.isChecked())
        self.mic_timer_rooms.clear()
        for log in self.mic_timer_logs:
            log.appendPlainText('New timer session')
        self.mic_timer_worker.message.connect(self.mic_timer_status.setText)
        self.mic_timer_worker.room_message.connect(self.log_mic_timer_room)
        self.mic_timer_worker.finished.connect(self.mic_timer_finished)
        self.mic_timer_start.setEnabled(False)
        self.mic_timer_stop.setEnabled(True)
        self.mic_timer_status.setText('Mic timer started; waiting for a confirmed speaker.')
        self.mic_timer_worker.start()

    def stop_mic_timer(self):
        if self.mic_timer_worker:
            self.mic_timer_worker.requestInterruption()
            self.mic_timer_stop.setEnabled(False)

    def mic_timer_finished(self):
        self.mic_timer_worker = None
        self.mic_timer_start.setEnabled(not self.is_closing())
        self.mic_timer_stop.setEnabled(False)
        self.mic_timer_status.setText('Mic timer stopped.')

