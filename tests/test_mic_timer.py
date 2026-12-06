import unittest
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch
from PIL import Image, ImageDraw

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from paltalk_automation.mic_timer.backend.mic_timer import MicTimeTracker, talking_now, temporarily_restrict
from paltalk_automation.mic_timer.backend.mic_timer_worker import MicTimerWorker
from paltalk_automation.mic_timer.ui_tabs.mic_timer_tab import MicTimerTab
from PySide6.QtWidgets import QApplication, QPlainTextEdit
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QLabel
from paltalk_automation.styles import APP_STYLE


def line(text):
    return {'text': text, 'words': [{'text': word} for word in text.split()]}


class TalkingNowTests(unittest.TestCase):
    def test_badge_and_its_ocr_text_are_excluded(self):
        image = Image.new('RGB', (200, 80), 'white')
        ImageDraw.Draw(image).rectangle((90, 25, 105, 40), fill=(0, 190, 50))
        row = {'text': 'xneilsterx 52 O', 'top': 26, 'bottom': 39, 'words': [
            {'text': 'xneilsterx', 'left': 20, 'right': 80},
            {'text': '52', 'left': 94, 'right': 104},
            {'text': 'O', 'left': 130, 'right': 139},
        ]}
        self.assertEqual(talking_now([line('Talking Now'), row, line('Mic Queue')], image), 'xneilsterx')

    def test_ambiguous_word_overlapping_badge_is_rejected(self):
        image = Image.new('RGB', (200, 80), 'white')
        ImageDraw.Draw(image).rectangle((90, 25, 105, 40), fill=(0, 190, 50))
        row = {'text': 'name 52', 'top': 26, 'bottom': 39, 'words': [
            {'text': 'name', 'left': 20, 'right': 80},
            {'text': '52', 'left': 88, 'right': 104},
        ]}
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            talking_now([line('Talking Now'), row, line('Mic Queue')], image)

    def test_reads_speaker_and_ignores_numeric_badge(self):
        self.assertEqual(talking_now([line('Talking Now'), line('peruvianito 34'), line('Mic Queue 2')]), 'peruvianito')

    def test_empty_section(self):
        self.assertEqual(talking_now([line('Talking Now'), line('Mic Queue 2')]), '')

    def test_missing_boundary_or_ambiguous_rows_are_unavailable(self):
        for lines in ([line('Talking Now'), line('person')],
                      [line('Talking Now'), line('one'), line('two'), line('Mic Queue')]):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                talking_now(lines)


class MicTimeTrackerTests(unittest.TestCase):
    def test_timer_starts_when_speaker_is_confirmed(self):
        tracker = MicTimeTracker()
        tracker.observe((1,), 'Alice', 0)
        messages = tracker.observe((1,), 'Alice', 5)
        self.assertEqual(tracker.rooms[(1,)]['elapsed'], 0)
        self.assertTrue(any('0 seconds on mic' in message for message in messages))
        tracker.observe((1,), 'Alice', 12)
        self.assertEqual(tracker.rooms[(1,)]['elapsed'], 7)

    def test_progress_messages_are_at_least_15_seconds_apart(self):
        tracker = MicTimeTracker()
        tracker.observe((1,), 'oliver57', 0)
        first = tracker.observe((1,), 'oliver57', 5)
        self.assertTrue(any('on mic' in message for message in first))
        self.assertFalse(any('on mic' in message for message in tracker.observe((1,), 'oliver57', 10)))
        self.assertFalse(any('on mic' in message for message in tracker.observe((1,), 'oliver57', 19)))
        self.assertTrue(any('on mic' in message for message in tracker.observe((1,), 'oliver57', 20)))

    def test_room_switch_resumes_observed_time_without_counting_time_away(self):
        tracker = MicTimeTracker()
        tracker.observe((1,), 'oliver57', 0)
        tracker.observe((1,), 'oliver57', 5)
        tracker.observe((1,), 'oliver57', 10)
        tracker.observe((2,), 'andrew', 20)
        tracker.observe((2,), 'andrew', 25)
        tracker.observe((1,), 'oliver57', 100)
        messages = tracker.observe((1,), 'oliver57', 105)
        self.assertTrue(any('resumed oliver57' in message for message in messages))
        self.assertEqual(tracker.rooms[(1,)]['elapsed'], 5)

    def test_different_speaker_on_return_starts_fresh(self):
        tracker = MicTimeTracker()
        tracker.observe((1,), 'oliver57', 0)
        tracker.observe((1,), 'oliver57', 5)
        tracker.observe((2,), 'andrew', 10)
        tracker.observe((1,), 'someone else', 20)
        messages = tracker.observe((1,), 'someone else', 25)
        self.assertTrue(any('oliver57 finished' in message for message in messages))
        self.assertEqual(tracker.rooms[(1,)]['elapsed'], 0)

    def test_unreadable_interval_is_not_counted(self):
        tracker = MicTimeTracker()
        tracker.observe((1,), 'oliver57', 0)
        tracker.observe((1,), 'oliver57', 5)
        tracker.observe((1,), 'oliver57', 10)
        tracker.pause()
        tracker.observe((1,), 'oliver57', 100)
        tracker.observe((1,), 'oliver57', 105)
        self.assertEqual(tracker.rooms[(1,)]['elapsed'], 5)
        tracker.observe((1,), 'oliver57', 110)
        self.assertEqual(tracker.rooms[(1,)]['elapsed'], 10)


