import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

from paltalk_automation.mic_timer.backend.timed_post_worker import TimedPostWorker
from paltalk_automation.mic_timer.ui_tabs.mic_timer_tab import MicTimerTab


class TimedPostingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tab = MicTimerTab()

    def tearDown(self):
        self.tab.post_timer.stop()
        self.tab.close()

    def test_start_stop_and_interval_changes_are_independent(self):
        self.tab.start_timed_posting()
        self.assertFalse(self.tab.post_timer.isActive())
        self.tab.post_message.setText('Hello room')
        self.tab.start_timed_posting()
        self.assertTrue(self.tab.post_timer.isActive())
        self.assertEqual(self.tab.post_timer.interval(), 30000)
        self.assertIsNone(self.tab.mic_timer_worker)
        self.tab.post_interval.setCurrentIndex(1)
        self.assertEqual(self.tab.post_timer.interval(), 60000)
        self.tab.stop_timed_posting()
        self.assertFalse(self.tab.post_timer.isActive())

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


if __name__ == '__main__':
    unittest.main()
