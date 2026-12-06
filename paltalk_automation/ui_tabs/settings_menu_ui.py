"""Application settings menu."""

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QMessageBox, QToolButton

from paltalk_automation import settings, windows_startup


class SettingsMenu(QMenu):
    """Keep settings toggles open until the menu is dismissed."""

    def mouseReleaseEvent(self, event):
        action = self.actionAt(event.position().toPoint())
        if (event.button() == Qt.MouseButton.LeftButton and action is not None
                and action.isEnabled() and action.isCheckable()):
            action.trigger()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        action = self.activeAction()
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
                and action is not None and action.isEnabled() and action.isCheckable()):
            action.trigger()
            event.accept()
            return
        super().keyPressEvent(event)


class SettingsMenuUi:
    def create_settings_menu(self, tabs):
        menu_button = QToolButton(tabs)
        menu_button.setObjectName('settingsMenuButton')
        menu_icon = QPixmap(20, 20)
        menu_icon.fill(Qt.GlobalColor.transparent)
        painter = QPainter(menu_icon)
        for y in (3, 9, 15):
            painter.fillRect(2, y, 16, 3, Qt.GlobalColor.white)
        painter.end()
        menu_button.setIcon(QIcon(menu_icon))
        menu_button.setIconSize(QSize(20, 20))
        menu_button.setToolTip('Settings')
        menu_button.setAccessibleName('Settings')
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        settings_menu = SettingsMenu(menu_button)
        self.start_with_windows = settings_menu.addAction('Start with Windows')
        self.start_with_windows.setCheckable(True)
        try:
            self.start_with_windows.setChecked(windows_startup.startup_enabled())
        except OSError as exc:
            self.start_with_windows.setEnabled(False)
            QMessageBox.warning(self, 'Startup setting', f'Could not read the Windows startup setting: {exc}')
        self.start_with_windows.toggled.connect(self.set_start_with_windows)
        self.start_in_tray = settings_menu.addAction('Start in tray')
        self.start_in_tray.setCheckable(True)
        settings_menu.addSeparator()
        self.section_actions = {}
        for key, label in (('room_opener', 'Room Opener'), ('camera_opener', 'Camera Opener'),
                           ('user_controls', 'User Controls'), ('mic_timer', 'Mic Timer'),
                           ('auto_moderation', 'Auto Moderation'), ('room_administration', 'Room administration')):
            action = settings_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(True)
            self.section_actions[key] = action
        settings_menu.addSeparator()
        settings_menu.addAction('Open settings folder', self.open_settings_folder)
        menu_button.setMenu(settings_menu)
        self.settings_menu_button = menu_button
        return menu_button

    def set_start_with_windows(self, enabled):
        try:
            windows_startup.set_startup(enabled)
        except OSError as exc:
            try:
                actual = windows_startup.startup_enabled()
            except OSError:
                actual = not enabled
                self.start_with_windows.setEnabled(False)
            self.start_with_windows.blockSignals(True)
            self.start_with_windows.setChecked(actual)
            self.start_with_windows.blockSignals(False)
            QMessageBox.warning(self, 'Startup setting', f'Could not change the Windows startup setting: {exc}')

    def open_settings_folder(self):
        try:
            settings.APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(settings.APP_DATA_DIR))):
                raise OSError('Windows could not open the folder.')
        except OSError as exc:
            QMessageBox.warning(self, 'Settings folder', f'Could not open settings folder: {exc}')

