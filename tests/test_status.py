import unittest
from unittest.mock import Mock, patch

from paltalk_automation.status.automation import _bring_to_foreground


class ForegroundTests(unittest.TestCase):
    @patch('paltalk_automation.status.automation.time.sleep')
    def test_attaches_to_foreground_thread_and_detaches_after_activation(self, sleep):
        user32 = Mock()
        kernel32 = Mock()
        kernel32.GetCurrentThreadId.return_value = 11
        user32.GetForegroundWindow.side_effect = [100, 100, 200]
        user32.GetWindowThreadProcessId.return_value = 22
        user32.AttachThreadInput.return_value = True
        self.assertTrue(_bring_to_foreground(user32, kernel32, 200, lambda hwnd: hwnd == 200))
        self.assertEqual(user32.AttachThreadInput.call_args_list[0].args, (11, 22, True))
        self.assertEqual(user32.AttachThreadInput.call_args_list[1].args, (11, 22, False))

    @patch('paltalk_automation.status.automation.time.sleep')
    def test_detaches_when_activation_fails(self, sleep):
        user32 = Mock()
        kernel32 = Mock()
        kernel32.GetCurrentThreadId.return_value = 11
        user32.GetForegroundWindow.return_value = 100
        user32.GetWindowThreadProcessId.return_value = 22
        user32.AttachThreadInput.return_value = True
        self.assertFalse(_bring_to_foreground(user32, kernel32, 200, lambda hwnd: False))
        user32.AttachThreadInput.assert_any_call(11, 22, False)

    def test_already_foreground_needs_no_activation(self):
        user32 = Mock()
        user32.GetForegroundWindow.return_value = 200
        self.assertTrue(_bring_to_foreground(user32, Mock(), 200, lambda hwnd: hwnd == 200))
        user32.SetForegroundWindow.assert_not_called()
