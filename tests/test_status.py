import unittest
from unittest.mock import Mock, patch

from paltalk_automation.status.automation import PRESENCE_STATES, _bring_to_foreground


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
        speaker_patch = patch('paltalk_automation.status.tab.SpeakerWorker', lambda: FakeWorker(''))
        speaker_patch.start()
        self.addCleanup(speaker_patch.stop)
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

    def test_clear_status_sends_empty_message_and_clears_input_immediately(self):
        self.tab.status_input.setText('Draft')
        self.tab.clear_status_button.click()
        worker = self.tab.status_worker
        self.assertEqual(self.tab.status_input.text(), '')
        self.assertEqual(worker.message, '')
        self.assertFalse(worker.presence)
        self.assertFalse(self.tab.status_button.isEnabled())
        self.assertFalse(self.tab.clear_status_button.isEnabled())
        worker.result.emit('Done', True)
        worker.finished.emit()
        self.assertEqual(self.tab.status_input.text(), '')
        self.assertTrue(self.tab.clear_status_button.isEnabled())

    def test_clear_failure_reports_tray_error(self):
        self.tab.status_input.setText('Draft')
        errors = []
        self.tab.tray_error.connect(errors.append)
        self.tab.clear_status(from_tray=True)
        worker = self.tab.status_worker
        worker.result.emit('Could not update status', False)
        worker.finished.emit()
        self.assertEqual(self.tab.status_input.text(), '')
        self.assertEqual(errors, ['Could not update status'])

    def test_empty_update_is_still_rejected(self):
        self.tab.update_status()
        self.assertIsNone(self.tab.status_worker)
        self.assertEqual(self.tab.status_result.text(), 'Enter a status message.')

    def test_speaker_failure_from_tray_is_reported(self):
        errors = []
        self.tab.tray_error.connect(errors.append)
        self.tab.toggle_room_speaker(from_tray=True)
        self.assertFalse(self.tab.speaker_button.isEnabled())
        worker = self.tab.status_worker
        worker.result.emit('No room open', False)
        worker.finished.emit()
        self.assertEqual(errors, ['No room open'])
        self.assertTrue(self.tab.speaker_button.isEnabled())

    def test_worker_dispatches_all_presence_states(self):
        self.worker_patch.stop()
        from paltalk_automation.status.tab import StatusWorker
        from paltalk_automation.status.automation import PRESENCE_STATES
        for state in PRESENCE_STATES:
            with self.subTest(state=state), patch('paltalk_automation.status.tab.run_status_helper') as setter:
                worker = StatusWorker(state, presence=True)
                result = []
                worker.result.connect(lambda text, ok: result.append(ok))
                worker.run()
                setter.assert_called_once_with(state, True)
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
                from paltalk_automation.mic_timer.ui_tabs.mic_timer_tab import MicTimerTab
                self.mic_timer_tab = MicTimerTab()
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
        menu = window.tray_menu
        from PySide6.QtWidgets import QWidgetAction
        sections = {}
        current_section = None
        for action in menu.actions():
            if isinstance(action, QWidgetAction):
                current_section = action.defaultWidget().text()
                sections[current_section] = []
            elif current_section and action.text() and action.text() != 'Quit':
                sections[current_section].append(action.text())
        self.assertEqual(list(sections), [
            'Room Opener', 'Camera Opener', 'User Controls', 'Mic Timer',
            'Room administration', 'Settings',
        ])
        self.assertEqual(sections['Room Opener'], ['Open rooms', 'Open rooms when Paltalk starts'])
        self.assertEqual(sections['Camera Opener'], [
            'Start camera monitoring', 'Start cameras when Paltalk starts', 'Portrait adjustment',
        ])
        self.assertEqual(sections['User Controls'], [
            *PRESENCE_STATES, 'Clear status', 'Mute / unmute current room', 'Block adverts',
        ])
        self.assertEqual(sections['Mic Timer'], ['Start mic timer', 'Start timed posting'])
        self.assertEqual(sections['Room administration'], [
            'Show Admin Console', 'Clear mic queue', 'Clear chat history', 'Close room',
        ])
        self.assertEqual(sections['Settings'], ['Start with Windows', 'Start in tray'])
        self.assertEqual([action.text() for action in window.tray_sections['mic_timer'][1:]],
                         ['Start mic timer', 'Start timed posting'])
        self.assertEqual([action.text() for action in window.tray_sections['room_administration'][1:]],
                         ['Show Admin Console', 'Clear mic queue', 'Clear chat history', 'Close room'])
        actions = {action.text(): action for action in menu.actions()}
        camera = actions['Start camera monitoring']
        window.camera_worker = object()
        window.camera_start.setEnabled(False)
        window.camera_stop.setEnabled(True)
        self.assertEqual(camera.text(), 'Stop camera monitoring')
        self.assertTrue(camera.isEnabled())
        window.camera_stop.setEnabled(False)
        self.assertEqual(camera.text(), 'Stop camera monitoring')
        self.assertFalse(camera.isEnabled())
        window.camera_worker = None
        window.camera_start.setEnabled(True)
        self.assertEqual(camera.text(), 'Start camera monitoring')
        self.assertTrue(camera.isEnabled())
        with patch('paltalk_automation.ui_tabs.tray_ui.RoomAdminWorker') as admin_worker:
            actions['Clear mic queue'].trigger()
            admin_worker.assert_called_once_with('clear_queue', 'Clear mic queue')
            self.assertFalse(actions['Close room'].isEnabled())
            window.room_admin_finished()
            self.assertTrue(actions['Close room'].isEnabled())
        posting = actions['Start timed posting']
        self.assertFalse(posting.isEnabled())
        self.assertFalse(window.mic_timer_tab.post_timer.isActive())
        window.mic_timer_tab.post_message.setText('Hello')
        self.assertTrue(posting.isEnabled())
        posting.trigger()
        self.assertTrue(window.mic_timer_tab.post_timer.isActive())
        self.assertEqual(posting.text(), 'Stop timed posting')
        posting.trigger()
        self.assertFalse(window.mic_timer_tab.post_timer.isActive())
        self.assertEqual(posting.text(), 'Start timed posting')
        mic = actions['Start mic timer']
        with patch('paltalk_automation.mic_timer.ui_tabs.mic_timer_tab.MicTimerWorker') as worker_class:
            mic.trigger()
            self.assertEqual(mic.text(), 'Stop mic timer')
            mic.trigger()
            worker_class.return_value.requestInterruption.assert_called_once()
            self.assertFalse(mic.isEnabled())
            window.mic_timer_tab.mic_timer_finished()
            menu.aboutToShow.emit()
            self.assertTrue(mic.isEnabled())
            self.assertEqual(mic.text(), 'Start mic timer')
        actions['Mute / unmute current room'].trigger()
        worker = self.tab.status_worker
        self.assertIsNotNone(worker)
        self.assertFalse(actions['Mute / unmute current room'].isEnabled())
        worker.result.emit('Speaker toggled', True)
        worker.finished.emit()
        self.assertTrue(actions['Mute / unmute current room'].isEnabled())
        actions['Clear status'].trigger()
        worker = self.tab.status_worker
        self.assertEqual(worker.message, '')
        self.assertFalse(actions['Clear status'].isEnabled())
        worker.result.emit('Done', True)
        worker.finished.emit()
        self.assertTrue(actions['Clear status'].isEnabled())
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

    def test_tray_menu_keeps_controls_open_and_dismisses_normally(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from paltalk_automation.ui_tabs.tray_ui import TrayMenu

        menu = TrayMenu()
        self.addCleanup(menu.close)
        action = menu.addAction('Toggle')
        action.setCheckable(True)
        action.setProperty('keepTrayOpen', True)
        menu.popup(QPoint(100, 100))
        self.app.processEvents()
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
        self.assertTrue(action.isChecked())
        self.assertTrue(menu.isVisible())
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
        self.assertFalse(action.isChecked())
        self.assertTrue(menu.isVisible())
        menu.setActiveAction(action)
        QTest.keyClick(menu, Qt.Key.Key_Space)
        self.assertTrue(action.isChecked())
        self.assertTrue(menu.isVisible())
        QTest.keyClick(menu, Qt.Key.Key_Escape)
        self.assertFalse(menu.isVisible())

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
             patch('paltalk_automation.status.automation._prepare_paltalk', return_value=(main, MagicMock(), {42})), \
             patch('paltalk_automation.status.automation.psutil.process_iter',
                   return_value=[SimpleNamespace(info={'pid': 42, 'name': 'Paltalk.exe'})]):
            for state, suffix in PRESENCE_STATES.items():
                set_presence(state)
                self.assertEqual(popup.FindFirst.call_args.args[1], 'MyUserFull_Status_Action' + suffix)
            self.assertEqual(action.GetCurrentPattern.return_value.Invoke.call_count, 4)


class PreparePaltalkTests(unittest.TestCase):
    def test_toggle_speaker_selects_visible_room_button(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import toggle_room_speaker
        a, main, hidden, visible = MagicMock(), MagicMock(), MagicMock(), MagicMock()
        main.Current = SimpleNamespace(ProcessId=42, ClassName='qtctrl::WindowContainer', Name='Paltalk', IsOffscreen=False)
        a.AutomationElement.RootElement.FindAll.return_value = [main]
        hidden.Current = SimpleNamespace(AutomationId='Room_Top_AudioButton.hidden', IsOffscreen=True, IsEnabled=True)
        visible.Current = SimpleNamespace(AutomationId='Room_Top_AudioButton.visible', IsOffscreen=False, IsEnabled=True)
        main.FindAll.return_value = [hidden, visible]
        process = SimpleNamespace(info={'pid': 42, 'name': 'Paltalk.exe'})
        with patch('paltalk_automation.status.automation.import_module', side_effect=lambda name: a if name == 'System.Windows.Automation' else MagicMock()), \
             patch('paltalk_automation.status.automation.psutil.process_iter', return_value=[process]), \
             patch('paltalk_automation.status.automation._reopen_paltalk') as reopen, \
             patch('paltalk_automation.status.automation.time.sleep'), \
             patch('paltalk_automation.status.automation.restore_paltalk') as restore:
            toggle_room_speaker()
            restore.assert_not_called()
            visible.GetCurrentPattern.return_value.Invoke.assert_called_once()
            hidden.GetCurrentPattern.assert_not_called()
            main.FindAll.return_value = [hidden]
            with self.assertRaisesRegex(RuntimeError, 'Open a room'):
                toggle_room_speaker()
            main.Current.IsOffscreen = True
            with self.assertRaisesRegex(RuntimeError, 'did not reopen'):
                toggle_room_speaker()
            reopen.assert_called_once()
            restore.assert_not_called()

    def test_tray_hidden_speaker_reopens_and_minimizes_before_invoking(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import toggle_room_speaker
        a, main, button, user32 = MagicMock(), MagicMock(), MagicMock(), MagicMock()
        main.Current = SimpleNamespace(ProcessId=42, ClassName='qtctrl::WindowContainer', Name='Paltalk', IsOffscreen=False)
        button.Current = SimpleNamespace(AutomationId='Room_Top_AudioButton.x', IsOffscreen=False, IsEnabled=True)
        a.AutomationElement.RootElement.FindAll.side_effect = [[], [main], [main]]
        main.FindAll.return_value = [button]
        user32.PostMessageW.return_value = True
        user32.IsIconic.return_value = True
        process = SimpleNamespace(info={'pid': 42, 'name': 'Paltalk.exe'})
        with patch('paltalk_automation.status.automation.import_module', side_effect=lambda name: a if name == 'System.Windows.Automation' else MagicMock()), \
             patch('paltalk_automation.status.automation.psutil.process_iter', return_value=[process]), \
             patch('paltalk_automation.status.automation._reopen_paltalk') as reopen, \
             patch('paltalk_automation.status.automation._paltalk_main_window', return_value=123), \
             patch('paltalk_automation.status.automation.ctypes.WinDLL', return_value=user32), \
             patch('paltalk_automation.status.automation.time.sleep'):
            toggle_room_speaker()
        reopen.assert_called_once()
        user32.PostMessageW.assert_called_once_with(123, 0x0112, 0xF020, 0)
        button.GetCurrentPattern.return_value.Invoke.assert_called_once()

    def test_empty_status_reaches_automation_and_multiline_is_rejected(self):
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import set_status
        with patch('paltalk_automation.status.automation.import_module', return_value=MagicMock()), \
             patch('paltalk_automation.status.automation._prepare_paltalk', side_effect=RuntimeError('prepared')):
            with self.assertRaisesRegex(RuntimeError, 'prepared'):
                set_status('')
        with self.assertRaisesRegex(ValueError, 'single-line'):
            set_status('one\ntwo')

    def test_waits_for_recreated_window_and_delayed_status_button_without_focus(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import _prepare_paltalk
        user32, a = MagicMock(), MagicMock()
        user32.IsWindowVisible.return_value = False
        window = MagicMock()
        window.Current = SimpleNamespace(ProcessId=42, NativeWindowHandle=456,
                                         ClassName='qtctrl::WindowContainer', IsOffscreen=False)
        button = MagicMock()
        button.Current = SimpleNamespace(IsOffscreen=False, IsEnabled=True)
        window.FindFirst.side_effect = [None, button]
        a.AutomationElement.RootElement.FindAll.return_value = [window]
        process = SimpleNamespace(info={'pid': 42, 'name': 'Paltalk.exe'})
        with patch('paltalk_automation.status.automation.psutil.process_iter', return_value=[process]), \
             patch('paltalk_automation.status.automation.ctypes.WinDLL', return_value=user32), \
             patch('paltalk_automation.status.automation._paltalk_main_window', side_effect=[123, 123, 456, 456]), \
             patch('paltalk_automation.status.automation.restore_paltalk'), \
             patch('paltalk_automation.status.automation._find_status_button', side_effect=[None, button]) as find_button, \
             patch('paltalk_automation.status.automation._bring_to_foreground') as focus, \
             patch('paltalk_automation.status.automation.time.sleep'):
            found, _, _ = _prepare_paltalk(a)
        self.assertIs(found, window)
        self.assertEqual(find_button.call_count, 2)
        focus.assert_not_called()

    def test_both_status_operations_stop_when_preparation_fails(self):
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import set_presence, set_status
        for operation, value in ((set_presence, 'Online'), (set_status, 'hello')):
            with self.subTest(operation=operation.__name__), \
                 patch('paltalk_automation.status.automation.import_module', return_value=MagicMock()), \
                 patch('paltalk_automation.status.automation._prepare_paltalk', side_effect=RuntimeError('restore failed')), \
                 self.assertRaisesRegex(RuntimeError, 'restore failed'):
                operation(value)

    def test_visible_minimized_and_recreated_windows(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import _prepare_paltalk

        for visible, minimized, expected_handle in ((True, False, 123), (True, True, 456), (False, False, 456)):
            with self.subTest(visible=visible, minimized=minimized):
                user32 = MagicMock()
                user32.IsWindowVisible.return_value = visible
                user32.IsIconic.return_value = minimized
                a = MagicMock()
                window = MagicMock()
                window.Current = SimpleNamespace(ProcessId=42, NativeWindowHandle=expected_handle,
                                                 ClassName='qtctrl::WindowContainer', IsOffscreen=False)
                window.FindFirst.return_value.Current = SimpleNamespace(IsOffscreen=False, IsEnabled=True)
                a.AutomationElement.RootElement.FindAll.return_value = [window]
                process = SimpleNamespace(info={'pid': 42, 'name': 'Paltalk.exe'})
                with patch('paltalk_automation.status.automation.psutil.process_iter', return_value=[process]), \
                     patch('paltalk_automation.status.automation.ctypes.WinDLL', return_value=user32), \
                     patch('paltalk_automation.status.automation._paltalk_main_window', side_effect=[123, expected_handle, expected_handle]), \
                     patch('paltalk_automation.status.automation.restore_paltalk') as restore, \
                     patch('paltalk_automation.status.automation._find_status_button', return_value=window.FindFirst.return_value), \
                     patch('paltalk_automation.status.automation._bring_to_foreground', return_value=True) as focus:
                    found, _, pids = _prepare_paltalk(a, require_focus=True)
                self.assertIs(found, window)
                self.assertEqual(pids, {42})
                self.assertEqual(restore.call_count, int(not visible or minimized))
                self.assertEqual(focus.call_args.args[2], expected_handle)

    def test_missing_window_reopens_and_failed_focus_stops(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import PaltalkWindowNotFound, _prepare_paltalk
        process = SimpleNamespace(info={'pid': 42, 'name': 'Paltalk.exe'})
        user32 = MagicMock()
        a = MagicMock()
        window = MagicMock()
        window.Current = SimpleNamespace(ProcessId=42, NativeWindowHandle=456,
                                         ClassName='qtctrl::WindowContainer', IsOffscreen=False)
        window.FindFirst.return_value.Current = SimpleNamespace(IsOffscreen=False, IsEnabled=True)
        a.AutomationElement.RootElement.FindAll.return_value = [window]
        with patch('paltalk_automation.status.automation.psutil.process_iter', return_value=[process]), \
             patch('paltalk_automation.status.automation.ctypes.WinDLL', return_value=user32), \
             patch('paltalk_automation.status.automation._paltalk_main_window',
                   side_effect=[PaltalkWindowNotFound('missing'), 456, 456]), \
             patch('paltalk_automation.status.automation.restore_paltalk') as restore, \
             patch('paltalk_automation.status.automation._find_status_button', return_value=window.FindFirst.return_value), \
             patch('paltalk_automation.status.automation._bring_to_foreground', return_value=False), \
             self.assertRaisesRegex(RuntimeError, 'foreground'):
            _prepare_paltalk(a, require_focus=True)
        restore.assert_called_once()

    def test_stopped_client_is_not_started(self):
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import _prepare_paltalk
        with patch('paltalk_automation.status.automation.psutil.process_iter', return_value=[]), \
             patch('paltalk_automation.status.automation.restore_paltalk') as restore, \
             self.assertRaisesRegex(RuntimeError, 'not running'):
            _prepare_paltalk(MagicMock())
        restore.assert_not_called()

    def test_restore_failure_is_reported_without_focus(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import _prepare_paltalk
        user32 = MagicMock()
        user32.IsWindowVisible.return_value = False
        process = SimpleNamespace(info={'pid': 42, 'name': 'Paltalk.exe'})
        with patch('paltalk_automation.status.automation.psutil.process_iter', return_value=[process]), \
             patch('paltalk_automation.status.automation.ctypes.WinDLL', return_value=user32), \
             patch('paltalk_automation.status.automation._paltalk_main_window', return_value=123), \
             patch('paltalk_automation.status.automation.restore_paltalk', side_effect=RuntimeError('restore failed')), \
             patch('paltalk_automation.status.automation._bring_to_foreground') as focus, \
             self.assertRaisesRegex(RuntimeError, 'restore failed'):
            _prepare_paltalk(MagicMock())
        focus.assert_not_called()

class StatusHelperTests(unittest.TestCase):
    def test_timeout_reports_failure(self):
        import subprocess
        from paltalk_automation.status.tab import run_status_helper
        with patch('paltalk_automation.status.tab.subprocess.run', side_effect=subprocess.TimeoutExpired('helper', 1)):
            with self.assertRaisesRegex(RuntimeError, 'did not respond in time'):
                run_status_helper('Online', True, timeout=1)

    def test_invalid_response_and_helper_errors_are_reported(self):
        from types import SimpleNamespace
        from paltalk_automation.status.tab import run_status_helper
        for output, expected in (('not json', 'valid response'), ('{"ok":false,"error":"not ready"}', 'not ready')):
            with self.subTest(output=output), \
                 patch('paltalk_automation.status.tab.subprocess.run', return_value=SimpleNamespace(stdout=output, returncode=0)), \
                 self.assertRaisesRegex(RuntimeError, expected):
                run_status_helper('Online', True)

    def test_status_button_search_is_limited_to_left_panel_children(self):
        from unittest.mock import MagicMock
        from paltalk_automation.status.automation import _find_status_button
        a = MagicMock()
        nodes = [MagicMock() for _ in range(7)]
        for parent, child in zip(nodes, nodes[1:]):
            parent.FindFirst.return_value = child
        self.assertIs(_find_status_button(a, nodes[0]), nodes[-1])
        for node in nodes[:-1]:
            self.assertEqual(node.FindFirst.call_args.args[0], a.TreeScope.Children)
