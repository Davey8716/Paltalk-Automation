"""Open the visible room's admin console and invoke named controls."""
import ctypes
from ctypes import wintypes
import json
import sys
import time

from PIL import Image, ImageGrab
from paltalk_automation.camera_opener.backend.camera_automation import _ocr, _uia
from paltalk_automation.status.automation import _prepare_paltalk

CONFIRMATIONS = {
    'clear_queue': ('Clear Mic Queue', 'Clear'),
    'clear_history': ('Clear Chat History?', 'Clear History'),
}

ACTIONS = {
    'clear_queue': 'General Clear Waiting',
    'clear_history': 'General Clear History',
    'close_room': 'General Close Room',
}


def _windows(a, pids):
    result = []
    for w in a.AutomationElement.RootElement.FindAll(a.TreeScope.Children, a.Condition.TrueCondition):
        try:
            if w.Current.ProcessId in pids and not w.Current.IsOffscreen:
                result.append(w)
        except Exception:
            continue  # A transient Paltalk popup may have closed during enumeration.
    return result


def _unique(items, error):
    if len(items) != 1:
        raise RuntimeError(error)
    return items[0]


def _click(user32, x, y, pids):
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.WindowFromPoint(wintypes.POINT(x, y)), ctypes.byref(pid))
    if pid.value not in pids:
        raise RuntimeError('The Paltalk control is obscured. Make the room visible and try again.')
    user32.SetCursorPos(x, y)
    user32.mouse_event(2, 0, 0, 0, 0)
    user32.mouse_event(4, 0, 0, 0, 0)


def _invoke(a, parent, name):
    condition = a.PropertyCondition(a.AutomationElement.NameProperty, name)
    matches = [e for e in parent.FindAll(a.TreeScope.Descendants, condition)
               if not e.Current.IsOffscreen and e.Current.IsEnabled]
    element = _unique(matches, f'Paltalk control {name!r} is unavailable or ambiguous.')
    element.GetCurrentPattern(a.InvokePattern.Pattern).Invoke()


