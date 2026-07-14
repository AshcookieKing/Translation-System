"""Detect Discord foreground + Win32 SendInput helpers."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32

VK_CONTROL = 0x11
VK_A = 0x41
VK_C = 0x43
VK_V = 0x56
VK_BACK = 0x08
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1


ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("ki", KEYBDINPUT),
        ("mi", MOUSEINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", INPUT_UNION),
    ]


def _send_vk(vk: int, up: bool = False) -> None:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP if up else 0, 0, 0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def send_ctrl_key(vk_char: int) -> None:
    _send_vk(VK_CONTROL, False)
    time.sleep(0.015)
    _send_vk(vk_char, False)
    time.sleep(0.015)
    _send_vk(vk_char, True)
    time.sleep(0.015)
    _send_vk(VK_CONTROL, True)


def send_ctrl_a() -> None:
    send_ctrl_key(VK_A)


def send_ctrl_c() -> None:
    send_ctrl_key(VK_C)


def send_ctrl_v() -> None:
    send_ctrl_key(VK_V)


def get_foreground_title() -> str:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value or ""


def is_discord_foreground() -> bool:
    title = get_foreground_title().lower()
    if "discord" not in title:
        return False
    skip = ("translate overlay", "перевод ввода", "голосовой")
    return not any(s in title for s in skip)


def get_discord_hwnd() -> int | None:
    result = {"hwnd": None}

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def enum_proc(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length < 3:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = (buf.value or "").lower()
        if "discord" in title and "translate" not in title and "перевод" not in title:
            result["hwnd"] = int(hwnd)
            return False
        return True

    user32.EnumWindows(enum_proc, 0)
    return result["hwnd"]


def focus_discord() -> bool:
    hwnd = get_discord_hwnd()
    if not hwnd:
        return False
    user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.08)
    return True
