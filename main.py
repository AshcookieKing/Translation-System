"""Discord Translate Overlay — entrypoint.

CRITICAL: faster-whisper/ctranslate2 MUST be loaded BEFORE QApplication,
otherwise Windows Access Violation (0xC0000005) crash.
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

# Threading / OpenMP — reduce native crashes with Qt
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("CT2_FORCE_CPU_ISA", "GENERIC")

# Frozen builds: import numpy once early to avoid
# "cannot load module more than once per process"
if getattr(sys, "frozen", False):
    try:
        import numpy  # noqa: F401
    except Exception:
        pass

LOG_PATH = (
    Path(sys.executable).resolve().parent / "crash.log"
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent / "crash.log"
)


def _log(msg: str) -> None:
    print(msg, flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass


def _excepthook(exc_type, exc, tb) -> None:
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    _log("UNCAUGHT:\n" + text)


def preload_whisper(model_name: str = "tiny") -> bool:
    """Load ctranslate2 model before any Qt imports."""
    try:
        _log(f"[boot] Preloading Whisper '{model_name}' (before Qt)...")
        from src.services.speech_to_text import set_model, _get_model

        set_model(model_name)
        _get_model()
        _log("[boot] Whisper ready")
        return True
    except Exception as e:
        _log(f"[boot] Whisper preload failed (voice STT disabled): {e}")
        return False


def main() -> int:
    sys.excepthook = _excepthook
    try:
        LOG_PATH.write_text("", encoding="utf-8")
    except Exception:
        pass

    from src.config import load_config

    cfg = load_config()
    model_name = cfg.get("whisper_model", "tiny") or "tiny"
    whisper_ok = preload_whisper(model_name)

    # Import Qt / app ONLY after whisper preload
    from main_app import run_app

    return run_app(whisper_ok=whisper_ok)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        _log("FATAL:\n" + traceback.format_exc())
        raise
