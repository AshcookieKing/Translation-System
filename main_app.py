"""Qt application layer — imported ONLY after Whisper preload in main.py."""

from __future__ import annotations

import sys
import threading
import time
import traceback

from PyQt6.QtCore import QObject, pyqtSignal, QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox
from pynput.keyboard import Key, Controller as KeyController, Listener as KeyListener

from src.config import load_config, save_config
from src.overlay.control_panel import ControlPanel
from src.overlay.hover_overlay import HoverOverlay
from src.overlay.typing_overlay import TypingOverlay
from src.overlay.voice_chat import VoiceChatOverlay
from src.services.audio_capture import AudioCaptureWorker, list_loopback_devices
from src.services.discord_buffer import DiscordTypingBuffer
from src.services.discord_input import (
  read_focused_discord_text,
  set_focused_discord_text,
  copy_selection_via_keys,
)
from src.services.discord_ipc import DiscordVoiceWatcher
from src.services.speech_to_text import SpeechToTextWorker
from src.services.text_capture import get_text_under_cursor
from src.services.translator import TranslatorService
from src.services.tts import TTSService
from src.services.vbcable_setup import install_vbcable
from src.services.win_input import (
  send_ctrl_a, send_ctrl_c, send_ctrl_v,
  is_discord_foreground, focus_discord, get_foreground_title,
)


class AppBridge(QObject):
  hover_result = pyqtSignal(str, str)
  typing_result = pyqtSignal(str, str, bool)  # ru, en, from_discord
  voice_phrase = pyqtSignal(str, str)
  voice_partial = pyqtSignal(str)
  status = pyqtSignal(str)
  discord_status = pyqtSignal(str)
  voice_auto_start = pyqtSignal()
  inplace_status = pyqtSignal(str)
  inplace_done = pyqtSignal(str, str)  # ru, en
  inplace_fail = pyqtSignal(str)


