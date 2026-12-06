"""Open the applications used to sign in to Paltalk."""

import os
from pathlib import Path
import subprocess


PROTON_INBOX_URL = 'https://mail.proton.me/u/8/inbox#category=primary'


def open_login_apps():
    errors = []
    shortcut = Path(os.environ.get('APPDATA', '')) / 'Microsoft/Windows/Start Menu/Programs/Paltalk/Paltalk.lnk'
    try:
        if not shortcut.is_file():
            raise FileNotFoundError('Paltalk shortcut not found in the Start menu.')
        os.startfile(str(shortcut))
    except OSError as exc:
        errors.append(f'Could not open Paltalk: {exc}')
    try:
        candidates = [Path(os.environ.get(key, '')) / 'BraveSoftware/Brave-Browser/Application/brave.exe'
                      for key in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA')]
        brave = next((path for path in candidates if path.is_file()), None)
        if brave is None:
            raise FileNotFoundError('Brave Browser was not found.')
        subprocess.Popen([str(brave), PROTON_INBOX_URL])
    except OSError as exc:
        errors.append(f'Could not open Proton Mail in Brave: {exc}')
    return errors
