import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication, QPushButton

from paltalk_automation.admin_actions.ui_tabs.admin_actions_tab import AdminActionsTab
from paltalk_automation.mic_timer.ui_tabs.mic_timer_tab import MicTimerTab


class LogClearControlsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    @patch('paltalk_automation.settings.load_timer_state', return_value={})
    def test_mic_clear_tracks_all_room_logs(self, _load):
        tab = MicTimerTab()
        self.assertFalse(tab.mic_timer_clear.isEnabled())
        tab.mic_timer_logs[1].appendPlainText('activity')
        self.assertTrue(tab.mic_timer_clear.isEnabled())
        tab.mic_timer_clear.click()
        self.assertFalse(tab.mic_timer_clear.isEnabled())
        tab.close()

    @patch('paltalk_automation.settings.load_admin_phrases', return_value=[])
    def test_admin_clear_buttons_track_their_own_logs(self, _load):
        tab = AdminActionsTab()
        buttons = {button.text(): button for button in tab.findChildren(QPushButton)}
        for text, log in (('Clear log', tab.admin_chat_log), ('Clear matches', tab.admin_match_log)):
            button = buttons[text]
            self.assertFalse(button.isEnabled())
            log.appendPlainText('activity')
            self.assertTrue(button.isEnabled())
            button.click()
            self.assertFalse(button.isEnabled())
        tab.close()