def run_action(action):
    if action not in (*ACTIONS, 'show_console'):
        raise ValueError('Unknown room administration action.')
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    a = _uia()
    main, user32, pids = _prepare_paltalk(a, require_focus=True)
    condition = a.PropertyCondition(a.AutomationElement.NameProperty, 'Menu button')
    buttons = [e for window in _windows(a, pids)
               if window.Current.ClassName == 'qtctrl::WindowContainer'
               for e in window.FindAll(a.TreeScope.Descendants, condition)]
    menu_button = _unique([e for e in buttons if e.Current.AutomationId.endswith('Room_Top_MenuButton')
                           and not e.Current.IsOffscreen and e.Current.IsEnabled],
                          'Open one visible room with its menu button available.')
    consoles = [w for w in _windows(a, pids) if w.Current.ClassName == 'ui::rooms::AdminConsoleWidget']
    if consoles:
        console = _unique(consoles, 'More than one Admin Console is open.')
        names = [e for e in main.FindAll(a.TreeScope.Descendants, a.Condition.TrueCondition)
                 if e.Current.AutomationId.endswith('Room_Top_RoomName') and not e.Current.IsOffscreen]
        name_element = _unique(names, 'Could not identify the visible room name.')
        if not user32.SetForegroundWindow(main.Current.NativeWindowHandle):
            raise RuntimeError('Could not bring the room forward to identify its Admin Console.')
        time.sleep(.2)
        r = name_element.Current.BoundingRectangle
        image = ImageGrab.grab(bbox=(int(r.X), int(r.Y), int(r.X + r.Width), int(r.Y + r.Height)), all_screens=True)
        image = image.resize((image.width * 3, image.height * 3), Image.Resampling.LANCZOS)
        name = ' '.join(line['text'] for line in _ocr(image)).strip().casefold()
        title = console.Current.Name.removeprefix('Admin Console:').strip().casefold()
        if not name or name != title:
            raise RuntimeError('The open Admin Console could not be matched to the visible room.')
        return _run_console_action(a, console, action)
    # Invoking this Qt menu can block UI Automation until the popup closes.
    r = menu_button.Current.BoundingRectangle
    _click(user32, int(r.X + r.Width / 2), int(r.Y + r.Height / 2), pids)
    deadline = time.monotonic() + 5
    popup = None
    while time.monotonic() < deadline:
        candidates = [w for w in _windows(a, pids) if 'Popup' in w.Current.ClassName or w.Current.ClassName == 'QMenu']
        if len(candidates) == 1:
            popup = candidates[0]
            break
        time.sleep(.1)
    if popup is None:
        raise RuntimeError('Could not identify the room menu.')
    r = popup.Current.BoundingRectangle
    if r.Width <= 0 or r.Height <= 0:
        raise RuntimeError('The room menu is not visible.')
    entries = []
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline and not entries:
        time.sleep(.3)  # Qt may expose the popup before it finishes painting.
        img = ImageGrab.grab(bbox=(int(r.X), int(r.Y), int(r.X + r.Width), int(r.Y + r.Height)), all_screens=True)
        entries = [line for line in _ocr(img) if 'show admin console' in line['text'].casefold()]
    entry = _unique(entries, 'Could not read Show Admin Console in the room menu. Keep Paltalk visible and try again.')
    words = entry.get('words', [])
    if not words:
        raise RuntimeError('Could not locate Show Admin Console in the room menu.')
    _click(user32, int(r.X + (words[0]['left'] + words[-1]['right']) / 2),
           int(r.Y + (entry['top'] + entry['bottom']) / 2), pids)
    deadline = time.monotonic() + 5
    console = None
    while time.monotonic() < deadline:
        consoles = [w for w in _windows(a, pids) if w.Current.ClassName == 'ui::rooms::AdminConsoleWidget']
        if len(consoles) == 1:
            console = consoles[0]
            break
        if len(consoles) > 1:
            raise RuntimeError('More than one Admin Console is open.')
        time.sleep(.1)
    if console is None:
        raise RuntimeError('Paltalk did not open the Admin Console.')
    return _run_console_action(a, console, action)


def _run_console_action(a, console, action):
    if action == 'show_console':
        ctypes.windll.user32.SetForegroundWindow(console.Current.NativeWindowHandle)
        return
    _invoke(a, console, ACTIONS[action])
    if action in CONFIRMATIONS:
        dialog_name, confirm_name = CONFIRMATIONS[action]
        deadline = time.monotonic() + 5
        condition = a.PropertyCondition(a.AutomationElement.NameProperty, dialog_name)
        while time.monotonic() < deadline:
            dialogs = [e for e in console.FindAll(a.TreeScope.Descendants, condition)
                       if not e.Current.IsOffscreen]
            if len(dialogs) == 1:
                break
            if len(dialogs) > 1:
                raise RuntimeError(f'Multiple {dialog_name} confirmations are visible.')
            time.sleep(.1)
        else:
            raise RuntimeError(f'Paltalk did not show the {dialog_name} confirmation.')
        _invoke(a, dialogs[0], confirm_name)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if not any(not e.Current.IsOffscreen for e in console.FindAll(a.TreeScope.Descendants, condition)):
                _invoke(a, console, 'Close')
                return
            time.sleep(.1)
        raise RuntimeError(f'Paltalk did not dismiss the {dialog_name} confirmation.')
    if action == 'close_room':
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            confirmation = console.FindAll(a.TreeScope.Descendants, a.PropertyCondition(
                a.AutomationElement.NameProperty, 'YES, Close the room'))
            if any(not e.Current.IsOffscreen and e.Current.IsEnabled for e in confirmation):
                _invoke(a, console, 'YES, Close the room')
                return
            time.sleep(.1)
        raise RuntimeError('Paltalk did not show the close-room confirmation.')


def main():
    try:
        run_action(json.load(sys.stdin)['action'])
        response = {'ok': True}
    except Exception as exc:
        response = {'ok': False, 'error': str(exc) or type(exc).__name__}
    print(json.dumps(response, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    main()
