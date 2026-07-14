"""Accumulate what user types while Discord is focused; used when UIA fails."""

from __future__ import annotations

import threading
from typing import Callable

from pynput import keyboard

from src.services.win_input import is_discord_foreground


class DiscordTypingBuffer:
    """Track characters typed into Discord message box."""

    def __init__(self, on_change: Callable[[str], None] | None = None):
        self.on_change = on_change
        self._buf = ""
        self._lock = threading.Lock()
        self._listener: keyboard.Listener | None = None
        self.enabled = True

    @property
    def text(self) -> str:
        with self._lock:
            return self._buf

    def clear(self) -> None:
        with self._lock:
            self._buf = ""
        if self.on_change:
            self.on_change("")

    def set_text(self, text: str) -> None:
        with self._lock:
            self._buf = text
        if self.on_change:
            self.on_change(text)

    def start(self) -> None:
        if self._listener:
            return
        self._listener = keyboard.Listener(on_press=self._on_press)
        self._listener.start()

    def stop(self) -> None:
        if self._listener:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def _on_press(self, key) -> None:
        if not self.enabled:
            return
        try:
            if not is_discord_foreground():
                return
        except Exception:
            return

        try:
            with self._lock:
                if key == keyboard.Key.backspace:
                    self._buf = self._buf[:-1]
                elif key == keyboard.Key.enter:
                    # Message sent — clear
                    self._buf = ""
                elif key == keyboard.Key.space:
                    self._buf += " "
                elif key in (
                    keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r,
                    keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r,
                    keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r,
                    keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r,
                    keyboard.Key.caps_lock,
                ):
                    return
                elif isinstance(key, keyboard.KeyCode):
                    # Skip if ctrl held for shortcuts
                    # pynput doesn't easily give modifiers here — ignore non-char
                    if key.char and key.char.isprintable():
                        # Ignore ASCII control chars
                        if ord(key.char) >= 32:
                            self._buf += key.char
                    else:
                        return
                else:
                    return
                text = self._buf
            if self.on_change:
                self.on_change(text)
        except Exception:
            pass
