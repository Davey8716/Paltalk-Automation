import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

from paltalk_automation.mic_timer.backend.timed_post_worker import TimedPostWorker
from paltalk_automation.mic_timer.ui_tabs.mic_timer_tab import MicTimerTab
from paltalk_automation import settings


class TimedPostingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        for name, value in (('APP_DATA_DIR', folder), ('TIMER_STATE_PATH', folder / 'timer_state.json')):
            patcher = patch.object(settings, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.tab = MicTimerTab()

    def tearDown(self):
        self.tab.post_timer.stop()
        self.tab.close()

    def test_start_stop_and_interval_changes_are_independent(self):
        self.assertFalse(self.tab.post_start.isEnabled())
        self.tab.post_message.setText('   ')
        self.assertFalse(self.tab.post_start.isEnabled())
        self.tab.start_timed_posting()
        self.assertFalse(self.tab.post_timer.isActive())
        self.tab.post_message.setText('Hello room')
        self.assertTrue(self.tab.post_start.isEnabled())
        self.tab.start_timed_posting()
        self.assertTrue(self.tab.post_timer.isActive())
        self.assertEqual(self.tab.post_timer.interval(), 30000)
        self.assertIsNone(self.tab.mic_timer_worker)
        self.tab.post_interval.setCurrentIndex(1)
        self.assertEqual(self.tab.post_timer.interval(), 60000)
        self.tab.stop_timed_posting()
        self.assertFalse(self.tab.post_timer.isActive())
        self.tab.post_message.clearEditText()
        self.assertFalse(self.tab.post_start.isEnabled())

    @patch('paltalk_automation.mic_timer.backend.timed_post_worker.subprocess.run')
    def test_worker_posts_current_message_and_reports_helper_failure(self, run):
        run.return_value = SimpleNamespace(stdout=json.dumps({'error': 'draft exists'}).encode())
        worker = TimedPostWorker('Hello room')
        results = []
        worker.result.connect(results.append)
        worker.run()
        self.assertIn('draft exists', results[0])
        self.assertEqual(json.loads(run.call_args.kwargs['input']), {'message': 'Hello room'})
        self.assertEqual(run.call_args.args[0][-1], 'send_visible')

    def test_empty_changed_message_skips_interval(self):
        self.tab.post_message.setText('   ')
        self.tab.post_timed_message()
        self.assertIsNone(self.tab.timed_post_worker)
        self.assertIn('skipped', self.tab.post_status.text())

    def test_stop_keeps_focus_in_posting_controls(self):
        self.tab.show()
        self.tab.post_message.setText('Hello room')
        self.tab.start_timed_posting()
        self.tab.post_stop.setFocus()
        self.app.processEvents()
        self.tab.stop_timed_posting()
        self.assertTrue(self.tab.post_start.hasFocus())

    def test_start_keeps_focus_in_posting_controls(self):
        self.tab.show()
        self.tab.post_message.setText('Hello room')
        self.tab.post_start.setFocus()
        self.app.processEvents()
        self.tab.start_timed_posting()
        self.assertTrue(self.tab.post_stop.hasFocus())

    def test_intervals_are_saved_and_restored_without_starting(self):
        self.tab.mic_time.setCurrentIndex(3)
        self.tab.post_interval.setCurrentIndex(2)
        self.tab.mic_restrict.setChecked(True)
        self.tab.post_message.setText('not saved')
        other = MicTimerTab()
        self.assertEqual(other.mic_time.currentData(), 180)
        self.assertEqual(other.post_interval.currentData(), 120)
        self.assertTrue(other.mic_restrict.isChecked())
        self.assertEqual(other.post_message.text(), '')
        self.assertFalse(other.post_timer.isActive())
        self.assertIsNone(other.mic_timer_worker)
        other.close()

    def test_invalid_state_uses_defaults_and_reports_bad_json(self):
        settings.TIMER_STATE_PATH.write_text('{"mic_time": 999, "post_interval": true, "mic_restrict": "true"}', encoding='utf-8')
        tab = MicTimerTab()
        self.assertEqual(tab.mic_time.currentData(), 30)
        self.assertEqual(tab.post_interval.currentData(), 30)
        self.assertFalse(tab.mic_restrict.isChecked())
        tab.close()
        settings.TIMER_STATE_PATH.write_text('{', encoding='utf-8')
        tab = MicTimerTab()
        self.assertIn('Could not load', tab.mic_timer_status.text())
        tab.close()

    def test_separate_saved_messages_survive_restart_and_deletion(self):
        self.tab.mic_message.setText('Mic message')
        self.assertFalse(self.tab.mic_message_delete.isEnabled())
        self.tab.mic_message_save.click()
        self.assertTrue(self.tab.mic_message_delete.isEnabled())
        self.tab.post_message.setText('Posting message')
        self.tab.post_message_save.click()
        self.tab.post_message_save.click()
        self.tab.mic_time.setCurrentIndex(1)
        other = MicTimerTab()
        self.assertEqual(other.mic_message.messages(), ['Mic message'])
        self.assertEqual(other.post_message.messages(), ['Posting message'])
        other.post_message.setText('Posting message')
        self.assertTrue(other.post_message_delete.isEnabled())
        other.post_message_delete.click()
        self.assertFalse(other.post_message_delete.isEnabled())
        again = MicTimerTab()
        self.assertEqual(again.mic_message.messages(), ['Mic message'])
        self.assertEqual(again.post_message.messages(), [])
        other.close()
        again.close()

    def test_last_selected_messages_are_restored_independently(self):
        for dropdown, entries in ((self.tab.mic_message, ['Mic one', 'Mic two']),
                                  (self.tab.post_message, ['Post one', 'Post two'])):
            for message in entries:
                dropdown.setText(message)
                dropdown.save_current_message()
            dropdown.setCurrentIndex(0)
            dropdown.activated.emit(0)
        other = MicTimerTab()
        self.assertEqual(other.mic_message.text(), 'Mic one')
        self.assertEqual(other.post_message.text(), 'Post one')
        self.assertTrue(other.post_start.isEnabled())
        self.assertFalse(other.post_timer.isActive())
        other.close()

    def test_old_state_uses_first_available_message(self):
        settings.TIMER_STATE_PATH.write_text(json.dumps({'mic_messages': ['Mic'], 'post_messages': ['Post']}), encoding='utf-8')
        tab = MicTimerTab()
        self.assertEqual(tab.mic_message.text(), 'Mic')
        self.assertEqual(tab.post_message.text(), 'Post')
        tab.close()

    def test_message_buttons_ignore_empty_and_unsaved_text(self):
        self.assertFalse(self.tab.mic_message_save.isEnabled())
        self.assertFalse(self.tab.post_message_save.isEnabled())
        self.tab.mic_message.setText('  ')
        self.assertFalse(self.tab.mic_message_save.isEnabled())
        self.tab.mic_message_save.click()
        self.assertEqual(self.tab.mic_message.messages(), [])
        self.tab.mic_message.setText('unsaved')
        self.assertTrue(self.tab.mic_message_save.isEnabled())
        self.assertFalse(self.tab.mic_message_delete.isEnabled())
        self.tab.mic_message_save.click()
        self.assertFalse(self.tab.mic_message_save.isEnabled())
        self.tab.post_message.setText('new post')
        self.assertTrue(self.tab.post_message_save.isEnabled())
        self.tab.post_message.setText('')
        self.assertFalse(self.tab.post_message_save.isEnabled())


if __name__ == '__main__':
    unittest.main()