class DiscordTranslateApp:
  def __init__(self, whisper_ok: bool = True):
    self.cfg = load_config()
    self.whisper_ok = whisper_ok
    self.qt_app = QApplication(sys.argv)
    self.qt_app.setQuitOnLastWindowClosed(False)

    self.bridge = AppBridge()
    self.translator = TranslatorService()
    self._kb = KeyController()

    opacity = float(self.cfg.get("overlay_opacity", 0.92))

    self.panel = ControlPanel()
    self.hover = HoverOverlay(opacity)
    self.typing = TypingOverlay(opacity)
    self.voice_chat = VoiceChatOverlay(opacity)

    pos = self.cfg.get("overlay_position", {})
    self.panel.move(pos.get("x", 80), pos.get("y", 80))
    vpos = self.cfg.get("voice_chat_position", {})
    self.voice_chat.move(vpos.get("x", 900), vpos.get("y", 120))

    self.panel.txt_client_id.setText(str(self.cfg.get("discord_client_id", "") or ""))

    saved = self.cfg.get("voice_device_index")
    if saved is not None:
      loops = {d["index"] for d in list_loopback_devices()}
      if saved not in loops:
        saved = None
        self.cfg["voice_device_index"] = None
    self.panel.select_loopback_index(saved)

    self.tts = TTSService(
      output_device_index=self.panel.get_tts_device_index(),
      on_status=lambda s: self.bridge.status.emit(s),
    )
    self.tts.enabled = bool(self.cfg.get("tts_enabled", True))

    self._audio: AudioCaptureWorker | None = None
    self._stt: SpeechToTextWorker | None = None
    self._discord: DiscordVoiceWatcher | None = None
    self._last_spoken = ""
    self._last_hover_src = ""
    self._last_discord_input = ""
    self._hover_busy = False
    self._typing_busy = False
    self._hover_enabled = bool(self.cfg.get("hover_enabled", True))
    self._typing_enabled = bool(self.cfg.get("realtime_typing", False))
    self._inplace_enabled = bool(self.cfg.get("inplace_enabled", True))
    self._inplace_bind = str(self.cfg.get("inplace_bind", "<f8>") or "<f8>")
    self._inplace_busy = False
    self._inplace_listener: KeyListener | None = None
    self._f_key_was_down = False

    # Buffer of what user types in Discord (main source for F8 translate)
    self._buf_status_timer = QTimer()
    self._buf_status_timer.setSingleShot(True)
    self._buf_status_timer.timeout.connect(self._emit_buf_status)
    self._pending_buf = ""

    def on_buf(t: str):
      self._pending_buf = t
      if not self._buf_status_timer.isActive():
        self._buf_status_timer.start(300)

    self._discord_buf = DiscordTypingBuffer(on_change=on_buf)
    self._discord_buf.start()

    # Auto hover poll
    self._hover_timer = QTimer()
    self._hover_timer.setInterval(int(self.cfg.get("hover_poll_ms", 700)))
    self._hover_timer.timeout.connect(self._poll_hover)

    # Poll Discord message box for RU→EN (optional window)
    self._input_timer = QTimer()
    self._input_timer.setInterval(500)
    self._input_timer.timeout.connect(self._poll_discord_input)

    # Poll F-keys via GetAsyncKeyState (works even when Discord focused)
    self._hotkey_poll = QTimer()
    self._hotkey_poll.setInterval(40)
    self._hotkey_poll.timeout.connect(self._poll_bind_key)
    self._hotkey_poll.start()

    self._wire_signals()
    self._start_discord_watcher()
    self._start_inplace_hotkey()

    self.panel.slider_opacity.setValue(int(opacity * 100))
    self.panel.chk_hover.blockSignals(True)
    self.panel.chk_hover.setChecked(self._hover_enabled)
    self.panel.chk_hover.blockSignals(False)
    self.panel.chk_tts.setChecked(self.cfg.get("tts_enabled", True))
    self.panel.chk_inplace.blockSignals(True)
    self.panel.chk_inplace.setChecked(self._inplace_enabled)
    self.panel.chk_inplace.blockSignals(False)
    self.panel.set_bind(self._inplace_bind)

    if self._hover_enabled:
      self._hover_timer.start()

    if not whisper_ok:
      self.panel.set_discord_status("Whisper не загрузился — голосовой перевод недоступен")

  def _wire_signals(self) -> None:
    self.bridge.hover_result.connect(self._show_hover)
    self.bridge.typing_result.connect(self._on_typing_result)
    self.bridge.voice_phrase.connect(self._on_voice_phrase_ui)
    self.bridge.voice_partial.connect(self.voice_chat.set_live_partial)
    self.bridge.status.connect(self.voice_chat.set_status)
    self.bridge.discord_status.connect(self.panel.set_discord_status)
    self.bridge.voice_auto_start.connect(self._auto_start_voice)

    self.panel.hover_toggled.connect(self._on_hover_toggle)
    self.panel.typing_toggled.connect(self._on_typing_toggle)
    self.panel.inplace_toggled.connect(self._on_inplace_toggle)
    self.panel.bind_changed.connect(self._on_bind_changed)
    self.panel.show_typing.connect(self.typing.show)
    self.panel.show_voice_chat.connect(self._open_voice_chat)
    self.panel.voice_device_changed.connect(self._on_device_changed)
    self.panel.tts_device_changed.connect(self._on_tts_device)
    self.panel.tts_toggled.connect(self._on_tts_toggle)
    self.panel.opacity_changed.connect(self._on_opacity)
    self.panel.install_vbcable.connect(self._install_vbcable)
    self.panel.quit_app.connect(self.quit)
    self.panel.txt_client_id.editingFinished.connect(self._save_client_id)

    self.bridge.inplace_status.connect(self._on_inplace_status)
    self.bridge.inplace_done.connect(self._inplace_replace)
    self.bridge.inplace_fail.connect(self._inplace_fail)

    self.typing.text_changed.connect(self._on_typing_box_text)
    self.typing.paste_requested.connect(self._paste_en_to_discord)

    self.voice_chat.btn_record.toggled.connect(self._on_voice_record)

  def _start_discord_watcher(self) -> None:
    client_id = str(self.cfg.get("discord_client_id") or "").strip() or "0"
    self._discord = DiscordVoiceWatcher(
      client_id=client_id,
      on_voice_join=lambda _ch: self.bridge.voice_auto_start.emit(),
      on_voice_leave=lambda: self.bridge.discord_status.emit("Discord: не в голосовом канале"),
      on_status=lambda s: self.bridge.discord_status.emit(f"Discord: {s}"),
      poll_seconds=3.0,
    )
    self._discord.start()

  def _auto_start_voice(self) -> None:
    self._open_voice_chat()
    if self.cfg.get("auto_listen_on_voice", True) and not self.voice_chat.btn_record.isChecked():
      if self.whisper_ok:
        self.voice_chat.btn_record.setChecked(True)

  # ---- Hover auto-translate (checkbox only) ----

  def _on_hover_toggle(self, enabled: bool) -> None:
    self._hover_enabled = enabled
    self.cfg["hover_enabled"] = enabled
    save_config(self.cfg)
    if enabled:
      self._hover_timer.start()
      self.hover.show_status("Наведите курсор на текст в Discord…")
    else:
      self._hover_timer.stop()
      self.hover.hide()

  def _poll_hover(self) -> None:
    if not self._hover_enabled or self._hover_busy:
      return
    # Don't steal when typing overlay focused
    if self.typing.isVisible() and self.typing.txt_ru.hasFocus():
      return
    self._hover_busy = True
    threading.Thread(target=self._hover_worker, daemon=True).start()

  def _hover_worker(self) -> None:
    try:
      text = get_text_under_cursor()
      if not text:
        return
      text = text.strip()
      if len(text) < 2:
        return
      if text == self._last_hover_src:
        return
      translated = self.translator.translate(
        text,
        self.cfg.get("source_lang", "en"),
        self.cfg.get("target_lang", "ru"),
      )
      self._last_hover_src = text
      self.bridge.hover_result.emit(text, translated)
    except Exception as e:
      print(f"[hover] {e}", flush=True)
    finally:
      self._hover_busy = False

  def _show_hover(self, original: str, translated: str) -> None:
    if not self._hover_enabled:
      return
    if not original and translated:
      self.hover.show_status(translated)
    else:
      self.hover.show_translation(original, translated)

  # ---- Typing RU→EN ----

  def _emit_buf_status(self) -> None:
    t = self._pending_buf
    if not self._inplace_enabled or self._inplace_busy:
      return
    if t:
      self.bridge.inplace_status.emit(f"Буфер ({len(t)}): {t[-60:]}")
    else:
      self.bridge.inplace_status.emit(f"Пишите в Discord → {self._inplace_bind}")

  def _on_inplace_toggle(self, enabled: bool) -> None:
    self._inplace_enabled = enabled
    self.cfg["inplace_enabled"] = enabled
    save_config(self.cfg)
    msg = f"Бинд {self._inplace_bind}: пишите в Discord → клавиша → EN в поле"
    self.panel.set_discord_status(("ON · " if enabled else "OFF · ") + msg)

  def _on_bind_changed(self, bind: str) -> None:
    bind = (bind or "").strip()
    if not bind:
      return
    self._inplace_bind = bind
    self.cfg["inplace_bind"] = bind
    save_config(self.cfg)
    self._start_inplace_hotkey()
    self.panel.set_discord_status(f"Бинд установлен: {bind}")

  def _start_inplace_hotkey(self) -> None:
    if self._inplace_listener:
      try:
        self._inplace_listener.stop()
      except Exception:
        pass
      self._inplace_listener = None

    bind = self._inplace_bind
    # Letter binds still need pynput; F-keys use GetAsyncKeyState poll
    if not bind.startswith("<"):
      def on_press(key):
        if not self._inplace_enabled or self._inplace_busy:
          return
        if self.panel.btn_bind.isChecked():
          return
        if self._key_matches_bind(key, bind):
          QTimer.singleShot(30, self._trigger_inplace)

      self._inplace_listener = KeyListener(on_press=on_press)
      self._inplace_listener.start()
    print(f"[inplace] bind={bind}", flush=True)
    self.bridge.inplace_status.emit(
      f"Готово: пишите в Discord → {bind} → перевод в поле ввода"
    )

  def _bind_to_vk(self, bind: str) -> int | None:
    """Map bind string to Win32 VK code."""
    name = bind.strip("<>").lower()
    table = {
      "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73,
      "f5": 0x74, "f6": 0x75, "f7": 0x76, "f8": 0x77,
      "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
      "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23,
      "page_up": 0x21, "page_down": 0x22, "pause": 0x13,
      "scroll_lock": 0x91, "space": 0x20, "tab": 0x09,
    }
    return table.get(name)

  def _poll_bind_key(self) -> None:
    """Reliable F-key detection via GetAsyncKeyState."""
    if not self._inplace_enabled or self._inplace_busy:
      return
    if self.panel.btn_bind.isChecked():
      return
    bind = self._inplace_bind
    if not bind.startswith("<"):
      return
    vk = self._bind_to_vk(bind)
    if vk is None:
      return
    import ctypes
    state = ctypes.windll.user32.GetAsyncKeyState(vk)
    down = bool(state & 0x8000)
    # Rising edge
    if down and not self._f_key_was_down:
      self._f_key_was_down = True
      self._trigger_inplace()
    elif not down:
      self._f_key_was_down = False

  @staticmethod
  def _key_matches_bind(key, bind: str) -> bool:
    bind = (bind or "").strip()
    if not bind:
      return False
    if not bind.startswith("<"):
      char = getattr(key, "char", None)
      return bool(char and char.lower() == bind.lower())
    name = bind.strip("<>").lower()
    special = {
      "f1": Key.f1, "f2": Key.f2, "f3": Key.f3, "f4": Key.f4,
      "f5": Key.f5, "f6": Key.f6, "f7": Key.f7, "f8": Key.f8,
      "f9": Key.f9, "f10": Key.f10, "f11": Key.f11, "f12": Key.f12,
      "insert": Key.insert, "delete": Key.delete,
      "home": Key.home, "end": Key.end,
      "page_up": Key.page_up, "page_down": Key.page_down,
      "pause": Key.pause, "scroll_lock": Key.scroll_lock,
      "print_screen": Key.print_screen, "space": Key.space, "tab": Key.tab,
    }
    target = special.get(name)
    return target is not None and key == target

  def _trigger_inplace(self) -> None:
    if not self._inplace_enabled or self._inplace_busy:
      return
    self._inplace_busy = True
    self.bridge.inplace_status.emit("F8: читаю текст…")
    QTimer.singleShot(0, self._inplace_run)

  def _inplace_run(self) -> None:
    """Main in-place translate: buffer → UIA → clipboard, then paste EN."""
    try:
      # Prefer typed buffer (most reliable for Discord Electron)
      ru = (self._discord_buf.text or "").strip()
      source = "буфер"

      if not ru:
        # Try UIA focused field
        uia = read_focused_discord_text()
        if uia is not None and uia.strip():
          ru = uia.strip()
          source = "UIA"

      if not ru:
        # Last resort: Ctrl+A / Ctrl+C into Discord
        if not is_discord_foreground():
          focus_discord()
          time.sleep(0.1)
        marker_miss = False

        def clip_get():
          return self.qt_app.clipboard().text() or ""

        def clip_set(t: str):
          self.qt_app.clipboard().setText(t)

        ru = copy_selection_via_keys(send_ctrl_a, send_ctrl_c, clip_get, clip_set).strip()
        source = "clipboard"
        if not ru:
          marker_miss = True

      if not ru:
        fg = get_foreground_title()
        self.bridge.inplace_status.emit(
          f"Текст не найден (окно: {fg[:40] or '?'}). "
          "Кликните в поле Discord, напишите RU, потом F8."
        )
        self._inplace_busy = False
        return

      # Strip bind letter if it got into buffer
      bind = self._inplace_bind
      if len(bind) == 1 and ru.endswith(bind):
        ru = ru[:-1].rstrip()
      if not ru:
        self.bridge.inplace_status.emit("Пусто после бинда")
        self._inplace_busy = False
        return

      self.bridge.inplace_status.emit(f"Перевод ({source}): {ru[:40]}…")
      threading.Thread(target=self._inplace_translate_step, args=(ru,), daemon=True).start()
    except Exception as e:
      self.bridge.inplace_status.emit(f"Ошибка: {e}")
      self._inplace_busy = False
      traceback.print_exc()

  def _inplace_translate_step(self, ru: str) -> None:
    try:
      en = self.translator.translate(
        ru,
        self.cfg.get("typing_source_lang", "ru"),
        self.cfg.get("typing_target_lang", "en"),
      )
      if not en or (en == ru and self.translator.last_error):
        err = self.translator.last_error or "не удалось перевести"
        self.bridge.inplace_fail.emit(err)
        return
      self.bridge.inplace_done.emit(ru, en)
    except Exception as e:
      self.bridge.inplace_fail.emit(str(e))

  def _inplace_fail(self, err: str) -> None:
    self.bridge.inplace_status.emit(f"Ошибка: {err}")
    self._inplace_busy = False

  def _inplace_replace(self, ru: str, en: str) -> None:
    try:
      print(f"[inplace] replace start", flush=True)
      self._pending_ru = ru
      self._pending_en = en
      self.qt_app.clipboard().setText(en)
      print("[inplace] clipboard set", flush=True)
      # Chain via QTimer — avoid blocking sleep + nested pynput Controller
      QTimer.singleShot(30, self._inplace_send_ctrl_a)
    except Exception as e:
      self.bridge.inplace_status.emit(f"Ошибка вставки: {e}")
      traceback.print_exc()
      self._inplace_busy = False

  def _inplace_send_ctrl_a(self) -> None:
    try:
      # Pause buffer so Ctrl+A/V doesn't corrupt it
      self._discord_buf.enabled = False
      import ctypes
      u = ctypes.windll.user32
      u.keybd_event(0x11, 0, 0, 0)
      u.keybd_event(0x41, 0, 0, 0)
      u.keybd_event(0x41, 0, 2, 0)
      u.keybd_event(0x11, 0, 2, 0)
      QTimer.singleShot(60, self._inplace_send_ctrl_v)
    except Exception as e:
      self._discord_buf.enabled = True
      self.bridge.inplace_status.emit(f"Ошибка Ctrl+A: {e}")
      self._inplace_busy = False

  def _inplace_send_ctrl_v(self) -> None:
    try:
      import ctypes
      u = ctypes.windll.user32
      u.keybd_event(0x11, 0, 0, 0)
      u.keybd_event(0x56, 0, 0, 0)
      u.keybd_event(0x56, 0, 2, 0)
      u.keybd_event(0x11, 0, 2, 0)
      ru = getattr(self, "_pending_ru", "")
      en = getattr(self, "_pending_en", "")
      with self._discord_buf._lock:
        self._discord_buf._buf = en
      self.bridge.inplace_status.emit(f"Готово: {ru[:30]} => {en[:40]}")
    except Exception as e:
      self.bridge.inplace_status.emit(f"Ошибка Ctrl+V: {e}")
      traceback.print_exc()
    finally:
      self._discord_buf.enabled = True
      self._inplace_busy = False

  def _inplace_copy_step(self) -> None:
    self._inplace_run()

  def _on_inplace_status(self, msg: str) -> None:
    self.panel.set_discord_status(msg)
    if self.typing.isVisible():
      self.typing.lbl_status.setText(msg)

  def _on_typing_toggle(self, enabled: bool) -> None:
    self._typing_enabled = enabled
    self.cfg["realtime_typing"] = enabled
    save_config(self.cfg)
    self.typing.set_active(enabled)
    if enabled:
      self._input_timer.start()
      self.typing.show()
    else:
      self._input_timer.stop()

  def _on_typing_box_text(self, ru: str) -> None:
    if not self._typing_enabled:
      return
    threading.Thread(target=self._translate_typing, args=(ru, False), daemon=True).start()

  def _poll_discord_input(self) -> None:
    if not self._typing_enabled or self._typing_busy:
      return
    # Prefer our box if focused
    if self.typing.txt_ru.hasFocus():
      return
    threading.Thread(target=self._discord_input_worker, daemon=True).start()

  def _discord_input_worker(self) -> None:
    self._typing_busy = True
    try:
      text = read_focused_discord_text()
      if text is None:
        return
      text = text.strip()
      if not text or text == self._last_discord_input:
        return
      self._last_discord_input = text
      self._translate_typing(text, True)
    except Exception as e:
      print(f"[discord_input] {e}", flush=True)
    finally:
      self._typing_busy = False

  def _translate_typing(self, ru: str, from_discord: bool) -> None:
    ru = (ru or "").strip()
    if not ru:
      self.bridge.typing_result.emit("", "", from_discord)
      return
    try:
      en = self.translator.translate(
        ru,
        self.cfg.get("typing_source_lang", "ru"),
        self.cfg.get("typing_target_lang", "en"),
      )
      if en == ru and self.translator.last_error:
        en = f"[ошибка сети] {self.translator.last_error}"
      self.bridge.typing_result.emit(ru, en, from_discord)
    except Exception as e:
      self.bridge.typing_result.emit(ru, f"[ошибка: {e}]", from_discord)

  def _on_typing_result(self, ru: str, en: str, from_discord: bool) -> None:
    self.typing.update_text(ru, en, from_discord=from_discord)

  def _paste_en_to_discord(self) -> None:
    en = self.typing.english_text()
    if not en:
      self.typing.lbl_status.setText("Нет английского текста")
      return

    self.qt_app.clipboard().setText(en)
    self.typing.lbl_status.setText("Вставляю в Discord… переключитесь в поле ввода")
    # Give user a moment / assume Discord chat is focused or focus it
    QTimer.singleShot(150, self._do_ctrl_v)

  def _do_ctrl_v(self) -> None:
    try:
      with self._kb.pressed(Key.ctrl):
        self._kb.press("v")
        self._kb.release("v")
      self.typing.lbl_status.setText("Вставлено · можно отправить Enter в Discord")
    except Exception as e:
      self.typing.lbl_status.setText(f"Не удалось вставить: {e}")

  # ---- Voice ----

  def _on_tts_toggle(self, enabled: bool) -> None:
    self.tts.enabled = enabled
    self.cfg["tts_enabled"] = enabled
    save_config(self.cfg)

  def _on_tts_device(self, index) -> None:
    self.tts.output_device_index = index
    self.cfg["tts_device_index"] = index
    save_config(self.cfg)

  def _on_opacity(self, value: float) -> None:
    self.hover.setWindowOpacity(value)
    self.typing.setWindowOpacity(value)
    self.voice_chat.setWindowOpacity(value)
    self.cfg["overlay_opacity"] = value
    save_config(self.cfg)

  def _save_client_id(self) -> None:
    cid = self.panel.txt_client_id.text().strip()
    self.cfg["discord_client_id"] = cid
    save_config(self.cfg)
    if self._discord:
      self._discord.stop()
    self._start_discord_watcher()

  def _open_voice_chat(self) -> None:
    self.voice_chat.show()
    self.voice_chat.raise_()
    self.voice_chat.activateWindow()

  def _on_voice_record(self, active: bool) -> None:
    if active:
      if not self.whisper_ok:
        self.bridge.status.emit("Whisper не загружен — перезапустите приложение")
        self.voice_chat.btn_record.blockSignals(True)
        self.voice_chat.btn_record.setChecked(False)
        self.voice_chat.btn_record.blockSignals(False)
        return
      ok = self._start_voice()
      if not ok:
        self.voice_chat.btn_record.blockSignals(True)
        self.voice_chat.btn_record.setChecked(False)
        self.voice_chat.btn_record.blockSignals(False)
        self.voice_chat.set_listening(False)
        return
    else:
      self._stop_voice()
    self.voice_chat.set_listening(active)

  def _on_device_changed(self, index) -> None:
    self.cfg["voice_device_index"] = index
    save_config(self.cfg)
    if self.voice_chat.btn_record.isChecked():
      self._stop_voice()
      if self._start_voice():
        self.voice_chat.set_listening(True)

  def _start_voice(self) -> bool:
    try:
      device = self.panel.get_voice_device_index()
      chunk = float(self.cfg.get("voice_chunk_seconds", 2.5))
      self.bridge.status.emit("Запуск захвата...")
      self._stt = SpeechToTextWorker(language="en")
      self._stt.on_transcription = self._on_speech
      self._stt.on_error = lambda e: self.bridge.status.emit(f"STT: {e}")
      self._stt.start()
      self._audio = AudioCaptureWorker(
        device_index=device,
        chunk_seconds=chunk,
        on_chunk=self._on_audio_chunk,
        on_status=lambda s: self.bridge.status.emit(s),
        on_level=lambda rms: self.bridge.voice_partial.emit(
          f"Уровень: {rms:.3f}" + (" ✓" if rms > 0.0015 else " (тихо — другое устройство)")
        ),
      )
      return self._audio.start()
    except Exception as e:
      self.bridge.status.emit(f"Ошибка запуска голоса: {e}")
      traceback.print_exc()
      return False

  def _stop_voice(self) -> None:
    if self._audio:
      try:
        self._audio.stop()
      except Exception:
        pass
      self._audio = None
    if self._stt:
      try:
        self._stt.stop()
      except Exception:
        pass
      self._stt = None

  def _on_audio_chunk(self, audio, sample_rate: int) -> None:
    if self.tts.is_playing:
      return
    if self._stt:
      self.bridge.voice_partial.emit("Распознаю речь...")
      self._stt.enqueue(audio, sample_rate)

  def _on_speech(self, text: str) -> None:
    if not text.strip():
      return
    if text.strip().lower() == self._last_spoken.lower():
      return
    try:
      ru = self.translator.translate(text, "en", "ru")
    except Exception as e:
      self.bridge.status.emit(f"Перевод: {e}")
      return
    self._last_spoken = text.strip()
    self.bridge.voice_phrase.emit(text, ru)

  def _on_voice_phrase_ui(self, en: str, ru: str) -> None:
    self.voice_chat.append_phrase(en, ru)
    if self.tts.enabled and ru:
      if self._audio:
        self._audio.pause()
      self.tts.speak_async(ru, "ru", on_done=self._resume_capture)

  def _resume_capture(self) -> None:
    if self._audio:
      self._audio.resume()

  def _install_vbcable(self) -> None:
    self.bridge.status.emit("Скачиваю VB-Audio Virtual Cable...")
    threading.Thread(target=self._install_vbcable_worker, daemon=True).start()

  def _install_vbcable_worker(self) -> None:
    try:
      result = install_vbcable()
      self.bridge.status.emit(result)
      QTimer.singleShot(0, lambda: QMessageBox.information(self.panel, "VB-Cable", result))
      QTimer.singleShot(0, self.panel._update_vbcable_label)
      QTimer.singleShot(0, self.panel._populate_tts)
    except Exception as e:
      msg = f"Ошибка установки VB-Cable: {e}"
      self.bridge.status.emit(msg)
      QTimer.singleShot(0, lambda: QMessageBox.warning(self.panel, "VB-Cable", msg))

  def run(self) -> int:
    self.panel.show()
    if self.cfg.get("realtime_typing"):
      self.panel.chk_typing.setChecked(True)
    if self.cfg.get("auto_open_voice_chat", True):
      QTimer.singleShot(400, self._open_voice_chat)
    # Always show typing window tip on first run if hover on
    if self._hover_enabled:
      QTimer.singleShot(200, lambda: self.hover.show_status("Авто-перевод включён — наведите на текст"))
    return self.qt_app.exec()

  def quit(self) -> None:
    try:
      self._hover_timer.stop()
      self._input_timer.stop()
      self._hotkey_poll.stop()
      self._stop_voice()
      try:
        self._discord_buf.stop()
      except Exception:
        pass
      if self._inplace_listener:
        try:
          self._inplace_listener.stop()
        except Exception:
          pass
      if self._discord:
        self._discord.stop()
      pos = self.panel.pos()
      self.cfg["overlay_position"] = {"x": pos.x(), "y": pos.y()}
      vpos = self.voice_chat.pos()
      self.cfg["voice_chat_position"] = {"x": vpos.x(), "y": vpos.y()}
      self.cfg["discord_client_id"] = self.panel.txt_client_id.text().strip()
      self.cfg["inplace_enabled"] = self._inplace_enabled
      self.cfg["inplace_bind"] = self._inplace_bind
      save_config(self.cfg)
    finally:
      self.qt_app.quit()


def run_app(whisper_ok: bool = True) -> int:
  app = DiscordTranslateApp(whisper_ok=whisper_ok)
  return app.run()
