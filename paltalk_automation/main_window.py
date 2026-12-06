"""Main application window."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from . import settings
from .login_launcher import open_login_apps
from .camera_opener.ui_tabs.camera_opener_ui import CameraOpenerUi
from .room_opener.ui_tabs.room_opener_ui import RoomOpenerUi
from .foreground import ForegroundTracker
from .ui_tabs.tray_ui import TrayUi
from .ui_tabs.settings_menu_ui import SettingsMenuUi
from .shutdown_coordinator import ShutdownCoordinator
from paltalk_automation.advert_blocker.ui_tabs.advert_blocker_tab import AdvertBlockerTab
from paltalk_automation.admin_actions.ui_tabs.admin_actions_tab import AdminActionsTab
from paltalk_automation.mic_timer.ui_tabs.mic_timer_tab import MicTimerTab
from paltalk_automation.status.tab import StatusTab
from paltalk_automation.room_opener.ui_tabs.room_opener_tab import RoomOpenerTab
from .styles import APP_STYLE
from .paltalk_startup_coordinator import PaltalkStartupCoordinator



class MainWindow(CameraOpenerUi, RoomOpenerUi, SettingsMenuUi, TrayUi, QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Paltalk Automation")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, False)
        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        self.resize(1000,
                    min(950, available.height()) if available else 950)
        self.setMinimumSize(850, 620)
        self.initialize_room_state()
        self.initialize_camera_state()
        self._closing_pending = False
        self.shutdown_coordinator = ShutdownCoordinator(self)
        self._quitting = False
        self._camera_original_size = None
        self._camera_expanded_size = None
        self.tray_icon = None
        self.foreground_tracker = ForegroundTracker()
        self.paltalk_was_running = False
        self.paltalk_startup = PaltalkStartupCoordinator(self)
        self.setStyleSheet(APP_STYLE)

        tabs = QTabWidget()
        self.tabs = tabs
        settings_button = self.create_settings_menu(tabs)
        self.room_opener_tab = RoomOpenerTab(self)
        self.bind_room_widgets()
        tabs.addTab(self.room_opener_tab, "Room Opener")
        self.create_camera_tab(tabs)
        self.advert_blocker_tab = AdvertBlockerTab(self.log)
        self.status_tab = StatusTab(is_closing=lambda: self._closing_pending)
        self.status_tab.layout().setContentsMargins(0, 5, 0, 0)
        self.advert_blocker_tab.layout().insertWidget(1, self.status_tab)
        tabs.addTab(self.advert_blocker_tab, 'User Controls')
        self.mic_timer_tab = MicTimerTab(is_closing=lambda: self._closing_pending)
        tabs.addTab(self.mic_timer_tab, 'Mic Timer')
        self.admin_actions_tab = AdminActionsTab(is_closing=lambda: self._closing_pending)
        tabs.addTab(self.admin_actions_tab, 'Auto Moderation')
        self.section_pages = {'room_opener': self.room_opener_tab, 'camera_opener': tabs.widget(1),
                              'user_controls': self.advert_blocker_tab, 'mic_timer': self.mic_timer_tab,
                              'auto_moderation': self.admin_actions_tab}
        self.section_visibility = {key: True for key in self.section_actions}
        self.windows_startup_status_labels = []
        for page in (self.room_opener_tab, self.admin_actions_tab, self.advert_blocker_tab, self.mic_timer_tab):
            if page in (self.advert_blocker_tab, self.mic_timer_tab):
                page.tray_status_label = QLabel('Start in tray: Off')
                page.layout().insertWidget(0, page.tray_status_label, alignment=Qt.AlignmentFlag.AlignRight)
            label = QLabel()
            page.layout().insertWidget(1, label, alignment=Qt.AlignmentFlag.AlignRight)
            self.windows_startup_status_labels.append(label)
        camera_label = QLabel()
        tabs.widget(1).layout().insertWidget(1, camera_label, alignment=Qt.AlignmentFlag.AlignRight)
        self.windows_startup_status_labels.append(camera_label)
        self.update_windows_startup_status()
        self.start_with_windows.toggled.connect(lambda _: self.update_windows_startup_status())
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        toolbar = QHBoxLayout()
        login_button = QPushButton('Open Paltalk and Proton Mail')
        login_button.clicked.connect(self.open_login_apps)
        toolbar.addWidget(login_button)
        toolbar.addStretch()
        toolbar.addWidget(settings_button)
        layout.addLayout(toolbar)
        layout.addWidget(tabs)
        self.setCentralWidget(container)
        # Measure after the inherited stylesheet has been applied to the button.
        self.start_button.setMinimumWidth(self.start_button.sizeHint().width())
        try:
            app_state = settings.load_app_state()
            stored_visibility = app_state.get('section_visibility', {})
            if isinstance(stored_visibility, dict):
                for key in self.section_visibility:
                    if isinstance(stored_visibility.get(key), bool):
                        self.section_visibility[key] = stored_visibility[key]
            for key, page in self.section_pages.items():
                tabs.setTabVisible(tabs.indexOf(page), self.section_visibility[key])
            for key, action in self.section_actions.items():
                action.setChecked(self.section_visibility[key])
            selected_tab = app_state.get('selected_tab', 'room_opener')
            selected_index = {'room_opener': 0, 'camera_opener': 1, 'advert_blocker': 2,
                              'admin_actions': 4, 'timer': 3, 'status': 2}.get(selected_tab, 0)
            if tabs.isTabVisible(selected_index):
                tabs.setCurrentIndex(selected_index)
            self.start_in_tray.setChecked(bool(app_state.get('start_in_tray', False)))
            self.update_tray_status(self.start_in_tray.isChecked())
            self.advert_blocker_tab.advert_toggle.setChecked(app_state.get('advert_overlay_enabled') is True)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.log.appendPlainText(f'Could not load app state: {exc}')
        tabs.currentChanged.connect(self.save_selected_tab)
        tabs.currentChanged.connect(self.resize_for_camera_tab)
        self.resize_for_camera_tab(tabs.currentIndex())
        self.start_in_tray.toggled.connect(self.save_start_in_tray)
        self.start_in_tray.toggled.connect(self.update_tray_status)
        self.advert_blocker_tab.advert_toggle.toggled.connect(self.advert_blocker_tab.set_advert_overlay_enabled)
        if not self.section_visibility['user_controls']:
            self.advert_blocker_tab.advert_toggle.blockSignals(True)
            self.advert_blocker_tab.advert_toggle.setChecked(False)
            self.advert_blocker_tab.advert_toggle.blockSignals(False)
        self.advert_blocker_tab.set_advert_overlay_enabled(
            self.advert_blocker_tab.advert_toggle.isChecked() and self.section_visibility['user_controls'], save=False)
        QApplication.instance().aboutToQuit.connect(self.advert_blocker_tab.advert_tracker.stop)

        self.setup_room_controls()
        self.paltalk_startup.start()
        self.start_room_timers()
        self.setup_tray()
        for key, action in self.section_actions.items():
            action.toggled.connect(lambda visible, name=key: self.set_section_visible(name, visible))
            self.apply_tray_section_visibility(key)







    def open_login_apps(self):
        errors = open_login_apps()
        if errors:
            QMessageBox.warning(self, 'Open Paltalk and Proton Mail', '\n'.join(errors))

    def closeEvent(self, event):
        self.shutdown_coordinator.close_event(event)

    def apply_tray_section_visibility(self, key):
        for action in getattr(self, 'tray_sections', {}).get(key, ()):
            action.setVisible(self.section_visibility[key])

    def set_section_visible(self, key, visible):
        self.section_visibility[key] = visible
        page = self.section_pages.get(key)
        if not visible:
            if key == 'room_opener':
                self.auto_open_pending = False
                self.auto_open_attempts_remaining = 0
                self.auto_open_handled_for_session = True
                if self.worker:
                    self.stop()
            elif key == 'camera_opener':
                self.camera_auto_handled = True
                self.stop_cameras()
            elif key == 'user_controls':
                self.advert_blocker_tab.advert_toggle.blockSignals(True)
                self.advert_blocker_tab.advert_toggle.setChecked(False)
                self.advert_blocker_tab.advert_toggle.blockSignals(False)
                self.advert_blocker_tab.set_advert_overlay_enabled(False, save=False)
            elif key == 'mic_timer':
                self.mic_timer_tab.stop_mic_timer()
                self.mic_timer_tab.stop_timed_posting()
            elif key == 'auto_moderation':
                self.admin_actions_tab.stop_chat_reader()
        if page is not None:
            self.tabs.setTabVisible(self.tabs.indexOf(page), visible)
        self.apply_tray_section_visibility(key)
        try:
            settings.save_app_state(section_visibility=self.section_visibility)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.log.appendPlainText(f'Could not save app state: {exc}')

    def save_selected_tab(self, index):
        if index < 0:
            return
        try:
            settings.save_app_state({0: 'room_opener', 1: 'camera_opener', 2: 'advert_blocker', 3: 'timer', 4: 'admin_actions'}.get(index, 'room_opener'))
        except OSError as exc:
            self.log.appendPlainText(f'Could not save app state: {exc}')

    def resize_for_camera_tab(self, index):
        if index == 1:
            if self._camera_original_size is not None:
                return
            self._camera_original_size = self.size()
            screen = self.screen() or QApplication.primaryScreen()
            available = screen.availableGeometry() if screen else None
            target_width = max(self.width(), 1880)
            if available:
                target_width = min(target_width, available.width())
            self.resize(target_width, self.height())
            self._camera_expanded_size = self.size()
            if available and self.frameGeometry().right() > available.right():
                self.move(max(available.left(), available.right() - self.frameGeometry().width() + 1), self.y())
        elif self._camera_original_size is not None:
            if self.size() == self._camera_expanded_size:
                self.resize(self._camera_original_size)
            self._camera_original_size = None
            self._camera_expanded_size = None

    def save_start_in_tray(self, enabled):
        try:
            settings.save_app_state(start_in_tray=enabled)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.log.appendPlainText(f'Could not save app state: {exc}')

    def update_tray_status(self, enabled):
        text = f'Start in tray: {"On" if enabled else "Off"}'
        self.admin_actions_tab.tray_status_label.setText(text)
        self.room_tray_status_label.setText(text)
        self.camera_tray_status_label.setText(text)
        self.advert_blocker_tab.tray_status_label.setText(text)
        self.mic_timer_tab.tray_status_label.setText(text)

    def update_windows_startup_status(self):
        state = ('On' if self.start_with_windows.isChecked() else 'Off') if self.start_with_windows.isEnabled() else 'Unavailable'
        for label in self.windows_startup_status_labels:
            label.setText(f'Start with Windows: {state}')













