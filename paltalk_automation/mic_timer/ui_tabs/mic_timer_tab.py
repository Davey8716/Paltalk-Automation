"""Mic timer tab and its worker lifecycle."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from paltalk_automation.mic_timer.backend.mic_timer_worker import MicTimerWorker
from paltalk_automation.mic_timer.backend.timed_post_worker import TimedPostWorker
from paltalk_automation.mic_timer.ui_tabs.message_dropdown import MessageDropdown
from paltalk_automation import settings


class MicTimerTab(QWidget):
    def __init__(self, parent=None, is_closing=None):
        super().__init__(parent)
        self.is_closing = is_closing or (lambda: False)
        self.mic_timer_worker = None
        self.timed_post_worker = None
        self.selected_mic_message = ''
        self.selected_post_message = ''
        self.post_timer = QTimer(self)
        self.post_timer.timeout.connect(self.post_timed_message)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 10, 38, 12)
        layout.setSpacing(5)
        layout.addWidget(QLabel('Time the person shown in Talking Now. Keep the room member list visible and unobscured.'))
        self.mic_timer_start = QPushButton('Start mic timer')
        self.mic_timer_stop = QPushButton('Stop mic timer')
        self.mic_timer_stop.setEnabled(False)
        mic_actions_frame = QFrame()
        mic_actions_frame.setObjectName('micTimerSection')
        mic_actions_layout = QVBoxLayout(mic_actions_frame)
        mic_actions_layout.setContentsMargins(10, 8, 10, 8)
        mic_actions_layout.setSpacing(5)
        subtitle = QLabel('Mic time actions')
        subtitle.setObjectName('micTimeActionsTitle')
        mic_actions_layout.addWidget(subtitle)
        announcement = QHBoxLayout()
        announcement.addWidget(QLabel('Chat message:'))
        self.mic_message = MessageDropdown('Message to post when a speaker reaches the selected time')
        announcement.addWidget(self.mic_message, 1)
        self.mic_message_save = QPushButton('Save')
        self.mic_message_delete = QPushButton('Delete')
        announcement.addWidget(self.mic_message_save)
        announcement.addWidget(self.mic_message_delete)
        mic_actions_layout.addLayout(announcement)
        mic_time_row = QHBoxLayout()
        mic_time_row.addWidget(QLabel('Mic time:'))
        self.mic_time = QComboBox()
        for seconds in (30, 60, 120, 180, 240, 300, 600, 900, 1200, 1800, 3600):
            label = f'{seconds} seconds' if seconds < 60 else f'{seconds // 60} minute' + ('s' if seconds != 60 else '')
            self.mic_time.addItem(label, seconds)
        mic_time_row.addWidget(self.mic_time)
        mic_time_row.addWidget(self.mic_timer_start)
        mic_time_row.addWidget(self.mic_timer_stop)
        mic_time_row.addStretch()
        mic_actions_layout.addLayout(mic_time_row)
        self.mic_restrict = QCheckBox('Restrict the speaker at the mic time limit, then remove the restriction after 5 seconds')
        mic_actions_layout.addWidget(self.mic_restrict)
        layout.addWidget(mic_actions_frame)
        mic_activity_frame = QFrame()
        mic_activity_frame.setObjectName('micTimerSection')
        mic_activity_layout = QVBoxLayout(mic_activity_frame)
        mic_activity_layout.setContentsMargins(10, 8, 10, 8)
        mic_activity_layout.setSpacing(5)
        activity_title = QLabel('Mic timer activity')
        activity_title.setObjectName('micTimeActionsTitle')
        mic_activity_layout.addWidget(activity_title)
        controls = QHBoxLayout()
        self.mic_timer_clear = QPushButton('Clear logs')
        self.mic_timer_clear.setEnabled(False)
        controls.addWidget(self.mic_timer_clear)
        controls.addStretch()
        mic_activity_layout.addLayout(controls)
        self.mic_timer_status = QLabel('Start the timer to monitor the visible room.')
        self.mic_timer_status.setObjectName('micTimerStatus')
        self.mic_timer_status.setMinimumHeight(48)
        self.mic_timer_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.mic_timer_status.setWordWrap(True)
        mic_activity_layout.addWidget(self.mic_timer_status)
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
            log.setMinimumHeight(50)
            log.setMaximumHeight(180)
            log.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            log.document().setMaximumBlockCount(2000)
            column.addWidget(log)
            self.mic_timer_logs.append(log)
            log.textChanged.connect(self.update_clear_logs_enabled)
            columns.addLayout(column)
        room_section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        mic_activity_layout.addWidget(room_section)
        layout.addWidget(mic_activity_frame)
        timed_posting_frame = QFrame()
        timed_posting_frame.setObjectName('micTimerSection')
        timed_posting_layout = QVBoxLayout(timed_posting_frame)
        timed_posting_layout.setContentsMargins(10, 8, 10, 8)
        timed_posting_layout.setSpacing(5)
        post_title = QLabel('Timed chat posting')
        post_title.setObjectName('micTimeActionsTitle')
        timed_posting_layout.addWidget(post_title)
        post_controls = QHBoxLayout()
        post_controls.addWidget(QLabel('Chat message:'))
        self.post_message = MessageDropdown('Message to post at each interval')
        post_controls.addWidget(self.post_message, 1)
        self.post_message_save = QPushButton('Save')
        self.post_message_delete = QPushButton('Delete')
        post_controls.addWidget(self.post_message_save)
        post_controls.addWidget(self.post_message_delete)
        timed_posting_layout.addLayout(post_controls)
        post_timer_row = QHBoxLayout()
        post_timer_row.addWidget(QLabel('Post timer:'))
        self.post_interval = QComboBox()
        for seconds in (30, 60, 120, 180, 240, 300, 600, 900, 1200, 1800, 3600):
            label = f'{seconds} seconds' if seconds < 60 else f'{seconds // 60} minute' + ('s' if seconds != 60 else '')
            self.post_interval.addItem(label, seconds)
        post_timer_row.addWidget(self.post_interval)
        self.post_start = QPushButton('Start posting')
        self.post_stop = QPushButton('Stop posting')
        self.post_start.setEnabled(False)
        self.post_stop.setEnabled(False)
        post_timer_row.addWidget(self.post_start)
        post_timer_row.addWidget(self.post_stop)
        post_timer_row.addStretch()
        timed_posting_layout.addLayout(post_timer_row)
        self.post_status = QLabel('Start posting to begin the countdown.')
        self.post_status.setWordWrap(True)
        timed_posting_layout.addWidget(self.post_status)
        layout.addWidget(timed_posting_frame)
        layout.addStretch(1)
        self.restore_timer_settings()
        for dropdown, save, delete in (
            (self.mic_message, self.mic_message_save, self.mic_message_delete),
            (self.post_message, self.post_message_save, self.post_message_delete),
        ):
            def update_buttons(*_, field=dropdown, save_button=save, delete_button=delete):
                message = field.text().strip()
                save_button.setEnabled(bool(message) and field.findText(message) < 0)
                delete_button.setEnabled(field.findText(field.text()) >= 0)
            save.clicked.connect(dropdown.save_current_message)
            delete.clicked.connect(lambda _checked=False, field=dropdown: field.delete_message(field.findText(field.text())))
            dropdown.textChanged.connect(update_buttons)
            dropdown.messages_changed.connect(update_buttons)
            update_buttons()
        self.mic_timer_start.clicked.connect(self.start_mic_timer)
        self.mic_timer_stop.clicked.connect(self.stop_mic_timer)
        self.mic_timer_clear.clicked.connect(self.clear_mic_timer_logs)
        self.mic_message.textChanged.connect(self.update_announcement)
        self.mic_time.currentIndexChanged.connect(self.update_announcement)
        self.mic_restrict.toggled.connect(self.update_announcement)
        self.post_start.clicked.connect(self.start_timed_posting)
        self.post_stop.clicked.connect(self.stop_timed_posting)
        self.post_interval.currentIndexChanged.connect(self.reset_post_interval)
        self.post_interval.currentIndexChanged.connect(self.save_timer_settings)
        self.mic_time.currentIndexChanged.connect(self.save_timer_settings)
        self.mic_restrict.toggled.connect(self.save_timer_settings)
        self.post_message.textChanged.connect(self.update_post_start_enabled)
        self.mic_message.messages_changed.connect(lambda: self.update_selected_message(self.mic_message, 'selected_mic_message'))
        self.post_message.messages_changed.connect(lambda: self.update_selected_message(self.post_message, 'selected_post_message'))
        self.mic_message.activated.connect(lambda _: self.update_selected_message(self.mic_message, 'selected_mic_message'))
        self.post_message.activated.connect(lambda _: self.update_selected_message(self.post_message, 'selected_post_message'))
        self.update_post_start_enabled()

    def update_selected_message(self, dropdown, attribute):
        messages = dropdown.messages()
        current = dropdown.text()
        previous = getattr(self, attribute)
        setattr(self, attribute, current if current in messages else previous if previous in messages else '')
        self.save_timer_settings()

    def update_post_start_enabled(self, *_):
        self.post_start.setEnabled(bool(self.post_message.text().strip()) and
                                   not self.post_timer.isActive() and not self.is_closing())

    def restore_timer_settings(self):
        try:
            state = settings.load_timer_state()
            for combo, key in ((self.mic_time, 'mic_time'), (self.post_interval, 'post_interval')):
                value = state.get(key)
                if type(value) is int:
                    index = combo.findData(value)
                    if index >= 0:
                        combo.setCurrentIndex(index)
            if type(state.get('mic_restrict')) is bool:
                self.mic_restrict.setChecked(state['mic_restrict'])
            for dropdown, key, selected_key in ((self.mic_message, 'mic_messages', 'selected_mic_message'),
                                                 (self.post_message, 'post_messages', 'selected_post_message')):
                messages = state.get(key, [])
                if isinstance(messages, list):
                    for message in messages:
                        if isinstance(message, str) and message.strip() and dropdown.findText(message) < 0:
                            dropdown.addItem(message)
                    selected = state.get(selected_key)
                    if not isinstance(selected, str) or selected not in dropdown.messages():
                        selected = dropdown.itemText(0) if dropdown.count() else ''
                    dropdown.setEditText(selected)
                    setattr(self, selected_key, selected)
        except (OSError, ValueError, TypeError) as exc:
            self.mic_timer_status.setText(f'Could not load timer settings: {exc}')

    def save_timer_settings(self, *_):
        try:
            settings.save_timer_state(self.mic_time.currentData(), self.post_interval.currentData(),
                                      self.mic_restrict.isChecked(), self.mic_message.messages(),
                                      self.post_message.messages(), self.selected_mic_message,
                                      self.selected_post_message)
        except (OSError, ValueError, TypeError) as exc:
            self.mic_timer_status.setText(f'Could not save timer settings: {exc}')

    def start_timed_posting(self):
        if not self.post_message.text().strip():
            self.post_status.setText('Enter a message before starting.')
            return
        self.post_timer.start(self.post_interval.currentData() * 1000)
        self.post_stop.setEnabled(True)
        if self.post_start.hasFocus():
            self.post_stop.setFocus()
        self.post_start.setEnabled(False)
        self.post_status.setText('Waiting for the first interval.')

    def stop_timed_posting(self):
        self.post_timer.stop()
        self.update_post_start_enabled()
        if self.post_stop.hasFocus():
            (self.post_start if self.post_start.isEnabled() else self.post_message).setFocus()
        self.post_stop.setEnabled(False)
        self.post_status.setText('Timed posting stopped.')

    def reset_post_interval(self, *_):
        if self.post_timer.isActive():
            self.post_timer.start(self.post_interval.currentData() * 1000)
            self.post_status.setText('Interval changed; countdown restarted.')

    def post_timed_message(self):
        if self.timed_post_worker is not None:
            self.post_status.setText('Previous post is still in progress; skipping this interval.')
            return
        message = self.post_message.text().strip()
        if not message:
            self.post_status.setText('Enter a message; this interval was skipped.')
            return
        self.timed_post_worker = TimedPostWorker(message)
        self.timed_post_worker.result.connect(self.timed_post_result)
        self.timed_post_worker.finished.connect(self.timed_post_finished)
        self.timed_post_worker.start()

    def timed_post_result(self, message):
        if self.post_timer.isActive():
            self.post_status.setText(message)
        else:
            self.post_status.setText(f'Timed posting stopped. {message}')

    def timed_post_finished(self):
        self.timed_post_worker = None

    def update_announcement(self, *_):
        if self.mic_timer_worker:
            self.mic_timer_worker.set_announcement(self.mic_message.text(), self.mic_time.currentData(), self.mic_restrict.isChecked())

    def update_clear_logs_enabled(self):
        self.mic_timer_clear.setEnabled(any(not log.document().isEmpty() for log in self.mic_timer_logs))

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

