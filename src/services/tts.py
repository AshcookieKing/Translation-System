"""TTS: speak translated text. Prefer Windows SAPI (offline), then edge-tts."""

from __future__ import annotations

import io
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable

import numpy as np

try:
    import edge_tts
    HAS_EDGE = True
except ImportError:
    HAS_EDGE = False

try:
    import pyaudiowpatch as pyaudio
    HAS_AUDIO = True
except ImportError:
    HAS_AUDIO = False

import asyncio

VOICE_RU = "ru-RU-SvetlanaNeural"
VOICE_EN = "en-US-JennyNeural"


class TTSService:
    def __init__(
        self,
        output_device_index: int | None = None,
        on_status: Callable[[str], None] | None = None,
        prefer_sapi: bool = True,
    ):
        self.output_device_index = output_device_index
        self.on_status = on_status or (lambda _s: None)
        self.prefer_sapi = prefer_sapi
        self._lock = threading.Lock()
        self._playing = False
        self.enabled = True

    @property
    def is_playing(self) -> bool:
        return self._playing

    def speak_async(self, text: str, lang: str = "ru", on_done: Callable[[], None] | None = None) -> None:
        if not self.enabled or not text.strip():
            if on_done:
                on_done()
            return
        threading.Thread(
            target=self._speak,
            args=(text.strip(), lang, on_done),
            daemon=True,
            name="TTS",
        ).start()

    def _speak(self, text: str, lang: str, on_done: Callable[[], None] | None) -> None:
        with self._lock:
            self._playing = True
            try:
                # If routing to a specific virtual cable, need edge/mp3→pyaudio path
                if self.output_device_index is not None and HAS_EDGE:
                    played = self._speak_edge(text, lang)
                    if not played:
                        self._fallback_sapi(text)
                elif self.prefer_sapi:
                    self._fallback_sapi(text)
                else:
                    if not self._speak_edge(text, lang):
                        self._fallback_sapi(text)
            except Exception as e:
                self.on_status(f"TTS ошибка: {e}")
                try:
                    self._fallback_sapi(text)
                except Exception:
                    pass
            finally:
                self._playing = False
                if on_done:
                    on_done()

    def _speak_edge(self, text: str, lang: str) -> bool:
        if not HAS_EDGE:
            return False
        voice = VOICE_RU if lang.startswith("ru") else VOICE_EN
        try:
            audio_bytes = self._synthesize(text, voice)
            if not audio_bytes:
                return False
            self._play(audio_bytes)
            return True
        except Exception as e:
            self.on_status(f"edge-tts: {e}")
            return False

    def _synthesize(self, text: str, voice: str) -> bytes | None:
        async def _run():
            communicate = edge_tts.Communicate(text, voice)
            buf = io.BytesIO()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    buf.write(chunk["data"])
            return buf.getvalue()

        try:
            return asyncio.run(_run())
        except RuntimeError:
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(_run())
            finally:
                loop.close()

    def _play(self, mp3_bytes: bytes) -> None:
        samples, rate = self._decode_mp3(mp3_bytes)
        if samples is None:
            path = Path(tempfile.gettempdir()) / "dto_tts.mp3"
            path.write_bytes(mp3_bytes)
            self._play_file_mp3(path)
            return
        if not HAS_AUDIO:
            return

        pa = pyaudio.PyAudio()
        try:
            play = samples.astype(np.float32)
            channels = 1
            kwargs = {
                "format": pyaudio.paFloat32,
                "channels": channels,
                "rate": rate,
                "output": True,
                "frames_per_buffer": 1024,
            }
            if self.output_device_index is not None:
                kwargs["output_device_index"] = self.output_device_index
                try:
                    info = pa.get_device_info_by_index(self.output_device_index)
                    out_ch = int(info.get("maxOutputChannels", 1))
                    if out_ch >= 2:
                        kwargs["channels"] = 2
                        play = np.column_stack([play, play])
                except Exception:
                    pass

            stream = pa.open(**kwargs)
            raw = play.reshape(-1).astype(np.float32).tobytes()
            chunk = 1024 * kwargs["channels"] * 4
            for i in range(0, len(raw), chunk):
                stream.write(raw[i : i + chunk])
            stream.stop_stream()
            stream.close()
        finally:
            pa.terminate()

    def _decode_mp3(self, mp3_bytes: bytes) -> tuple[np.ndarray | None, int]:
        try:
            import av
            container = av.open(io.BytesIO(mp3_bytes), format="mp3")
            frames = []
            rate = 24000
            for frame in container.decode(audio=0):
                rate = frame.sample_rate
                arr = frame.to_ndarray()
                if arr.ndim == 2:
                    arr = arr.mean(axis=0)
                frames.append(arr.astype(np.float32))
            if not frames:
                return None, rate
            audio = np.concatenate(frames)
            if np.max(np.abs(audio)) > 1.5:
                audio = audio / 32768.0
            return audio, rate
        except Exception as e:
            print(f"[tts] decode failed: {e}")
            return None, 24000

    def _play_file_mp3(self, path: Path) -> None:
        try:
            subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Add-Type -AssemblyName presentationCore; "
                    f"$p = New-Object System.Windows.Media.MediaPlayer; "
                    f'$p.Open([uri]"{path}"); $p.Play(); '
                    "while($p.Position -lt $p.NaturalDuration.TimeSpan){ Start-Sleep -Milliseconds 200 }",
                ],
                timeout=90,
                capture_output=True,
            )
        except Exception as e:
            print(f"[tts] play_file failed: {e}")

    def _fallback_sapi(self, text: str) -> None:
        """Windows SAPI — works offline, to default playback device."""
        safe = (
            text.replace("`", "")
            .replace('"', "'")
            .replace("\r", " ")
            .replace("\n", " ")
            [:500]
        )
        # Use System.Speech via PowerShell
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 0; "
            "try { "
            "  $voices = $s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo }; "
            "  $ru = $voices | Where-Object { $_.Culture.Name -like 'ru*' } | Select-Object -First 1; "
            "  if ($ru) { $s.SelectVoice($ru.Name) } "
            "} catch {}; "
            f"$s.Speak([string]@'\n{safe}\n'@)"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            timeout=90,
            capture_output=True,
        )
