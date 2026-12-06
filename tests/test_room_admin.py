import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from paltalk_automation.admin_actions.backend.admin_console_helper import _invoke, _unique
from paltalk_automation.ui_tabs.tray_ui import RoomAdminWorker


def test_unique_rejects_ambiguous_targets():
    with pytest.raises(RuntimeError, match='ambiguous'):
        _unique([1, 2], 'ambiguous')


def test_invoke_requires_one_enabled_visible_control():
    a = SimpleNamespace(PropertyCondition=lambda *args: args, TreeScope=SimpleNamespace(Descendants=1),
                        AutomationElement=SimpleNamespace(NameProperty=1), InvokePattern=SimpleNamespace(Pattern=2))
    control = MagicMock()
    control.Current.IsOffscreen = False
    control.Current.IsEnabled = True
    parent = MagicMock()
    parent.FindAll.return_value = [control]
    _invoke(a, parent, 'General Clear History')
    control.GetCurrentPattern.return_value.Invoke.assert_called_once()
    parent.FindAll.return_value = [control, control]
    with pytest.raises(RuntimeError, match='ambiguous'):
        _invoke(a, parent, 'General Clear History')


def test_worker_dispatches_and_reports_errors():
    worker = RoomAdminWorker('close_room', 'Close room')
    results = []
    worker.result.connect(lambda text, success: results.append((text, success)))
    with patch('paltalk_automation.ui_tabs.tray_ui.subprocess.run') as run:
        run.return_value = SimpleNamespace(returncode=0, stdout=json.dumps({'ok': False, 'error': 'not available'}))
        worker.run()
        assert json.loads(run.call_args.kwargs['input']) == {'action': 'close_room'}
    assert results == [('Close room: not available', False)]

@pytest.mark.parametrize(('action', 'dialog_name', 'button'), [
    ('clear_queue', 'Clear Mic Queue', 'Clear'),
    ('clear_history', 'Clear Chat History?', 'Clear History'),
])
def test_clear_actions_confirm_matching_dialog(action, dialog_name, button):
    from paltalk_automation.admin_actions.backend.admin_console_helper import _run_console_action
    a = SimpleNamespace(PropertyCondition=lambda prop, name: name,
                        AutomationElement=SimpleNamespace(NameProperty=1),
                        TreeScope=SimpleNamespace(Descendants=1))
    dialog = MagicMock()
    dialog.Current.IsOffscreen = False
    console = MagicMock()
    console.FindAll.side_effect = [[dialog], []]
    with patch('paltalk_automation.admin_actions.backend.admin_console_helper._invoke') as invoke:
        _run_console_action(a, console, action)
    assert invoke.call_args_list[1].args == (a, dialog, button)
    assert invoke.call_args_list[2].args == (a, console, 'Close')
    assert console.FindAll.call_args_list[0].args[1] == dialog_name


def test_clear_missing_confirmation_never_reports_success():
    from paltalk_automation.admin_actions.backend.admin_console_helper import _run_console_action
    a = SimpleNamespace(PropertyCondition=lambda prop, name: name,
                        AutomationElement=SimpleNamespace(NameProperty=1),
                        TreeScope=SimpleNamespace(Descendants=1))
    console = MagicMock()
    console.FindAll.return_value = []
    with patch('paltalk_automation.admin_actions.backend.admin_console_helper._invoke') as invoke, \
         patch('paltalk_automation.admin_actions.backend.admin_console_helper.time.monotonic', side_effect=[0, 6]):
        with pytest.raises(RuntimeError, match='did not show'):
            _run_console_action(a, console, 'clear_queue')
    assert invoke.call_count == 1
