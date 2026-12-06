import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QTabWidget, QVBoxLayout, QWidget
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from paltalk_automation import settings
from paltalk_automation.main_window import MainWindow
from paltalk_automation.paltalk_startup_coordinator import PaltalkStartupCoordinator
from paltalk_automation.ui_tabs.settings_menu_ui import SettingsMenuUi


class SectionVisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_hiding_stops_work_and_hides_matching_controls(self):
        tabs = QTabWidget()
        keys = ['room_opener', 'camera_opener', 'user_controls', 'mic_timer', 'auto_moderation']
        pages = {key: QWidget() for key in keys}
        for key, page in pages.items():
            tabs.addTab(page, key)
        tray = {key: [Mock()] for key in [*keys, 'room_administration']}
        window = SimpleNamespace(section_visibility={key: True for key in tray}, section_pages=pages,
            tabs=tabs, tray_sections=tray, worker=object(), stop=Mock(), stop_cameras=Mock(),
            advert_blocker_tab=Mock(), mic_timer_tab=Mock(), admin_actions_tab=Mock(), log=Mock())
        window.apply_tray_section_visibility = lambda key: MainWindow.apply_tray_section_visibility(window, key)
        with patch.object(settings, 'save_app_state') as save:
            for key in tray:
                MainWindow.set_section_visible(window, key, False)
                tray[key][0].setVisible.assert_called_with(False)
                if key in pages:
                    self.assertFalse(tabs.isTabVisible(tabs.indexOf(pages[key])))
            self.assertFalse(any(tabs.isTabVisible(i) for i in range(tabs.count())))
            window.stop.assert_called_once()
            window.stop_cameras.assert_called_once()
            window.advert_blocker_tab.set_advert_overlay_enabled.assert_called_with(False, save=False)
            window.mic_timer_tab.stop_mic_timer.assert_called_once()
            window.mic_timer_tab.stop_timed_posting.assert_called_once()
            window.admin_actions_tab.stop_chat_reader.assert_called_once()
            MainWindow.set_section_visible(window, 'camera_opener', True)
            self.assertTrue(tabs.isTabVisible(tabs.indexOf(pages['camera_opener'])))
            tray['camera_opener'][0].setVisible.assert_called_with(True)
            self.assertTrue(save.call_args.kwargs['section_visibility']['camera_opener'])

    def test_visibility_persists_with_other_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            with patch.object(settings, 'APP_DATA_DIR', path), patch.object(settings, 'APP_STATE_PATH', path / 'app_state.json'):
                settings.save_app_state(start_in_tray=True)
                settings.save_app_state(section_visibility={'mic_timer': False})
                self.assertEqual(settings.load_app_state(), {
                    'start_in_tray': True, 'section_visibility': {'mic_timer': False}})

    def test_settings_button_remains_visible_with_all_tabs_hidden(self):
        class Window(SettingsMenuUi, QWidget):
            pass
        window = Window()
        tabs = QTabWidget(window)
        tabs.addTab(QWidget(), 'Room Opener')
        with patch('paltalk_automation.ui_tabs.settings_menu_ui.windows_startup.startup_enabled', return_value=False):
            button = window.create_settings_menu(tabs)
        layout = QVBoxLayout(window)
        layout.addWidget(button)
        layout.addWidget(tabs)
        tabs.setTabVisible(0, False)
        window.show()
        tabs.show()
        self.app.processEvents()
        self.assertTrue(button.isVisible())
        self.assertGreater(button.width(), 0)
        self.assertGreater(button.height(), 0)
        self.assertTrue(button.geometry().intersects(window.rect()))
        labels = [action.text() for action in button.menu().actions()]
        for label in ('Room Opener', 'Camera Opener', 'User Controls', 'Mic Timer',
                      'Auto Moderation', 'Room administration'):
            self.assertIn(label, labels)
        window.close()

    def test_hidden_sections_do_not_autostart(self):
        window = Mock()
        window._quitting = False
        window.paltalk_was_running = False
        window.camera_auto_handled = False
        window.camera_worker = None
        window.section_visibility = {'camera_opener': False, 'room_opener': False}
        with patch('paltalk_automation.paltalk_startup_coordinator.QTimer'):
            coordinator = PaltalkStartupCoordinator(window)
            coordinator.process_received(True)
            window.start_cameras.assert_not_called()
            window.room_paltalk_running.assert_not_called()
            self.assertTrue(window.camera_auto_handled)
            self.assertTrue(window.auto_open_handled_for_session)

    def test_settings_toggles_keep_menu_open(self):
        class Window(SettingsMenuUi, QWidget):
            pass
        window = Window()
        tabs = QTabWidget(window)
        with patch('paltalk_automation.ui_tabs.settings_menu_ui.windows_startup.startup_enabled', return_value=False):
            button = window.create_settings_menu(tabs)
        menu = button.menu()
        menu.popup(QPoint(100, 100))
        self.app.processEvents()
        first = window.section_actions['room_opener']
        second = window.section_actions['mic_timer']
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(first).center())
        self.assertFalse(first.isChecked())
        self.assertTrue(menu.isVisible())
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(second).center())
        self.assertFalse(second.isChecked())
        self.assertTrue(menu.isVisible())
        menu.setActiveAction(first)
        QTest.keyClick(menu, Qt.Key.Key_Space)
        self.assertTrue(first.isChecked())
        self.assertTrue(menu.isVisible())
        QTest.keyClick(menu, Qt.Key.Key_Escape)
        self.assertFalse(menu.isVisible())
        window.close()

    def test_settings_button_opens_menu_that_stays_open_after_toggle(self):
        class Window(SettingsMenuUi, QWidget):
            pass
        window = Window()
        tabs = QTabWidget(window)
        with patch('paltalk_automation.ui_tabs.settings_menu_ui.windows_startup.startup_enabled', return_value=False):
            button = window.create_settings_menu(tabs)
        layout = QVBoxLayout(window)
        layout.addWidget(button)
        layout.addWidget(tabs)
        window.show()
        self.app.processEvents()
        menu = button.menu()
        action = window.section_actions['camera_opener']
        result = []
        def click_toggle():
            QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
            result.append((menu.isVisible(), action.isChecked()))
            menu.hide()
        QTimer.singleShot(20, click_toggle)
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        QTest.qWait(50)
        self.assertEqual(result, [(True, False)])
        window.close()


if __name__ == '__main__':
    unittest.main()
