"""Read the visible Talking Now section using the existing room-list OCR."""

import json
import sys
import ctypes
import time
from ctypes import wintypes

import psutil
from PIL import Image, ImageGrab

from paltalk_automation.camera_opener.backend.camera_automation import _badge_boxes, _ocr, _row_text, _uia, _normal


class MicTimeTracker:
    """Track confirmed speakers by room, counting only observed intervals."""

    def __init__(self):
        self.rooms = {}
        self.room = None
        self.candidate = None
        self.candidate_since = None
        self.last_sample = None
        self.last_report = None

    def pause(self):
        self.room = None
        self.candidate = None
        self.last_sample = None
        self.last_report = None

    def observe(self, room, name, now):
        messages = []
        if room != self.room:
            if self.room is not None:
                previous = self.rooms.get(self.room)
                if previous and previous['name']:
                    messages.append(f"Mic timer: room changed; paused {previous['name']} at approximately {int(previous['elapsed'])} seconds.")
            self.room = room
            self.candidate = None
            self.last_sample = None
            self.last_report = None
        state = self.rooms.setdefault(room, {'name': None, 'elapsed': 0.0})
        key = name.casefold()
        if self.candidate != key:
            self.candidate = key
            self.candidate_since = now
            self.last_sample = None
            return messages
        previous_key = (state['name'] or '').casefold()
        if key != previous_key:
            if state['name']:
                messages.append(f"Mic timer: {state['name']} finished after approximately {int(state['elapsed'])} observed seconds.")
            state['name'] = name or None
            state['elapsed'] = 0.0
            state['announced'] = False
            state['restriction_attempted'] = False
            self.last_report = None
            if name:
                messages.append(f'Mic timer: {name} started talking.')
            self.last_sample = self.candidate_since
        elif self.last_sample is None:
            self.last_sample = self.candidate_since
            if name and state['elapsed']:
                messages.append(f"Mic timer: resumed {state['name']} at approximately {int(state['elapsed'])} seconds.")
        if state['name']:
            state['elapsed'] += now - self.last_sample
            self.last_sample = now
            if self.last_report is None or now - self.last_report >= 15:
                messages.append(f"Mic timer: {state['name']} — approximately {int(state['elapsed'])} seconds on mic.")
                self.last_report = now
        return messages


def talking_now(lines, image=None):
    headings = [i for i, line in enumerate(lines) if _normal(line['text']).startswith('talkingnow')]
    if len(headings) != 1:
        raise ValueError('Talking Now heading is not visible or is ambiguous.')
    start = headings[0] + 1
    end = next((i for i in range(start, len(lines))
                if _normal(lines[i]['text']).startswith(('micqueue', 'oncam', 'chatting', 'members'))), None)
    if end is None:
        raise ValueError('The end of the Talking Now section is not visible.')
    rows = lines[start:end]
    if not rows:
        return ''
    if len(rows) != 1:
        raise ValueError('The Talking Now section could not be read confidently.')
    row = rows[0]
    word_data = row.get('words', [])
    if image is not None and word_data:
        top = max(0, int(row['top']) - 5)
        bottom = min(image.height, int(row['bottom']) + 5)
        boxes = _badge_boxes(image, 0, top, image.width, bottom)
        first_right = word_data[0]['right']
        boundary = min((box[0] for box in boxes if box[0] >= first_right + 1), default=None)
        if boundary is not None:
            value = _row_text(word_data, boundary)
            if not value:
                raise ValueError('The speaker name overlaps a badge and could not be read confidently.')
            return value
    words = [word['text'] for word in word_data]
    while len(words) > 1 and words[-1].isdigit():
        words.pop()
    name = ' '.join(words).strip()
    if not name:
        raise ValueError('The current speaker could not be read confidently.')
    return name


