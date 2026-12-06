from unittest.mock import patch

from paltalk_automation.login_launcher import PROTON_INBOX_URL, open_login_apps


def test_opens_paltalk_and_proton():
    with patch('pathlib.Path.is_file', return_value=True), \
         patch('paltalk_automation.login_launcher.os.startfile', create=True) as launch, \
         patch('paltalk_automation.login_launcher.subprocess.Popen') as browser:
        assert open_login_apps() == []
        assert launch.call_count == 1
        assert browser.call_args.args[0][1] == PROTON_INBOX_URL


def test_still_opens_proton_when_paltalk_shortcut_missing():
    with patch('pathlib.Path.is_file', side_effect=[False, True]), \
         patch('paltalk_automation.login_launcher.subprocess.Popen') as browser:
        errors = open_login_apps()
        assert len(errors) == 1
        assert 'Paltalk' in errors[0]
        assert browser.call_args.args[0][1] == PROTON_INBOX_URL
