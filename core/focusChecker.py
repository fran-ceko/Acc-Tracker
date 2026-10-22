"""
Checks if ACC is the window currently in focus, so the HUD only shows
while actually driving and not when alt-tabbed to the desktop.
"""
import ctypes
from ctypes import wintypes

import psutil

ACC_PROCESS_NAMES = {"ac2-win64-shipping.exe", "acc.exe"}

_user32 = ctypes.windll.user32
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]


def foreground_process_name() -> str:
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return ""
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        return psutil.Process(pid.value).name().lower()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return ""


def is_acc_focused() -> bool:
    return foreground_process_name() in ACC_PROCESS_NAMES


def is_acc_running() -> bool:
    for proc in psutil.process_iter(["name"]):
        name = (proc.info.get("name") or "").lower()
        if name in ACC_PROCESS_NAMES:
            return True
    return False
