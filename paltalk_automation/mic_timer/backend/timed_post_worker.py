"""Send one scheduled message without blocking the user interface."""

import json
import subprocess

from PySide6.QtCore import QThread, Signal

from paltalk_automation.helper_process import PROJECT_ROOT, helper_command


class TimedPostWorker(QThread):
    result = Signal(str)

    def __init__(self, message):
        super().__init__()
        self.chat_message = message

    def run(self):
        try:
            result = subprocess.run(
                helper_command('mic_timer', 'send_visible'), cwd=str(PROJECT_ROOT),
                input=json.dumps({'message': self.chat_message}).encode('utf-8'),
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            data = json.loads(result.stdout.decode('utf-8'))
            if not data.get('sent'):
                raise RuntimeError(data.get('error', 'Paltalk chat helper failed.'))
            self.result.emit('Message posted. Waiting for the next interval.')
        except (OSError, ValueError, UnicodeError, RuntimeError, subprocess.TimeoutExpired) as exc:
            self.result.emit(f'Could not post message: {exc}')