def scan():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    a = _uia()
    pids = {p.info['pid'] for p in psutil.process_iter(['pid', 'name'])
            if (p.info.get('name') or '').lower() == 'paltalk.exe'}
    if not pids:
        raise RuntimeError('Paltalk is not running.')
    lists = []
    try:
        windows = a.AutomationElement.RootElement.FindAll(a.TreeScope.Children, a.Condition.TrueCondition)
    except Exception as exc:
        raise RuntimeError('Could not inspect the desktop for Paltalk windows.') from exc
    condition = a.PropertyCondition(a.AutomationElement.ClassNameProperty,
                                    'ui::rooms::member_list::RoomMemberListWidget')
    failed_windows = 0
    for window in windows:
        try:
            if window.Current.ProcessId not in pids or window.Current.ClassName != 'qtctrl::WindowContainer':
                continue
            for element in window.FindAll(a.TreeScope.Descendants, condition):
                c = element.Current
                if c.IsOffscreen:
                    continue
                rect = c.BoundingRectangle
                if 30 <= rect.Width <= 3000 and 30 <= rect.Height <= 4000:
                    lists.append((element, window.Current.BoundingRectangle))
        except Exception:
            failed_windows += 1
    if len(lists) != 1:
        if not lists and failed_windows:
            raise RuntimeError('Paltalk did not respond to the room scan. Keep the room visible; retrying.')
        raise RuntimeError('Display one room with its member list visible and unobscured.')
    element, window_rect = lists[0]
    r = element.Current.BoundingRectangle
    x, y, width, height = int(r.X), int(r.Y), int(r.Width), int(r.Height)
    # Talking Now can sit above the member-list widget, so include the area
    # above it, bounded by the Paltalk window, as well as the list itself.
    top = max(int(window_rect.Y), y - 220)
    image = ImageGrab.grab(bbox=(x, top, x + width, y + height), all_screens=True)
    lines = _ocr(image)
    try:
        speaker = talking_now(lines, image)
    except ValueError as first_error:
        enlarged = image.resize((image.width * 2, image.height * 2), Image.Resampling.LANCZOS)
        try:
            speaker = talking_now(_ocr(enlarged), enlarged)
        except ValueError:
            preview = ', '.join(repr(line['text'][:60]) for line in lines[:6]) or '(no text)'
            raise ValueError(f'{first_error} OCR saw: {preview}.') from None
    return {'room': list(element.GetRuntimeId()), 'speaker': speaker}


def send_room_message(room_id, message):
    """Send only to the room whose member list was timed, without replacing a draft."""
    if not isinstance(message, str) or not message.strip() or '\n' in message or '\r' in message:
        raise ValueError('Enter a nonempty single-line chat message.')
    a = _uia()
    pids = {p.info['pid'] for p in psutil.process_iter(['pid', 'name'])
            if (p.info.get('name') or '').lower() == 'paltalk.exe'}
    windows = a.AutomationElement.RootElement.FindAll(a.TreeScope.Children, a.Condition.TrueCondition)
    matches = []
    for window in windows:
        if window.Current.ProcessId not in pids or window.Current.ClassName != 'qtctrl::WindowContainer':
            continue
        lists = window.FindAll(a.TreeScope.Descendants, a.PropertyCondition(
            a.AutomationElement.ClassNameProperty, 'ui::rooms::member_list::RoomMemberListWidget'))
        if any(not item.Current.IsOffscreen and list(item.GetRuntimeId()) == list(room_id) for item in lists):
            matches.append(window)
    if len(matches) != 1:
        raise RuntimeError('The timed room is no longer visible; message was not sent.')
    window = matches[0]
    lists = [item for item in window.FindAll(a.TreeScope.Descendants, a.PropertyCondition(
        a.AutomationElement.ClassNameProperty, 'ui::rooms::member_list::RoomMemberListWidget'))
        if not item.Current.IsOffscreen]
    if len(lists) != 1:
        raise RuntimeError('The visible room is ambiguous; message was not sent.')
    edits = window.FindAll(a.TreeScope.Descendants, a.PropertyCondition(
        a.AutomationElement.ControlTypeProperty, a.ControlType.Edit))
    edits = [e for e in edits if e.Current.Name == 'Send message' and not e.Current.IsOffscreen and e.Current.IsEnabled]
    if len(edits) != 1:
        raise RuntimeError('Could not identify the room chat entry; message was not sent.')
    edit = edits[0]
    value = edit.GetCurrentPattern(a.ValuePattern.Pattern)
    if value.Current.IsReadOnly or value.Current.Value:
        raise RuntimeError('The room chat entry is unavailable or contains a draft; message was not sent.')
    # Keyboard events go to the foreground window, even if UI Automation reports
    # that the edit control has focus within an inactive Paltalk window.
    from paltalk_automation.status.automation import _bring_to_foreground
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    def belongs_to_paltalk(hwnd):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value in pids

    if not _bring_to_foreground(user32, kernel32, window.Current.NativeWindowHandle, belongs_to_paltalk):
        raise RuntimeError('Could not bring Paltalk to the foreground; message was not sent.')
    edit.SetFocus()
    if not edit.Current.HasKeyboardFocus:
        raise RuntimeError('Could not focus the room chat entry; message was not sent.')
    value.SetValue(message)
    for _ in range(20):
        if value.Current.Value == message:
            break
        time.sleep(.05)
    if not belongs_to_paltalk(user32.GetForegroundWindow()) or not edit.Current.HasKeyboardFocus or value.Current.Value != message:
        raise RuntimeError('Chat focus or text changed before sending; check the room entry.')
    user32.keybd_event(13, 0, 0, 0)
    user32.keybd_event(13, 0, 2, 0)
    for _ in range(40):
        time.sleep(.05)
        if not value.Current.Value:
            return
    raise RuntimeError('Paltalk did not clear the chat entry after sending; check the room.')


