import json
import sys
from pathlib import Path


def app_dir() -> Path:
    """Folder next to exe (frozen) or project root (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


CONFIG_PATH = app_dir() / "config.json"

DEFAULTS = {
    "source_lang": "en",
    "target_lang": "ru",
    "typing_source_lang": "ru",
    "typing_target_lang": "en",
    "hover_enabled": True,
    "hover_hotkey": "<ctrl>+<shift>+t",
    "realtime_typing": False,
    "voice_enabled": False,
    "voice_device_index": None,
    "voice_realtime": True,
    "tts_enabled": True,
    "tts_hover": False,
    "tts_device_index": None,
    "overlay_opacity": 0.92,
    "hover_poll_ms": 600,
    "voice_chunk_seconds": 2.5,
    "whisper_model": "tiny",
    "overlay_position": {"x": 100, "y": 100},
    "voice_chat_position": {"x": 900, "y": 120},
    "click_through_hover": False,
    "auto_open_voice_chat": True,
    "auto_listen_on_voice": True,
    "discord_client_id": "",
    "inplace_enabled": True,
    "inplace_bind": "<f8>",
}


def load_config() -> dict:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        merged = {**DEFAULTS, **data}
        return merged
    return DEFAULTS.copy()


def save_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
