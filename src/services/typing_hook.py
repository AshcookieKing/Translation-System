"""Global keyboard hook for real-time typing translation."""

import threading
from typing import Callable

from pynput import keyboard


class TypingTranslatorHook:
  def __init__(self, on_buffer_change: Callable[[str], None]):
    self.on_buffer_change = on_buffer_change
    self._buffer = ""
    self._enabled = False
    self._listener: keyboard.Listener | None = None
    self._lock = threading.Lock()

  @property
  def buffer(self) -> str:
    with self._lock:
      return self._buffer

  def set_enabled(self, enabled: bool) -> None:
    self._enabled = enabled
    if enabled and not self._listener:
      self._listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
      self._listener.start()
    elif not enabled and self._listener:
      self._listener.stop()
      self._listener = None
      with self._lock:
        self._buffer = ""
        self.on_buffer_change("")

  def clear(self) -> None:
    with self._lock:
      self._buffer = ""
    self.on_buffer_change("")

  def _on_press(self, key) -> None:
    if not self._enabled:
      return
    try:
      with self._lock:
        if key == keyboard.Key.backspace:
          self._buffer = self._buffer[:-1]
        elif key == keyboard.Key.enter:
          self._buffer = ""
        elif key == keyboard.Key.space:
          self._buffer += " "
        elif hasattr(key, "char") and key.char:
          self._buffer += key.char
        else:
          return
        text = self._buffer
      self.on_buffer_change(text)
    except Exception:
      pass

  def _on_release(self, key) -> None:
    pass

  def stop(self) -> None:
    self.set_enabled(False)
