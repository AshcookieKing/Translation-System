"""Capture text under cursor — UIA + Windows OCR (no Tesseract required)."""

from __future__ import annotations

import asyncio
import ctypes
import tempfile
from ctypes import wintypes
from pathlib import Path

import mss
from PIL import Image, ImageOps, ImageFilter

try:
    import uiautomation as auto
    HAS_UIA = True
except ImportError:
    HAS_UIA = False

try:
    import pytesseract
    HAS_TESSERACT = True
    for candidate in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ):
        if Path(candidate).exists():
            pytesseract.pytesseract.tesseract_cmd = candidate
            break
except ImportError:
    HAS_TESSERACT = False

HAS_WINOCR = None  # lazy


def _winocr_available() -> bool:
    global HAS_WINOCR
    if HAS_WINOCR is not None:
        return HAS_WINOCR
    try:
        import winocr  # noqa: F401
        HAS_WINOCR = True
    except ImportError:
        HAS_WINOCR = False
    return HAS_WINOCR


def _get_cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def _grab_near_cursor(region_w: int = 560, region_h: int = 160) -> Image.Image | None:
    try:
        x, y = _get_cursor_pos()
        left = max(0, x - region_w // 4)
        top = max(0, y - region_h // 2)
        with mss.mss() as sct:
            shot = sct.grab({"left": left, "top": top, "width": region_w, "height": region_h})
            return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    except Exception:
        return None


def capture_via_uia() -> str | None:
    if not HAS_UIA:
        return None
    try:
        x, y = _get_cursor_pos()
        element = auto.ControlFromPoint(x, y)
        if not element:
            return None

        parts: list[str] = []
        junk = {
            "discord", "minimize", "close", "settings", "настройки",
            "chrome legacy window", "desktop", "pane", "group",
        }

        def collect(ctrl, depth=0):
            if depth > 3:
                return
            try:
                name = (ctrl.Name or "").strip()
                if name and len(name) >= 2 and name.lower() not in junk:
                    if "legacy window" not in name.lower():
                        parts.append(name)
            except Exception:
                pass
            try:
                vp = ctrl.GetValuePattern()
                if vp:
                    val = (vp.Value or "").strip()
                    if val:
                        parts.append(val)
            except Exception:
                pass
            try:
                tp = ctrl.GetTextPattern()
                if tp and tp.DocumentRange:
                    txt = (tp.DocumentRange.GetText(-1) or "").strip()
                    if txt:
                        parts.append(txt)
            except Exception:
                pass
            if depth < 2:
                try:
                    for child in ctrl.GetChildren()[:10]:
                        collect(child, depth + 1)
                except Exception:
                    pass

        collect(element)
        try:
            parent = element.GetParentControl()
            if parent:
                collect(parent, 0)
        except Exception:
            pass

        if parts:
            parts = sorted(set(parts), key=len, reverse=True)
            best = parts[0]
            if best.lower() not in junk and len(best) >= 2:
                return best
    except Exception:
        pass
    return None


def capture_via_windows_ocr() -> str | None:
    """Built-in Windows 10/11 OCR — works without Tesseract."""
    img = _grab_near_cursor()
    if img is None:
        return None

    gray = ImageOps.autocontrast(ImageOps.grayscale(img))
    gray = gray.resize((gray.width * 2, gray.height * 2), Image.Resampling.LANCZOS)

    if _winocr_available():
        try:
            import winocr

            result = None
            if hasattr(winocr, "recognize_pil_sync"):
                result = winocr.recognize_pil_sync(gray, lang="en")
            else:
                async def _run():
                    op = winocr.recognize_pil(gray, lang="en")
                    if hasattr(winocr, "to_coroutine"):
                        return await winocr.to_coroutine(op)
                    return await op

                try:
                    result = asyncio.run(_run())
                except Exception:
                    loop = asyncio.new_event_loop()
                    try:
                        result = loop.run_until_complete(_run())
                    finally:
                        loop.close()

            text = None
            if isinstance(result, dict):
                text = result.get("text")
                if not text and result.get("lines"):
                    text = " ".join(
                        (ln.get("text") if isinstance(ln, dict) else getattr(ln, "text", ""))
                        for ln in result["lines"]
                    )
            else:
                text = getattr(result, "text", None)
                if not text and result is not None:
                    lines = getattr(result, "lines", None)
                    if lines:
                        text = " ".join(getattr(ln, "text", str(ln)) for ln in lines)
            if text and str(text).strip():
                return str(text).strip()
        except Exception as e:
            print(f"[winocr] {e}", flush=True)

    # PowerShell WinRT OCR fallback
    try:
        path = Path(tempfile.gettempdir()) / "dto_ocr.png"
        gray.convert("RGB").save(path)
        ps = (
            "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
            "$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]; "
            "$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]; "
            "$null = [Windows.Storage.StorageFile,Windows.Foundation,ContentType=WindowsRuntime]; "
            "function Await($WinRtTask,$ResultType){ "
            "  $asTask=[System.WindowsRuntimeSystemExtensions]::AsTask($WinRtTask); "
            "  $asTask.Wait(-1)|Out-Null; $asTask.Result }; "
            f"$file=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{path}')) ([Windows.Storage.StorageFile]); "
            "$stream=Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]); "
            "$decoder=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder]); "
            "$bitmap=Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]); "
            "$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('en')); "
            "if(-not $engine){$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()}; "
            "$result=Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult]); "
            "$result.Text"
        )
        import subprocess
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=12,
        )
        text = (r.stdout or "").strip()
        if text:
            return text
    except Exception as e:
        print(f"[winrt-ocr] {e}", flush=True)

    return None


def capture_via_tesseract() -> str | None:
    if not HAS_TESSERACT:
        return None
    img = _grab_near_cursor()
    if img is None:
        return None
    try:
        gray = ImageOps.autocontrast(ImageOps.grayscale(img))
        gray = gray.filter(ImageFilter.SHARPEN)
        gray = gray.resize((gray.width * 2, gray.height * 2), Image.Resampling.LANCZOS)
        text = pytesseract.image_to_string(gray, config="--psm 6 -l eng").strip()
        return text if len(text) >= 2 else None
    except Exception:
        return None


def get_text_under_cursor() -> str | None:
    junk = {
        "chrome legacy window", "discord", "desktop", "taskbar", "pane", "group",
    }
    text = capture_via_uia()
    if text:
        cleaned = text.strip()
        low = cleaned.lower()
        if len(cleaned) >= 2 and low not in junk and "legacy window" not in low:
            # Discord UIA often only gives useless short names — prefer OCR for real messages
            if len(cleaned) >= 12 or (" " in cleaned and len(cleaned) >= 5):
                return cleaned

    ocr = capture_via_windows_ocr() or capture_via_tesseract()
    if ocr:
        lines = [ln.strip() for ln in ocr.splitlines() if ln.strip()]
        joined = " ".join(lines).strip()
        if len(joined) >= 2:
            return joined

    if text and text.strip().lower() not in junk:
        return text.strip()
    return None
