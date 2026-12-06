"""System tray interface and actions."""

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
import json
import subprocess
from paltalk_automation.helper_process import PROJECT_ROOT, helper_command
from PySide6.QtGui import QActionGroup, QIcon
from PySide6.QtWidgets import QLabel, QMenu, QStyle, QSystemTrayIcon, QWidgetAction
from paltalk_automation.status.automation import PRESENCE_STATES


class RoomAdminWorker(QThread):
    result = Signal(str, bool)

    def __init__(self, action, label):
        super().__init__()
        self.action, self.label = action, label

    def run(self):
        try:
            result = subprocess.run(helper_command('admin_console_helper'), cwd=str(PROJECT_ROOT),
                input=json.dumps({'action': self.action}), text=True, capture_output=True, timeout=35,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            data = json.loads(result.stdout)
            if result.returncode or not isinstance(data, dict) or data.get('ok') is not True:
                raise RuntimeError(data.get('error', 'Paltalk did not complete the action.') if isinstance(data, dict)
                                   else 'Invalid response from Paltalk helper.')
        except (OSError, ValueError, subprocess.TimeoutExpired, RuntimeError) as exc:
            self.result.emit(f'{self.label}: {exc}', False)
        else:
            if self.action in ('clear_queue', 'clear_history'):
                self.result.emit(f'{self.label}: confirmed in Paltalk; contents not independently verified.', True)
            else:
                self.result.emit(f'{self.label}: action sent to Paltalk.', True)


class TrayUi:
    def setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon_path = Path(__file__).resolve().parent.parent.parent / 'Icons' / 'Paltalk Automation.ico'
        icon = QIcon(str(icon_path))
        if icon.isNull():
            icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.setWindowIcon(icon)
        self.tray_icon = QSystemTrayIcon(icon, self)
        self.tray_icon.setToolTip("Paltalk Automation")
        menu = QMenu(self)
        def add_heading(text):
            heading = QLabel(text)
            heading.setObjectName('traySectionHeading')
            heading.setStyleSheet('QLabel { background: #2a3140; color: #aebbd0; font-weight: 700; padding: 7px 12px 3px 12px; }')
            heading.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            action = QWidgetAction(menu)
            action.setDefaultWidget(heading)
            action.setEnabled(False)
            menu.addAction(action)

        menu.addAction("Open Paltalk Automation", self.restore_from_tray)
        def add_toggle(text, button):
            action = menu.addAction(text)
            action.setCheckable(True)
            action.setChecked(button.isChecked())
            action.toggled.connect(button.setChecked)
            button.toggled.connect(action.setChecked)

        add_heading('Room Opener')
        room_action = menu.addAction("Open rooms")
        room_action.triggered.connect(self.start_button.click)
        def update_room_action():
            room_action.setText(self.start_button.text())
            room_action.setEnabled(self.start_button.isEnabled())
        menu.aboutToShow.connect(update_room_action)
        add_toggle('Open rooms when Paltalk starts', self.auto_open_button)
        add_heading('Camera Opener')
        camera_action = menu.addAction('Start camera monitoring')
        def update_camera_action():
            if self.camera_stop.isEnabled():
                camera_action.setText('Stop camera monitoring')
                camera_action.setEnabled(True)
            else:
                camera_action.setText('Start camera monitoring')
                camera_action.setEnabled(self.camera_start.isEnabled())
        def toggle_camera_monitoring():
            if self.camera_stop.isEnabled():
                self.camera_stop.click()
            elif self.camera_start.isEnabled():
                self.camera_start.click()
        camera_action.triggered.connect(toggle_camera_monitoring)
        menu.aboutToShow.connect(update_camera_action)
        update_camera_action()
        add_toggle('Start cameras when Paltalk starts', self.camera_auto)
        add_toggle('Portrait adjustment', self.camera_portrait_adjustment)
        add_heading('User Controls')
        presence_group = QActionGroup(menu)
        presence_group.setExclusive(True)
        presence_actions = {}
        for state in PRESENCE_STATES:
            action = menu.addAction(state)
            action.setCheckable(True)
            presence_group.addAction(action)
            presence_actions[state] = action
            action.triggered.connect(lambda checked, value=state: self.status_tab.update_presence(value, from_tray=True))

        clear_status_action = menu.addAction('Clear status')
        clear_status_action.triggered.connect(lambda: self.status_tab.clear_status(from_tray=True))
        self.status_tab.busy_changed.connect(
            lambda busy: clear_status_action.setEnabled(not busy and not self.status_tab.is_closing()))
        clear_status_action.setEnabled(self.status_tab.status_worker is None and not self.status_tab.is_closing())
        speaker_action = menu.addAction('Mute / unmute current room')
        speaker_action.triggered.connect(lambda: self.status_tab.toggle_room_speaker(from_tray=True))
        self.status_tab.busy_changed.connect(
            lambda busy: speaker_action.setEnabled(not busy and not self.status_tab.is_closing()))
        speaker_action.setEnabled(self.status_tab.status_worker is None and not self.status_tab.is_closing())

        def sync_presence(state):
            presence_group.setExclusive(False)
            for name, action in presence_actions.items():
                action.setChecked(name == state)
            presence_group.setExclusive(True)

        self.status_tab.presence_changed.connect(sync_presence)
        self.status_tab.tray_error.connect(lambda message: self.tray_icon.showMessage(
            'Paltalk controls', message, QSystemTrayIcon.MessageIcon.Warning))
        sync_presence(self.status_tab.current_presence)
        add_toggle('Block adverts', self.advert_blocker_tab.advert_toggle)
        add_heading('Mic Timer')
        for name, start, stop in (
            ('mic timer', self.mic_timer_tab.mic_timer_start, self.mic_timer_tab.mic_timer_stop),
            ('timed posting', self.mic_timer_tab.post_start, self.mic_timer_tab.post_stop),
        ):
            action = menu.addAction(f'Start {name}')

            def sync_timer_action(action=action, name=name, start=start, stop=stop):
                stopping = name == 'mic timer' and self.mic_timer_tab.mic_timer_worker is not None and not stop.isEnabled()
                action.setText(f'{"Stop" if stop.isEnabled() or stopping else "Start"} {name}')
                action.setEnabled(stop.isEnabled() or start.isEnabled())

            def toggle_timer_action(checked=False, name=name, start=start, stop=stop, sync=sync_timer_action):
                if stop.isEnabled():
                    stop.click()
                elif start.isEnabled():
                    start.click()
                    if name == 'timed posting' and start.isEnabled():
                        self.tray_icon.showMessage('Timed chat posting', self.mic_timer_tab.post_status.text(),
                                                   QSystemTrayIcon.MessageIcon.Warning)
                sync()

            action.triggered.connect(toggle_timer_action)
            menu.aboutToShow.connect(sync_timer_action)
            if name == 'timed posting':
                self.mic_timer_tab.post_message.textChanged.connect(lambda _text, sync=sync_timer_action: sync())
            sync_timer_action()
        add_heading('Room administration')
        self.room_admin_worker = None
        self.room_admin_actions = []
        for label, command in (('Show Admin Console', 'show_console'),
                               ('Clear mic queue', 'clear_queue'),
                               ('Clear chat history', 'clear_history'),
                               ('Close room', 'close_room')):
            action = menu.addAction(label)
            action.triggered.connect(lambda checked=False, cmd=command, title=label: self.start_room_admin(cmd, title))
            self.room_admin_actions.append(action)
        add_heading('Settings')
        startup_action = menu.addAction('Start with Windows')
        startup_action.setCheckable(True)
        def sync_startup_action():
            startup_action.setChecked(self.start_with_windows.isChecked())
            startup_action.setEnabled(self.start_with_windows.isEnabled())
        def toggle_startup(enabled):
            self.start_with_windows.setChecked(enabled)
            sync_startup_action()
        startup_action.triggered.connect(toggle_startup)
        self.start_with_windows.toggled.connect(lambda _: sync_startup_action())
        menu.aboutToShow.connect(sync_startup_action)
        sync_startup_action()
        add_toggle('Start in tray', self.start_in_tray)
        menu.addSeparator()
        menu.addAction("Quit", self.quit_application)
        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self.tray_activated)
        self.tray_icon.show()


    def start_room_admin(self, command, label):
        if self.room_admin_worker is not None or getattr(self, '_closing_pending', False):
            return
        worker = RoomAdminWorker(command, label)
        self.room_admin_worker = worker
        for action in self.room_admin_actions:
            action.setEnabled(False)
        worker.result.connect(lambda text, ok: self.tray_icon.showMessage(
            'Room administration', text,
            QSystemTrayIcon.MessageIcon.Information if ok else QSystemTrayIcon.MessageIcon.Warning))
        worker.finished.connect(self.room_admin_finished)
        worker.start()

    def room_admin_finished(self):
        self.room_admin_worker = None
        for action in self.room_admin_actions:
            action.setEnabled(not getattr(self, '_closing_pending', False))

    def restore_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()


    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible() and not self.isMinimized() and self.foreground_tracker.is_foreground(self):
                self.hide()
            else:
                self.restore_from_tray()


    def quit_application(self):
        self._quitting = True
        self.close()

