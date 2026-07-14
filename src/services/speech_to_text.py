"""Speech-to-text using faster-whisper."""

from __future__ import annotations

import threading
from typing import Callable

import numpy as np

_model = None
_model_lock = threading.Lock()
_model_name = "base"


def set_model(name: str) -> None:
    global _model, _model_name
    with _model_lock:
        if name != _model_name:
            _model = None
            _model_name = name


def _get_model():
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel
            print(f"[stt] Loading whisper model '{_model_name}'...")
            _model = WhisperModel(_model_name, device="cpu", compute_type="int8")
            print("[stt] Model ready")
        return _model


class SpeechToTextWorker:
    def __init__(self, language: str = "en"):
        self.language = language
        self._queue: list[tuple[np.ndarray, int]] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.on_transcription: Callable[[str], None] | None = None
        self.on_error: Callable[[str], None] | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._process_loop, daemon=True, name="STT")
        self._thread.start()
        # Do NOT load model here — must be preloaded before QApplication


    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def enqueue(self, audio: np.ndarray, sample_rate: int) -> None:
        with self._lock:
            if len(self._queue) >= 4:
                self._queue.pop(0)  # drop oldest to stay realtime
            self._queue.append((audio.copy(), sample_rate))

    def _process_loop(self) -> None:
        while not self._stop.is_set():
            item = None
            with self._lock:
                if self._queue:
                    item = self._queue.pop(0)
            if item is None:
                self._stop.wait(0.05)
                continue
            audio, sr = item
            text = self._transcribe(audio, sr)
            if text and self.on_transcription:
                self.on_transcription(text)

    def _transcribe(self, audio: np.ndarray, sample_rate: int) -> str:
        try:
            model = _get_model()
            # Ensure float32 mono
            audio = np.asarray(audio, dtype=np.float32).flatten()
            segments, _info = model.transcribe(
                audio,
                language=self.language,
                beam_size=1,
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=400),
                condition_on_previous_text=False,
                without_timestamps=True,
            )
            parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
            text = " ".join(parts).strip()
            # Filter Whisper hallucinations
            bad = {"thanks for watching", "thank you", "subscribe", ".", ".."}
            if text.lower() in bad or len(text) < 2:
                return ""
            return text
        except Exception as e:
            print(f"[stt] {e}")
            if self.on_error:
                self.on_error(str(e))
            return ""
