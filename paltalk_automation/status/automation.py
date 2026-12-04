"""Update Paltalk's custom status through Windows UI Automation."""
import ctypes
import os
import time
from ctypes import wintypes
from importlib import import_module
from pathlib import Path

import psutil
from paltalk_automation.room_opener.backend.automation import (
    PaltalkWindowNotFound, _paltalk_main_window, _reopen_paltalk, restore_paltalk,
)

PRESENCE_STATES = {
    'Online': 'Online',
    'Away': 'Away',
    'Do Not Disturb': 'Do-Not-Disturb',
    'Invisible': 'Invisible',
}


def _find_status_button(a, main):
    """Follow the left-panel controls without traversing the room/browser tree."""
    current = main
    for class_name in ('ui::MainWidget', 'qtctrl::AnimatedStackedWidget', 'QWidget',
                       'ui::LeftPanelWidget', 'ui::widgets::MyUserWidget'):
        current = current.FindFirst(a.TreeScope.Children, a.PropertyCondition(
            a.AutomationElement.ClassNameProperty, class_name))
        if current is None:
            return None
    return current.FindFirst(a.TreeScope.Children, a.PropertyCondition(
        a.AutomationElement.NameProperty, 'MyUserFull_Status_StatusButton'))


def toggle_room_speaker():
    """Toggle the speaker in the currently displayed Paltalk room."""
    clr = import_module('clr')
    root = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Microsoft.NET' / 'assembly' / 'GAC_MSIL'
    for name in ('UIAutomationClient', 'UIAutomationTypes'):
        paths = sorted((root / name).glob(f'*/{name}.dll'))
        clr.AddReference(str(paths[-1]) if paths else name)
    a = import_module('System.Windows.Automation')
    pids = {p.info['pid'] for p in psutil.process_iter(['pid', 'name'])
            if (p.info.get('name') or '').lower() == 'paltalk.exe'}
    if not pids:
        raise RuntimeError('Paltalk is not running.')
    def matching_windows():
        windows = a.AutomationElement.RootElement.FindAll(a.TreeScope.Children, a.Condition.TrueCondition)
        return [window for window in windows
                if window.Current.ProcessId in pids
                and window.Current.ClassName == 'qtctrl::WindowContainer'
                and window.Current.Name == 'Paltalk'
                and not window.Current.IsOffscreen]

    matches = matching_windows()
    if not matches:
        _reopen_paltalk()
        for _ in range(50):
            time.sleep(0.1)
            matches = matching_windows()
            if len(matches) == 1:
                break
        if len(matches) != 1:
            raise RuntimeError('Paltalk did not reopen. Open it and try again.')
        user32 = ctypes.WinDLL('user32', use_last_error=True)
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.IsIconic.argtypes = [wintypes.HWND]
        hwnd = _paltalk_main_window(user32)
        if not user32.PostMessageW(hwnd, 0x0112, 0xF020, 0):  # WM_SYSCOMMAND, SC_MINIMIZE
            raise RuntimeError('Paltalk reopened but could not be minimized.')
        for _ in range(30):
            if user32.IsIconic(hwnd):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError('Paltalk reopened but did not minimize in time.')
        matches = matching_windows()
    if len(matches) != 1:
        raise RuntimeError('Paltalk is unavailable. Open or minimize Paltalk normally, then try again.')
    main = matches[0]
    buttons = main.FindAll(a.TreeScope.Descendants, a.PropertyCondition(
        a.AutomationElement.NameProperty, 'Toggle Speaker'))
    button = next((item for item in buttons
                   if 'Room_Top_AudioButton.' in item.Current.AutomationId
                   and not item.Current.IsOffscreen and item.Current.IsEnabled), None)
    if button is None:
        raise RuntimeError('Open a room in Paltalk and make sure its speaker control is visible.')
    button.GetCurrentPattern(a.InvokePattern.Pattern).Invoke()


