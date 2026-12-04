"""Update Paltalk's custom status through Windows UI Automation."""
import ctypes
import os
import time
from ctypes import wintypes
from importlib import import_module
from pathlib import Path

import psutil

PRESENCE_STATES = {
    'Online': 'Online',
    'Away': 'Away',
    'Do Not Disturb': 'Do-Not-Disturb',
    'Invisible': 'Invisible',
}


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
    pids = {p.info['pid'] for p in psutil.process_iter(['pid', 'name'])
            if (p.info.get('name') or '').lower() == 'paltalk.exe'}
    if not pids:
        raise RuntimeError('Paltalk is not running.')
    desktop = a.AutomationElement.RootElement

    def windows():
        return [w for w in desktop.FindAll(a.TreeScope.Children, a.Condition.TrueCondition)
                if w.Current.ProcessId in pids and not w.Current.IsOffscreen]

    main = next((w for w in windows() if w.Current.ClassName == 'qtctrl::WindowContainer'
                 and w.Current.Name == 'Paltalk'), None)
    if main is None:
        raise RuntimeError('Open and show the Paltalk main window, then try again.')

    def popup_window():
        return next((w for w in windows() if w.Current.ClassName == 'ui::widgets::MyStatusWidget'), None)

    popup = popup_window()
    if popup is None:
        button = main.FindFirst(a.TreeScope.Descendants, a.PropertyCondition(
            a.AutomationElement.NameProperty, 'MyUserFull_Status_StatusButton'))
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


def set_status(message):
    if not message.strip() or '\n' in message or '\r' in message:
        raise ValueError('Enter a non-empty, single-line status message.')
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
    desktop = a.AutomationElement.RootElement

    def windows():
        return [w for w in desktop.FindAll(a.TreeScope.Children, a.Condition.TrueCondition)
                if w.Current.ProcessId in pids]

    def find(window, prop, value):
        return window.FindFirst(a.TreeScope.Descendants, a.PropertyCondition(prop, value))

    main = next((w for w in windows() if w.Current.ClassName == 'qtctrl::WindowContainer'
                 and w.Current.Name == 'Paltalk' and not w.Current.IsOffscreen), None)
    if main is None:
        raise RuntimeError('Open and show the Paltalk main window, then try again.')
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
    user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t]

    def belongs_to_paltalk(hwnd):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value in pids

    hwnd = main.Current.NativeWindowHandle
    if not _bring_to_foreground(user32, kernel32, hwnd, belongs_to_paltalk):
        raise RuntimeError('Could not bring Paltalk to the foreground. Select Paltalk and try again.')
    popup = next((w for w in windows() if w.Current.ClassName == 'ui::widgets::MyStatusWidget'
                  and not w.Current.IsOffscreen), None)
    if popup is None:
        button = find(main, a.AutomationElement.NameProperty, 'MyUserFull_Status_StatusButton')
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