class RestrictionSequenceTests(unittest.TestCase):
    def test_restriction_and_release_are_the_only_menu_actions(self):
        with patch('paltalk_automation.mic_timer.backend.mic_timer._restriction_action') as action, \
             patch('paltalk_automation.mic_timer.backend.mic_timer.time.sleep') as sleep:
            temporarily_restrict((1,), 'Alice')
        self.assertEqual(action.call_args_list, [call((1,), 'Alice'), call((1,), 'Alice', remove=True)])
        sleep.assert_called_once_with(5)

    def test_failed_release_reports_manual_removal(self):
        with patch('paltalk_automation.mic_timer.backend.mic_timer._restriction_action',
                   side_effect=[None, RuntimeError('room unavailable')]), \
             patch('paltalk_automation.mic_timer.backend.mic_timer.time.sleep'):
            with self.assertRaisesRegex(RuntimeError, 'Remove the restriction manually'):
                temporarily_restrict((1,), 'Alice')


class MicTimerRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = SimpleNamespace(mic_timer_rooms={},
                                      mic_timer_logs=[QPlainTextEdit() for _ in range(3)],
                                      mic_timer_status=MagicMock())
        self.worker = MicTimerWorker()
        self.worker.room_message.connect(lambda room, message: MicTimerTab.log_mic_timer_room(self.window, room, message))
        self.statuses = []
        self.worker.message.connect(self.statuses.append)

    def test_room_section_stays_beneath_status_in_full_page_layout(self):
        tab = MicTimerTab()
        tab.setStyleSheet(APP_STYLE)
        for index in range(2):
            tab.layout().insertWidget(index, QLabel('Startup status'), alignment=Qt.AlignmentFlag.AlignRight)
        tab.show()
        for height in (550, 850):
            tab.resize(1000, height)
            self.app.processEvents()
            room_label = next(label for label in tab.findChildren(QLabel) if label.text() == 'Room 1')
            label_y = room_label.mapTo(tab, QPoint()).y()
            log_y = tab.mic_timer_logs[0].mapTo(tab, QPoint()).y()
            status_bottom = tab.mic_timer_status.mapTo(tab, QPoint()).y() + tab.mic_timer_status.height()
            self.assertGreaterEqual(label_y, status_bottom)
            self.assertLessEqual(label_y - status_bottom, 10)
            self.assertGreaterEqual(log_y, label_y + room_label.height())
            self.assertLessEqual(log_y - (label_y + room_label.height()), 6)
        tab.close()

    def scan(self, room, speaker, now):
        self.worker.handle_scan({'room': [room], 'speaker': speaker}, now)

    def test_confirmed_speakers_are_routed_to_separate_room_logs(self):
        self.scan(1, 'oliver57', 0)
        self.assertIn('Waiting to confirm', self.statuses[-1])
        self.assertEqual(self.window.mic_timer_logs[0].toPlainText(), '')
        self.scan(1, 'oliver57', 5)
        self.assertIn('oliver57 started', self.window.mic_timer_logs[0].toPlainText())
        self.assertIn('Monitoring:', self.statuses[-1])
        self.scan(1, 'oliver57', 8)
        self.scan(2, 'andrew', 10)
        self.scan(2, 'andrew', 15)
        self.assertIn('paused oliver57', self.window.mic_timer_logs[0].toPlainText())
        self.assertIn('andrew started', self.window.mic_timer_logs[1].toPlainText())
        self.scan(1, 'oliver57', 20)
        self.scan(1, 'oliver57', 25)
        self.assertIn('resumed oliver57', self.window.mic_timer_logs[0].toPlainText())

    def test_announcement_fires_once_per_confirmed_speaker_and_room(self):
        worker = MicTimerWorker('Time is up', 10)
        worker.send_announcement = MagicMock()
        def scan(room, name, now):
            worker.handle_scan({'room': [room], 'speaker': name}, now)
        scan(1, 'Alice', 0)
        scan(1, 'Alice', 5)
        worker.send_announcement.assert_not_called()
        scan(1, 'Alice', 11)
        worker.send_announcement.assert_not_called()
        scan(1, 'Alice', 20)
        worker.send_announcement.assert_called_once_with((1,), 'Time is up')
        scan(1, 'Bob', 21)
        scan(1, 'Bob', 32)
        scan(1, 'Bob', 42)
        self.assertEqual(worker.send_announcement.call_count, 2)
        scan(2, 'Bob', 43)
        scan(2, 'Bob', 54)
        scan(2, 'Bob', 64)
        self.assertEqual(worker.send_announcement.call_count, 3)

    def test_announcement_settings_can_change_during_monitoring(self):
        worker = MicTimerWorker('', 30)
        worker.send_announcement = MagicMock()
        worker.handle_scan({'room': [1], 'speaker': 'Alice'}, 0)
        worker.handle_scan({'room': [1], 'speaker': 'Alice'}, 5)
        worker.set_announcement('  Please finish up  ', 10)
        worker.handle_scan({'room': [1], 'speaker': 'Alice'}, 15)
        worker.send_announcement.assert_called_once_with((1,), 'Please finish up')

    @patch('paltalk_automation.settings.save_timer_state')
    @patch('paltalk_automation.settings.load_timer_state', return_value={})
    def test_controls_stay_editable_and_update_running_worker(self, _load, _save):
        tab = MicTimerTab()
        tab.mic_timer_worker = MagicMock()
        tab.mic_message.setText('Please finish up')
        tab.mic_time.setCurrentIndex(1)
        self.assertTrue(tab.mic_message.isEnabled())
        self.assertTrue(tab.mic_time.isEnabled())
        tab.mic_timer_worker.set_announcement.assert_called_with('Please finish up', 60, False)
        tab.mic_timer_worker = None
        tab.close()

    def test_optional_restriction_fires_once_per_speaker_without_chat_message(self):
        worker = MicTimerWorker('', 10, True)
        worker.restrict_speaker = MagicMock()
        for now in (0, 5, 10, 20):
            worker.handle_scan({'room': [1], 'speaker': 'Alice'}, now)
        worker.restrict_speaker.assert_called_once_with((1,), 'Alice')
        worker.handle_scan({'room': [1], 'speaker': 'Bob'}, 21)
        worker.handle_scan({'room': [1], 'speaker': 'Bob'}, 32)
        worker.handle_scan({'room': [1], 'speaker': 'Bob'}, 42)
        self.assertEqual(worker.restrict_speaker.call_count, 2)

    def test_failed_announcement_is_logged_and_not_retried(self):
        worker = MicTimerWorker('Time is up', 5)
        worker.send_announcement = MagicMock(side_effect=RuntimeError('draft exists'))
        messages = []
        worker.room_message.connect(lambda room, message: messages.append(message))
        worker.handle_scan({'room': [1], 'speaker': 'Alice'}, 0)
        worker.handle_scan({'room': [1], 'speaker': 'Alice'}, 5)
        worker.handle_scan({'room': [1], 'speaker': 'Alice'}, 10)
        worker.send_announcement.assert_called_once()
        self.assertTrue(any('draft exists' in message for message in messages))

    def test_scan_error_and_empty_room_are_reported(self):
        with self.assertRaisesRegex(RuntimeError, 'OCR failed'):
            self.worker.handle_scan({'error': 'OCR failed'}, 0)
        self.worker.report_scan_error('OCR failed')
        self.assertIn('OCR failed', self.statuses[-1])
        self.scan(1, '', 1)
        self.scan(1, '', 2)
        self.assertIn('no one is on mic', self.statuses[-1])

    def test_fourth_room_shows_notice(self):
        for room in range(4):
            MicTimerTab.log_mic_timer_room(self.window, (room,), 'speaker')
        self.window.mic_timer_status.setText.assert_called_once()

    def test_progress_updates_replace_the_previous_count(self):
        self.scan(1, 'oliver57', 0)
        self.scan(1, 'oliver57', 5)
        self.scan(1, 'oliver57', 20)
        lines = self.window.mic_timer_logs[0].toPlainText().splitlines()
        self.assertEqual(lines[-1], 'oliver57 — 15 seconds on mic.')
        self.assertEqual(sum('seconds on mic.' in line for line in lines), 1)


if __name__ == '__main__':
    unittest.main()
