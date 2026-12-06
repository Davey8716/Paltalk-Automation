"""System tray interface and actions."""

from pathlib import Path
import ctypes
from ctypes import wintypes
import sys

from PySide6.QtCore import QEvent, QObject, Qt, QThread, QTimer, Signal
import json
import subprocess
from paltalk_automation.helper_process import PROJECT_ROOT, helper_command
from PySide6.QtGui import QActionGroup, QCursor, QIcon
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QStyle, QSystemTrayIcon, QWidgetAction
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


class EnabledChangeObserver(QObject):
    def __init__(self, callback, parent):
        super().__init__(parent)
        self.callback = callback

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.EnabledChange:
            self.callback()
        return False


class TrayMenu(QMenu):
    """Keep the menu open when a tray control is activated."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        # The tray contains many actions; keep them within the available screen height.
        self.setStyleSheet('QMenu::item { padding: 2px 28px; }')
        self._mouse_hook = None
        self._mouse_callback = None
        self._user32 = None

    def showEvent(self, event):
        super().showEvent(event)
        self._install_mouse_hook()

    def hideEvent(self, event):
        self._remove_mouse_hook()
        super().hideEvent(event)

    def _install_mouse_hook(self):
        if sys.platform != 'win32' or self._mouse_hook:
            return

        class MouseData(ctypes.Structure):
            _fields_ = [('pt', wintypes.POINT), ('mouseData', wintypes.DWORD),
                        ('flags', wintypes.DWORD), ('time', wintypes.DWORD),
                        ('extraInfo', ctypes.c_size_t)]

        user32 = ctypes.WinDLL('user32', use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, callback_type, wintypes.HINSTANCE, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = wintypes.HANDLE
        user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL

        def on_mouse(code, message, data_ptr):
            if code >= 0 and message == 0x0201:  # WM_LBUTTONDOWN
                data = ctypes.cast(data_ptr, ctypes.POINTER(MouseData)).contents
                if not data.flags & 0x03:  # Ignore Windows-injected input from automation.
                    rect = wintypes.RECT()
                    if user32.GetWindowRect(int(self.winId()), ctypes.byref(rect)) and not (
                            rect.left <= data.pt.x < rect.right and rect.top <= data.pt.y < rect.bottom):
                        QTimer.singleShot(0, self.hide)
            return user32.CallNextHookEx(self._mouse_hook, code, message, data_ptr)

        self._user32 = user32
        self._mouse_callback = callback_type(on_mouse)
        self._mouse_hook = user32.SetWindowsHookExW(14, self._mouse_callback, None, 0)  # WH_MOUSE_LL
        if not self._mouse_hook:
            self._mouse_callback = None

    def _remove_mouse_hook(self):
        if self._mouse_hook:
            self._user32.UnhookWindowsHookEx(self._mouse_hook)
            self._mouse_hook = None
        self._mouse_callback = None

    def mouseReleaseEvent(self, event):
        action = self.actionAt(event.position().toPoint())
        if (event.button() == Qt.MouseButton.LeftButton and action is not None
                and action.isEnabled() and not action.isSeparator()
                and not isinstance(action, QWidgetAction) and action.property('keepTrayOpen')):
            action.trigger()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        action = self.activeAction()
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
                and action is not None and action.isEnabled() and action.property('keepTrayOpen')):
            action.trigger()
            event.accept()
            return
        super().keyPressEvent(event)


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
        menu = self.tray_menu = TrayMenu(self)
        QApplication.instance().aboutToQuit.connect(menu.hide)
        def add_heading(text):
            heading = QLabel(text)
            heading.setObjectName('traySectionHeading')
            heading.setStyleSheet('QLabel { background: #2a3140; color: #aebbd0; font-weight: 700; padding: 3px 12px 2px 12px; }')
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
        room_action.triggered.connect(update_room_action)
        add_toggle('Open rooms when Paltalk starts', self.auto_open_button)
        add_heading('Camera Opener')
        camera_action = menu.addAction('Start camera monitoring')
        def update_camera_action():
            if self.camera_stop.isEnabled() or getattr(self, 'camera_worker', None) is not None:
                camera_action.setText('Stop camera monitoring')
                camera_action.setEnabled(self.camera_stop.isEnabled())
            else:
                camera_action.setText('Start camera monitoring')
                camera_action.setEnabled(self.camera_start.isEnabled())
        def toggle_camera_monitoring():
            if self.camera_stop.isEnabled():
                self.camera_stop.click()
            elif self.camera_start.isEnabled():
                self.camera_start.click()
        camera_action.triggered.connect(toggle_camera_monitoring)
        camera_action.triggered.connect(update_camera_action)
        menu.aboutToShow.connect(update_camera_action)
        camera_observer = EnabledChangeObserver(update_camera_action, menu)
        self.camera_start.installEventFilter(camera_observer)
        self.camera_stop.installEventFilter(camera_observer)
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
        for action in menu.actions():
            if action.text() != 'Open Paltalk Automation':
                action.setProperty('keepTrayOpen', True)
        menu.addSeparator()
        menu.addAction("Quit", self.quit_application)
        section_keys = {'Room Opener': 'room_opener', 'Camera Opener': 'camera_opener',
                        'User Controls': 'user_controls', 'Mic Timer': 'mic_timer',
                        'Room administration': 'room_administration'}
        self.tray_sections = {}
        current = None
        for action in menu.actions():
            if isinstance(action, QWidgetAction):
                current = section_keys.get(action.defaultWidget().text())
            if current:
                self.tray_sections.setdefault(current, []).append(action)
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
        if getattr(self, 'tray_menu', None) is not None:
            self.tray_menu.hide()
        self.showNormal()
        self.raise_()
        self.activateWindow()


    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Context:
            menu = self.tray_menu
            if menu.isVisible():
                menu.hide()
                return
            menu.aboutToShow.emit()
            menu.ensurePolished()
            menu.adjustSize()
            position = QCursor.pos()
            screen = QApplication.screenAt(position) or QApplication.primaryScreen()
            if screen:
                available = screen.availableGeometry()
                position.setX(max(available.left(), min(position.x(), available.right() - menu.width() + 1)))
                position.setY(max(available.top(), min(position.y() - menu.height(), available.bottom() - menu.height() + 1)))
            menu.move(position)
            menu.show()
            menu.raise_()
            menu.activateWindow()
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible() and not self.isMinimized() and self.foreground_tracker.is_foreground(self):
                self.hide()
            else:
                self.restore_from_tray()


    def quit_application(self):
        if getattr(self, 'tray_menu', None) is not None:
            self.tray_menu.hide()
        self._quitting = True
        self.close()

