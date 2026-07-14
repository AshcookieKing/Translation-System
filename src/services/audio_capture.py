"""Capture system audio (Discord in headphones) via WASAPI loopback."""

from __future__ import annotations

import threading
from typing import Callable

import numpy as np

try:
    import pyaudiowpatch as pyaudio
    HAS_AUDIO = True
except ImportError:
    HAS_AUDIO = False


def list_loopback_devices() -> list[dict]:
    """Return ONLY WASAPI loopback devices (what you hear)."""
    if not HAS_AUDIO:
        return []
    devices: list[dict] = []
    pa = None
    try:
        pa = pyaudio.PyAudio()
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_out = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
        default_name = default_out.get("name", "")

        for info in pa.get_loopback_device_info_generator():
            name = info.get("name", "")
            # Exact pyaudiowpatch match: loopback name contains full output name
            is_default = bool(default_name) and default_name in name
            devices.append({
                "index": info["index"],
                "name": name,
                "is_loopback": True,
                "default": is_default,
                "sample_rate": int(info.get("defaultSampleRate", 48000)),
                "channels": int(info.get("maxInputChannels", 2)),
            })

        # Prefer: exact default → speakers/headphones → rest
        def rank(d: dict) -> tuple:
            n = d["name"].lower()
            speakerish = any(k in n for k in ("speaker", "headphone", "динамик", "наушник", "fxsound"))
            micish = any(k in n for k in ("microphone", "микрофон", "input"))
            return (not d["default"], micish, not speakerish, d["name"])

        devices.sort(key=rank)
    except Exception as e:
        print(f"[audio] list_loopback_devices error: {e}")
    finally:
        if pa:
            try:
                pa.terminate()
            except Exception:
                pass
    return devices


def list_output_devices() -> list[dict]:
    """Playback devices for TTS (speakers / virtual cable)."""
    if not HAS_AUDIO:
        return []
    devices: list[dict] = []
    pa = None
    try:
        pa = pyaudio.PyAudio()
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_out_idx = wasapi["defaultOutputDevice"]
        for i in range(pa.get_device_count()):
            info = pa.get_device_info_by_index(i)
            if info.get("hostApi") != wasapi["index"]:
                continue
            if info.get("maxOutputChannels", 0) < 1:
                continue
            if info.get("isLoopbackDevice"):
                continue
            name = info.get("name", "")
            devices.append({
                "index": i,
                "name": name,
                "default": i == default_out_idx,
                "is_virtual": _is_virtual_name(name),
            })
        devices.sort(key=lambda d: (not d["default"], not d["is_virtual"], d["name"]))
    except Exception as e:
        print(f"[audio] list_output_devices error: {e}")
    finally:
        if pa:
            try:
                pa.terminate()
            except Exception:
                pass
    return devices


def list_input_devices() -> list[dict]:
    """Input/mic devices — for virtual mic selection in Discord."""
    if not HAS_AUDIO:
        return []
    devices: list[dict] = []
    pa = None
    try:
        pa = pyaudio.PyAudio()
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        for i in range(pa.get_device_count()):
            info = pa.get_device_info_by_index(i)
            if info.get("hostApi") != wasapi["index"]:
                continue
            if info.get("maxInputChannels", 0) < 1:
                continue
            if info.get("isLoopbackDevice") or "loopback" in info.get("name", "").lower():
                continue
            name = info.get("name", "")
            devices.append({
                "index": i,
                "name": name,
                "is_virtual": _is_virtual_name(name),
            })
        devices.sort(key=lambda d: (not d["is_virtual"], d["name"]))
    except Exception as e:
        print(f"[audio] list_input_devices error: {e}")
    finally:
        if pa:
            try:
                pa.terminate()
            except Exception:
                pass
    return devices


def find_vbcable() -> dict | None:
    """Find VB-Audio Cable / VoiceMeeter / CABLE Input for TTS→mic."""
    for d in list_output_devices():
        n = d["name"].lower()
        if "cable input" in n or "vb-audio" in n or "voicemeeter input" in n:
            return d
    for d in list_output_devices():
        if d.get("is_virtual") and "cable" in d["name"].lower():
            return d
    return None


def _is_virtual_name(name: str) -> bool:
    n = name.lower()
    keys = (
        "cable", "vb-audio", "voicemeeter", "virtual",
        "steam streaming", "audiorelay", "vac ",
    )
    return any(k in n for k in keys)