def set_presence(state):
    """Invoke one of Paltalk's named presence actions."""
    if state not in PRESENCE_STATES:
        raise ValueError('Unknown presence state.')
    clr = import_module('clr')
    root = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Microsoft.NET' / 'assembly' / 'GAC_MSIL'
    for name in ('UIAutomationClient', 'UIAutomationTypes'):
        paths = sorted((root / name).glob(f'*/{name}.dll'))
        clr.AddReference(str(paths[-1]) if paths else name)
    a = import_module('System.Windows.Automation')
    main, user32, pids = _prepare_paltalk(a)
    desktop = a.AutomationElement.RootElement

    def windows():
        return [w for w in desktop.FindAll(a.TreeScope.Children, a.Condition.TrueCondition)
                if w.Current.ProcessId in pids and not w.Current.IsOffscreen]

    def popup_window():
        return next((w for w in windows() if w.Current.ClassName == 'ui::widgets::MyStatusWidget'), None)

    popup = popup_window()
    if popup is None:
        button = _find_status_button(a, main)
        if button is None or button.Current.IsOffscreen or not button.Current.IsEnabled:
            raise RuntimeError('Paltalk status button is not visible or available.')
        button.GetCurrentPattern(a.InvokePattern.Pattern).Invoke()
        for _ in range(20):
            time.sleep(0.1)
            popup = popup_window()
            if popup is not None:
                break
    if popup is None:
        raise RuntimeError('Paltalk did not open the status menu.')
    action = popup.FindFirst(a.TreeScope.Descendants, a.PropertyCondition(
        a.AutomationElement.NameProperty, 'MyUserFull_Status_Action' + PRESENCE_STATES[state]))
    if action is None or action.Current.IsOffscreen or not action.Current.IsEnabled:
        raise RuntimeError(f'Paltalk {state} option is not available.')
    action.GetCurrentPattern(a.InvokePattern.Pattern).Invoke()


def _bring_to_foreground(user32, kernel32, hwnd, belongs_to_paltalk):
    """Activate Paltalk even when the request originates in a worker thread."""
    if belongs_to_paltalk(user32.GetForegroundWindow()):
        return True
    foreground = user32.GetForegroundWindow()
    foreground_thread = user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
    current_thread = kernel32.GetCurrentThreadId()
    attached = False
    try:
        if foreground_thread and foreground_thread != current_thread:
            attached = bool(user32.AttachThreadInput(current_thread, foreground_thread, True))
        user32.SetForegroundWindow(hwnd)
        for _ in range(10):
            if belongs_to_paltalk(user32.GetForegroundWindow()):
                return True
            time.sleep(0.05)
        return False
    finally:
        if attached:
            user32.AttachThreadInput(current_thread, foreground_thread, False)


def _prepare_paltalk(a, require_focus=False):
    """Restore the running client and wait for its current status controls."""
    def process_ids():
        return {p.info['pid'] for p in psutil.process_iter(['pid', 'name'])
                if (p.info.get('name') or '').lower() == 'paltalk.exe'}

    if not process_ids():
        raise RuntimeError('Paltalk is not running.')
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    try:
        hwnd = _paltalk_main_window(user32)
    except PaltalkWindowNotFound:
        restore_paltalk()
        hwnd = _paltalk_main_window(user32)
    else:
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            restore_paltalk()
            hwnd = _paltalk_main_window(user32)

    pids = process_ids()
    if not pids:
        raise RuntimeError('Paltalk closed before its status could be changed.')

    def belongs_to_paltalk(window):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return pid.value in pids

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            hwnd = _paltalk_main_window(user32)
        except PaltalkWindowNotFound:
            time.sleep(0.1)
            continue
        windows = a.AutomationElement.RootElement.FindAll(a.TreeScope.Children, a.Condition.TrueCondition)
        main = next((w for w in windows if w.Current.ProcessId in pids
                     and w.Current.NativeWindowHandle == hwnd
                     and w.Current.ClassName == 'qtctrl::WindowContainer'
                     and not w.Current.IsOffscreen), None)
        if main is not None:
            button = _find_status_button(a, main)
            if button is not None and not button.Current.IsOffscreen and button.Current.IsEnabled:
                if require_focus and not _bring_to_foreground(user32, kernel32, hwnd, belongs_to_paltalk):
                    raise RuntimeError('Could not bring Paltalk to the foreground to edit the status message. Select Paltalk and try again.')
                return main, user32, pids
        time.sleep(0.1)
    raise RuntimeError('Paltalk did not expose its status button after being restored.')


