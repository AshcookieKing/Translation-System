"""Read Discord chat input and replace it in-place (Ctrl+A / C / V)."""

from __future__ import annotations

import time
from typing import Callable

from pynput.keyboard import Controller, Key

from src.services.discord_input import get_focused_edit_text


def read_discord_input_via_clipboard(kb: Controller, clipboard_get: Callable[[], str], clipboard_set: Callable[[str], None]) -> str:
    """Ctrl+A, Ctrl+C → return selected text from focused Discord input."""
    marker = f"__DTO_{int(time.time()*1000)}__"
    try:
        old = clipboard_get() or ""
    except Exception:
        old = ""

    clipboard_set(marker)
    time.sleep(0.05)

    # Select all + copy
    with kb.pressed(Key.ctrl):
        kb.press("a")
        kb.release("a")
    time.sleep(0.05)
    with kb.pressed(Key.ctrl):
        kb.press("c")
        kb.release("c")
    time.sleep(0.12)

    text = ""
    try:
        text = (clipboard_get() or "").strip()
    except Exception:
        text = ""

    if text == marker or not text:
        # Fallback UIA
        uia = get_focused_edit_text()
        if uia:
            text = uia.strip()
        else:
            text = ""

    # Restore clipboard if we didn't get real text
    if not text:
        try:
            clipboard_set(old)
        except Exception:
            pass
    return text


def replace_discord_input(kb: Controller, english: str, clipboard_set: Callable[[str], None]) -> None:
    """Replace current Discord input with translated English via select-all + paste."""
    clipboard_set(english)
    time.sleep(0.05)
    with kb.pressed(Key.ctrl):
        kb.press("a")
        kb.release("a")
    time.sleep(0.04)
    with kb.pressed(Key.ctrl):
        kb.press("v")
        kb.release("v")