class AudioCaptureWorker:
    def __init__(
        self,
        device_index: int | None,
        chunk_seconds: float,
        on_chunk: Callable[[np.ndarray, int], None],
        sample_rate: int = 16000,
        on_status: Callable[[str], None] | None = None,
        on_level: Callable[[float], None] | None = None,
    ):
        self.device_index = device_index
        self.chunk_seconds = chunk_seconds
        self.on_chunk = on_chunk
        self.sample_rate = sample_rate
        self.on_status = on_status or (lambda _s: None)
        self.on_level = on_level
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._thread: threading.Thread | None = None
        self._pa = None
        self._stream = None
        self.device_name = ""

    def pause(self) -> None:
        self._paused.set()

    def resume(self) -> None:
        self._paused.clear()

    def start(self) -> bool:
        if not HAS_AUDIO:
            self.on_status("pyaudiowpatch не установлен")
            return False
        if self._thread and self._thread.is_alive():
            return True
        self._stop.clear()
        self._paused.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="AudioCapture")
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._thread = None

    def _run(self) -> None:
        try:
            self._pa = pyaudio.PyAudio()
            device_info = self._resolve_device()
            if not device_info:
                self.on_status("Loopback-устройство не найдено. Выберите наушники [Loopback].")
                return

            self.device_name = device_info.get("name", "")
            native_rate = int(device_info["defaultSampleRate"])
            channels = min(2, int(device_info["maxInputChannels"]))
            # Smaller buffers to avoid long blocking reads
            frames_per_buffer = max(1024, int(native_rate * 0.1))
            needed_native = int(self.chunk_seconds * native_rate)
            target_samples = int(self.sample_rate * self.chunk_seconds)

            self.on_status(f"Захват: {self.device_name}")

            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=native_rate,
                input=True,
                input_device_index=device_info["index"],
                frames_per_buffer=frames_per_buffer,
            )

            buffer_parts: list[np.ndarray] = []
            total = 0

            while not self._stop.is_set():
                try:
                    raw = self._stream.read(frames_per_buffer, exception_on_overflow=False)
                except Exception as e:
                    self.on_status(f"Ошибка чтения аудио: {e}")
                    break

                if self._paused.is_set():
                    buffer_parts.clear()
                    total = 0
                    continue

                audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                if channels > 1:
                    audio = audio.reshape(-1, channels).mean(axis=1)

                buffer_parts.append(audio)
                total += len(audio)

                if total >= needed_native:
                    combined = np.concatenate(buffer_parts)[:needed_native]
                    buffer_parts.clear()
                    total = 0
                    resampled = self._resample(combined, native_rate, self.sample_rate)
                    rms = float(np.sqrt(np.mean(resampled ** 2)))
                    if self.on_level:
                        self.on_level(rms)
                    if rms > 0.0015:
                        self.on_chunk(resampled[:target_samples], self.sample_rate)

        except Exception as e:
            self.on_status(f"Ошибка захвата: {e}")
            print(f"[audio] capture failed: {e}")
        finally:
            if self._stream:
                try:
                    self._stream.stop_stream()
                    self._stream.close()
                except Exception:
                    pass
            if self._pa:
                try:
                    self._pa.terminate()
                except Exception:
                    pass

    def _resolve_device(self) -> dict | None:
        pa = self._pa
        assert pa is not None

        if self.device_index is not None:
            try:
                info = pa.get_device_info_by_index(self.device_index)
                if not info.get("isLoopbackDevice") and "loopback" not in info.get("name", "").lower():
                    base = info.get("name", "")
                    for lb in pa.get_loopback_device_info_generator():
                        if base in lb.get("name", ""):
                            return lb
                return info
            except Exception as e:
                self.on_status(f"Устройство {self.device_index} недоступно: {e}")

        # Prefer loopback of WASAPI default OUTPUT (headphones/speakers)
        try:
            wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_out = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
            name = default_out["name"]
            exact = None
            fallback = None
            for info in pa.get_loopback_device_info_generator():
                lb_name = info.get("name", "")
                if name in lb_name:
                    exact = info
                    break
                low = lb_name.lower()
                if fallback is None and not any(k in low for k in ("microphone", "микрофон")):
                    if any(k in low for k in ("speaker", "headphone", "динамик", "fxsound")):
                        fallback = info
            if exact:
                return exact
            if fallback:
                return fallback
            for info in pa.get_loopback_device_info_generator():
                return info
        except Exception as e:
            self.on_status(f"Авто-выбор loopback: {e}")
        return None

    @staticmethod
    def _resample(audio: np.ndarray, from_rate: int, to_rate: int) -> np.ndarray:
        if from_rate == to_rate:
            return audio.astype(np.float32)
        duration = len(audio) / from_rate
        new_len = max(1, int(duration * to_rate))
        x_old = np.linspace(0, 1, len(audio), endpoint=False)
        x_new = np.linspace(0, 1, new_len, endpoint=False)
        return np.interp(x_new, x_old, audio).astype(np.float32)