def set_status(message):
    if '\n' in message or '\r' in message:
        raise ValueError('Enter a single-line status message.')
    clr = import_module('clr')
    root = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Microsoft.NET' / 'assembly' / 'GAC_MSIL'
    for name in ('UIAutomationClient', 'UIAutomationTypes'):
        paths = sorted((root / name).glob(f'*/{name}.dll'))
        clr.AddReference(str(paths[-1]) if paths else name)
    a = import_module('System.Windows.Automation')
    main, user32, pids = _prepare_paltalk(a, require_focus=True)
    desktop = a.AutomationElement.RootElement

    def windows():
        return [w for w in desktop.FindAll(a.TreeScope.Children, a.Condition.TrueCondition)
                if w.Current.ProcessId in pids]

    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
    user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t]

    def belongs_to_paltalk(hwnd):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value in pids

    popup = next((w for w in windows() if w.Current.ClassName == 'ui::widgets::MyStatusWidget'
                  and not w.Current.IsOffscreen), None)
    if popup is None:
        button = _find_status_button(a, main)
        if button is None or button.Current.IsOffscreen:
            raise RuntimeError('Paltalk status button is not visible.')
        button.GetCurrentPattern(a.InvokePattern.Pattern).Invoke()
        for _ in range(20):
            time.sleep(0.1)
            popup = next((w for w in windows() if w.Current.ClassName == 'ui::widgets::MyStatusWidget'
                            and not w.Current.IsOffscreen), None)
            if popup is not None:
                break
    if popup is None:
        raise RuntimeError('Paltalk did not open the status menu.')
    edits = popup.FindAll(a.TreeScope.Descendants,
        a.PropertyCondition(a.AutomationElement.ControlTypeProperty, a.ControlType.Edit))
    edit = next((e for e in edits if e.Current.AutomationId.endswith('MyUserFull_Status_CustomStatusLabel')
                 and not e.Current.IsOffscreen), None)
    if edit is None:
        raise RuntimeError('Paltalk status editor was not found.')
    rect = edit.Current.BoundingRectangle
    if rect.Width <= 0 or rect.Height <= 0:
        raise RuntimeError('Paltalk status editor is not visible.')
    point = wintypes.POINT(int(rect.X + rect.Width / 2), int(rect.Y + rect.Height / 2))
    if not belongs_to_paltalk(user32.GetForegroundWindow()) or not belongs_to_paltalk(user32.WindowFromPoint(point)):
        raise RuntimeError('The Paltalk status editor is obscured or no longer in the foreground.')
    if not user32.SetCursorPos(point.x, point.y):
        raise RuntimeError('Could not focus the Paltalk status editor.')
    user32.mouse_event(2, 0, 0, 0, 0)
    user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.15)
    value = edit.GetCurrentPattern(a.ValuePattern.Pattern)
    if value.Current.IsReadOnly or not edit.Current.HasKeyboardFocus:
        raise RuntimeError('Paltalk status editor did not enter edit mode.')
    value.SetValue(message)
    if not belongs_to_paltalk(user32.GetForegroundWindow()) or not edit.Current.HasKeyboardFocus:
        raise RuntimeError('Paltalk lost focus before the status could be saved.')
    user32.keybd_event(13, 0, 0, 0)
    user32.keybd_event(13, 0, 2, 0)
    for _ in range(20):
        time.sleep(0.1)
        if value.Current.IsReadOnly and value.Current.Value == message:
            return
    raise RuntimeError('Paltalk did not confirm the status was saved.')