def _member_list_snapshot(room_id):
    """Find the same visible room and read the member list with screen coordinates."""
    a = _uia()
    pids = {p.info['pid'] for p in psutil.process_iter(['pid', 'name'])
            if (p.info.get('name') or '').lower() == 'paltalk.exe'}
    found = []
    for window in a.AutomationElement.RootElement.FindAll(a.TreeScope.Children, a.Condition.TrueCondition):
        if window.Current.ProcessId not in pids or window.Current.ClassName != 'qtctrl::WindowContainer':
            continue
        for element in window.FindAll(a.TreeScope.Descendants, a.PropertyCondition(
                a.AutomationElement.ClassNameProperty, 'ui::rooms::member_list::RoomMemberListWidget')):
            if not element.Current.IsOffscreen:
                found.append((window, element))
    if len(found) != 1 or list(found[0][1].GetRuntimeId()) != list(room_id):
        raise RuntimeError('The timed room is no longer the only visible room.')
    window, element = found[0]
    r, wr = element.Current.BoundingRectangle, window.Current.BoundingRectangle
    x, top = int(r.X), max(int(wr.Y), int(r.Y) - 220)
    image = ImageGrab.grab(bbox=(x, top, int(r.X + r.Width), int(r.Y + r.Height)), all_screens=True)
    return a, pids, x, top, image, _ocr(image)


def _member_row(lines, name, talking_only=False):
    if talking_only:
        start = next((i + 1 for i, line in enumerate(lines) if _normal(line['text']).startswith('talkingnow')), None)
        end = next((i for i, line in enumerate(lines) if _normal(line['text']).startswith('micqueue')), None)
        if start is None or end is None or end <= start:
            raise RuntimeError('Could not identify the Talking Now section.')
        lines = lines[start:end]
    if not talking_only:
        # Prefer the Chatting section: a user may also appear under On Cam.
        start = next((i + 1 for i, line in enumerate(lines) if _normal(line['text']).startswith('chatting')), None)
        if start is not None:
            lines = lines[start:]
    matches = []
    for line in lines:
        words = line.get('words', [])
        for count in range(1, len(words) + 1):
            if _normal(' '.join(w['text'] for w in words[:count])) == _normal(name):
                matches.append((line, words[:count]))
                break
    if len(matches) != 1:
        raise RuntimeError(f'Could not uniquely locate {name} in the visible member list.')
    return matches[0]


