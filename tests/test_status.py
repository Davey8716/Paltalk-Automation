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

class PresenceUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtCore import QObject, Signal
        from paltalk_automation.status.tab import StatusTab

        class FakeWorker(QObject):
            result = Signal(str, bool)
            finished = Signal()

            def __init__(self, message, presence=False):
                super().__init__()
                self.message = message
                self.presence = presence

            def start(self):
                pass

        self.worker_patch = patch('paltalk_automation.status.tab.StatusWorker', FakeWorker)
        self.worker_patch.start()
        self.addCleanup(self.worker_patch.stop)
        self.tab = StatusTab()
        self.addCleanup(self.tab.close)

    def test_radio_controls_remain_clickable_and_queue_latest_choice(self):
        tab = self.tab
        self.assertFalse(any(button.isChecked() for button in tab.presence_buttons.values()))
        tab.presence_buttons['Online'].click()
        worker = tab.status_worker
        self.assertEqual(worker.message, 'Online')
        self.assertTrue(worker.presence)
        self.assertFalse(any(button.isChecked() for button in tab.presence_buttons.values()))
        self.assertTrue(all(button.isEnabled() for button in tab.presence_buttons.values()))
        tab.presence_buttons['Away'].click()
        self.assertIs(tab.status_worker, worker)
        worker.result.emit('Done', True)
        worker.finished.emit()
        self.assertEqual(tab.current_presence, 'Online')
        self.assertEqual([s for s, b in tab.presence_buttons.items() if b.isChecked()], ['Online'])
        self.assertTrue(all(button.isEnabled() for button in tab.presence_buttons.values()))
        queued = tab.status_worker
        self.assertEqual(queued.message, 'Away')
        queued.result.emit('Done', True)
        queued.finished.emit()
        self.assertTrue(tab.presence_buttons['Away'].isChecked())

    def test_failure_restores_selection_and_notifies_tray(self):
        tab = self.tab
        tab.current_presence = 'Away'
        tab._sync_presence()
        errors = []
        tab.tray_error.connect(errors.append)
        tab.update_presence('Invisible', from_tray=True)
        worker = tab.status_worker
        worker.result.emit('Could not update status', False)
        worker.finished.emit()
        self.assertEqual(tab.current_presence, 'Away')
        self.assertTrue(tab.presence_buttons['Away'].isChecked())
        self.assertFalse(tab.presence_buttons['Invisible'].isChecked())
        self.assertEqual(errors, ['Could not update status'])

    def test_worker_dispatches_all_presence_states(self):
        self.worker_patch.stop()
        from paltalk_automation.status.tab import StatusWorker
        from paltalk_automation.status.automation import PRESENCE_STATES
        for state in PRESENCE_STATES:
            with self.subTest(state=state), patch('paltalk_automation.status.tab.set_presence') as setter:
                worker = StatusWorker(state, presence=True)
                result = []
                worker.result.connect(lambda text, ok: result.append(ok))
                worker.run()
                setter.assert_called_once_with(state)
                self.assertEqual(result, [True])

    def test_tray_actions_sync_and_switch(self):
        from PySide6.QtWidgets import QWidget, QPushButton, QCheckBox, QSystemTrayIcon
        from paltalk_automation.ui_tabs.tray_ui import TrayUi

        class Window(TrayUi, QWidget):
            def __init__(self, status_tab):
                super().__init__()
                self.status_tab = status_tab
                self.start_button = QPushButton('Start')
                self.camera_start = QPushButton('Start')
                self.camera_stop = QPushButton('Stop')
                self.camera_stop.setEnabled(False)
                self.start_with_windows = QCheckBox()
                self.start_in_tray = QCheckBox()
                self.advert_blocker_tab = type('Adverts', (), {'advert_toggle': QCheckBox()})()
                self.auto_open_button = QCheckBox()
                self.camera_auto = QCheckBox()
                self.camera_portrait_adjustment = QCheckBox()

        window = Window(self.tab)
        self.addCleanup(window.close)
        with patch.object(QSystemTrayIcon, 'isSystemTrayAvailable', return_value=True):
            window.setup_tray()
        menu = window.tray_icon.contextMenu()
        actions = {action.text(): action for action in menu.actions()}
        actions['Away'].trigger()
        self.assertTrue(actions['Online'].isEnabled())
        worker = self.tab.status_worker
        worker.result.emit('Done', True)
        worker.finished.emit()
        self.assertTrue(actions['Away'].isChecked())
        self.assertTrue(actions['Online'].isEnabled())
        actions['Online'].trigger()
        self.assertTrue(actions['Away'].isChecked())
        self.assertFalse(actions['Online'].isChecked())
        worker = self.tab.status_worker
        worker.result.emit('Done', True)
        worker.finished.emit()
        self.assertTrue(actions['Online'].isChecked())
        self.assertFalse(actions['Away'].isChecked())
        self.assertTrue(self.tab.presence_buttons['Online'].isChecked())
        window.tray_icon.hide()

    def test_automation_invokes_each_named_paltalk_action(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import PRESENCE_STATES, set_presence
        a = MagicMock()
        a.PropertyCondition.side_effect = lambda prop, value: value
        main = MagicMock()
        main.Current = SimpleNamespace(ProcessId=42, IsOffscreen=False,
                                       ClassName='qtctrl::WindowContainer', Name='Paltalk')
        popup = MagicMock()
        popup.Current = SimpleNamespace(ProcessId=42, IsOffscreen=False,
                                        ClassName='ui::widgets::MyStatusWidget')
        action = MagicMock()
        action.Current = SimpleNamespace(IsOffscreen=False, IsEnabled=True)
        popup.FindFirst.return_value = action
        a.AutomationElement.RootElement.FindAll.return_value = [main, popup]
        with patch('paltalk_automation.status.automation.import_module',
                   side_effect=lambda name: a if name == 'System.Windows.Automation' else MagicMock()), \
             patch('paltalk_automation.status.automation.psutil.process_iter',
                   return_value=[SimpleNamespace(info={'pid': 42, 'name': 'Paltalk.exe'})]):
            for state, suffix in PRESENCE_STATES.items():
                set_presence(state)
                self.assertEqual(popup.FindFirst.call_args.args[1], 'MyUserFull_Status_Action' + suffix)
            self.assertEqual(action.GetCurrentPattern.return_value.Invoke.call_count, 4)
