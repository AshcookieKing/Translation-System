"""Read / write Discord message input reliably."""

from __future__ import annotations

import time
from typing import Callable


def read_focused_discord_text() -> str | None:
    try:
        import uiautomation as auto
    except ImportError:
        return None

    try:
        ctrl = auto.GetFocusedControl()
        if not ctrl:
            return None

        text = _extract(ctrl)
        if text is not None:
            return text

        # Parents
        p = ctrl
        for _ in range(5):
            try:
                p = p.GetParentControl()
            except Exception:
                break
            if not p:
                break
            text = _extract(p)
            if text is not None:
                return text
    except Exception as e:
        print(f"[discord_input] {e}", flush=True)
    return None


def _extract(ctrl) -> str | None:
    if not ctrl:
        return None
    try:
        ctype = (ctrl.ControlTypeName or "")
    except Exception:
        ctype = ""

    # ValuePattern
    try:
        vp = ctrl.GetValuePattern()
        if vp is not None:
            val = vp.Value
            if val is not None:
                # Strip BOM
                s = str(val).lstrip("\ufeff").strip()
                # Skip accessibility names that are channel labels only
                if s:
                    return s
                return ""  # empty field is valid
    except Exception:
        pass

    try:
        leg = ctrl.GetLegacyIAccessiblePattern()
        if leg is not None and hasattr(leg, "Value"):
            s = str(leg.Value or "").lstrip("\ufeff").strip()
            if s:
                return s
    except Exception:
        pass

    try:
        tp = ctrl.GetTextPattern()
        if tp and tp.DocumentRange:
            s = (tp.DocumentRange.GetText(-1) or "").lstrip("\ufeff").strip()
            # DocumentControl often returns whole chat — reject if huge / multi-message-looking
            if s and len(s) < 500 and ctype.lower() == "editcontrol":
                return s
    except Exception:
        pass

    try:
        name = (ctrl.Name or "").lstrip("\ufeff").strip()
        # "Message @User" is label — not content
        low = name.lower()
        if ctype and ctype.lower() == "editcontrol":
            if low.startswith("message") or low.startswith("написать") or "message #" in low:
                return ""  # empty composer with aria label
    except Exception:
        pass
    return None


def set_focused_discord_text(text: str) -> bool:
    """Try UIA SetValue on focused edit. Returns True if succeeded."""
    try:
        import uiautomation as auto
        ctrl = auto.GetFocusedControl()
        if not ctrl:
            return False
        for c in (ctrl, ctrl.GetParentControl() if ctrl else None):
            if not c:
                continue
            try:
                vp = c.GetValuePattern()
                if vp is not None:
                    vp.SetValue(text)
                    time.sleep(0.05)
                    # Verify
                    cur = (vp.Value or "").lstrip("\ufeff")
                    if text in cur or cur.strip() == text.strip():
                        return True
                    # Some Electron rebuilds silently ignore SetValue
            except Exception:
                pass
    except Exception as e:
        print(f"[discord_set] {e}", flush=True)
    return False


def copy_selection_via_keys(
    send_ctrl_a: Callable[[], None],
    send_ctrl_c: Callable[[], None],
    clipboard_get: Callable[[], str],
    clipboard_set: Callable[[str], None],
) -> str:
    marker = f"__DTO_MARK_{time.time_ns()}__"
    clipboard_set(marker)
    time.sleep(0.03)
    send_ctrl_a()
    time.sleep(0.06)
    send_ctrl_c()
    time.sleep(0.15)
    text = (clipboard_get() or "").strip()
    if text == marker:
        return ""
    return text