def _restriction_action(room_id, name, remove=False, inspect_only=False):
    a, pids, x, top, image, lines = _member_list_snapshot(room_id)
    if not remove and not inspect_only and _normal(talking_now(lines, image)) != _normal(name):
        raise RuntimeError('The speaker changed before the restriction could be applied.')
    line, words = _member_row(lines, name, talking_only=not remove and not inspect_only)
    px = x + (words[0]['left'] + words[-1]['right']) // 2
    py = top + (line['top'] + line['bottom']) // 2
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.WindowFromPoint(wintypes.POINT(px, py)), ctypes.byref(pid))
    if pid.value not in pids:
        raise RuntimeError('The room member list is obscured.')
    user32.SetCursorPos(px, py)
    user32.mouse_event(8, 0, 0, 0, 0)
    user32.mouse_event(16, 0, 0, 0, 0)
    time.sleep(.3)
    menus = [w for w in a.AutomationElement.RootElement.FindAll(a.TreeScope.Children, a.Condition.TrueCondition)
             if w.Current.ProcessId in pids and w.Current.ClassName == 'QMenu' and not w.Current.IsOffscreen]
    if len(menus) != 1:
        raise RuntimeError('Could not identify the Paltalk user menu.')
    rect = menus[0].Current.BoundingRectangle
    menu_image = ImageGrab.grab(bbox=(int(rect.X), int(rect.Y), int(rect.X + rect.Width), int(rect.Y + rect.Height)), all_screens=True)
    expected = 'removerestrictions' if remove else 'restrict'
    # The menu's first row is close to its top edge, where Windows OCR can
    # miss it at native size. Enlarge the whole menu and scale coordinates back.
    enlarged = menu_image.resize((menu_image.width * 2, menu_image.height * 2), Image.Resampling.LANCZOS)
    options = [entry for entry in _ocr(enlarged) if _normal(entry['text']) == expected]
    if len(options) != 1:
        user32.keybd_event(27, 0, 0, 0)
        user32.keybd_event(27, 0, 2, 0)
        raise RuntimeError(f'Could not find {"Remove Restrictions" if remove else "Restrict"} for {name}.')
    if inspect_only:
        user32.keybd_event(27, 0, 0, 0)
        user32.keybd_event(27, 0, 2, 0)
        return
    option = options[0]
    mx = int(rect.X + (option['words'][0]['left'] + option['words'][-1]['right']) / 4)
    my = int(rect.Y + (option['top'] + option['bottom']) / 4)
    user32.GetWindowThreadProcessId(user32.WindowFromPoint(wintypes.POINT(mx, my)), ctypes.byref(pid))
    if pid.value not in pids:
        raise RuntimeError('The Paltalk user menu is obscured.')
    user32.SetCursorPos(mx, my)
    user32.mouse_event(2, 0, 0, 0, 0)
    user32.mouse_event(4, 0, 0, 0, 0)


def temporarily_restrict(room_id, name):
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    _restriction_action(room_id, name)
    time.sleep(5)
    try:
        _restriction_action(room_id, name, remove=True)
        time.sleep(.3)
        _restriction_action(room_id, name, inspect_only=True)
    except Exception as exc:
        raise RuntimeError(f'{name} was restricted, but could not be unrestricted automatically: {exc}. Remove the restriction manually.') from exc


def main():
    try:
        if len(sys.argv) > 1 and sys.argv[1] == 'restrict':
            payload = json.load(sys.stdin)
            temporarily_restrict(payload['room'], payload['speaker'])
            print(json.dumps({'restricted_and_released': True}))
            return
        if len(sys.argv) > 1 and sys.argv[1] == 'send':
            payload = json.load(sys.stdin)
            send_room_message(payload['room'], payload['message'])
            print(json.dumps({'sent': True}))
            return
        print(json.dumps(scan(), ensure_ascii=True))
    except Exception as exc:
        message = str(exc).splitlines()[0].strip() or type(exc).__name__
        print(json.dumps({'error': message}))


if __name__ == '__main__':
    main()
