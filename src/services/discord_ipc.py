"""Discord local IPC — detect voice channel via official Discord RPC API.

Docs: https://docs.discord.com/developers/topics/rpc
Uses named pipe discord-ipc-0..9 and GET_SELECTED_VOICE_CHANNEL.
"""

from __future__ import annotations

import json
import os
import struct
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

# Opcodes
OP_HANDSHAKE = 0
OP_FRAME = 1
OP_CLOSE = 2
OP_PING = 3
OP_PONG = 4


class DiscordIPC:
    """Connect to local Discord client over IPC and poll voice channel."""

    def __init__(
        self,
        client_id: str,
        on_voice_join: Callable[[dict], None] | None = None,
        on_voice_leave: Callable[[], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        token_path: Path | None = None,
        poll_seconds: float = 3.0,
    ):
        self.client_id = client_id
        self.on_voice_join = on_voice_join
        self.on_voice_leave = on_voice_leave
        self.on_status = on_status or (lambda _s: None)
        self.token_path = token_path or (Path(__file__).resolve().parent.parent.parent / "discord_token.json")
        self.poll_seconds = poll_seconds

        self._sock = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._in_voice = False
        self._channel: dict | None = None
        self.access_token: str | None = None
        self.connected = False

    def start(self) -> None:
        if not self.client_id or self.client_id == "YOUR_CLIENT_ID":
            self.on_status("Укажите discord_client_id в config.json (Discord Developer Portal)")
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="DiscordIPC")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._close()
        if self._thread:
            self._thread.join(timeout=3)
        self._thread = None

    @property
    def voice_channel(self) -> dict | None:
        return self._channel

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if not self._connect():
                    self.on_status("Discord не найден (запустите Discord)")
                    self._stop.wait(5)
                    continue

                self.connected = True
                self.on_status("Подключено к Discord IPC")

                if not self._ensure_auth():
                    # Without OAuth still try handshake-only commands; some builds allow it
                    self.on_status("Discord IPC: ограниченный режим (без OAuth). Поллинг канала...")

                while not self._stop.is_set() and self.connected:
                    channel = self._get_selected_voice_channel()
                    if channel and channel.get("id"):
                        if not self._in_voice or (self._channel or {}).get("id") != channel.get("id"):
                            self._in_voice = True
                            self._channel = channel
                            name = channel.get("name", "?")
                            self.on_status(f"В голосовом канале: {name}")
                            if self.on_voice_join:
                                self.on_voice_join(channel)
                    else:
                        if self._in_voice:
                            self._in_voice = False
                            self._channel = None
                            self.on_status("Вышли из голосового канала")
                            if self.on_voice_leave:
                                self.on_voice_leave()
                    self._stop.wait(self.poll_seconds)

            except Exception as e:
                self.connected = False
                self.on_status(f"Discord IPC ошибка: {e}")
                self._close()
                self._stop.wait(4)

        self._close()

    def _pipe_paths(self) -> list[str]:
        tmp = os.environ.get("TEMP", r"C:\Windows\Temp")
        # Discord creates \\.\pipe\discord-ipc-N — on Windows use that path
        paths = [rf"\\.\pipe\discord-ipc-{i}" for i in range(10)]
        # Some clients use TEMP
        paths += [os.path.join(tmp, f"discord-ipc-{i}") for i in range(10)]
        return paths

    def _connect(self) -> bool:
        self._close()
        import socket

        # Prefer AF_UNIX named pipes (Python 3.9+ on Windows)
        if hasattr(socket, "AF_UNIX"):
            for i in range(10):
                path = rf"\\.\pipe\discord-ipc-{i}"
                sock = None
                try:
                    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    sock.settimeout(2.0)
                    sock.connect(path)
                    self._sock = sock
                    self._handshake()
                    return True
                except Exception:
                    if sock:
                        try:
                            sock.close()
                        except Exception:
                            pass

        # Fallback: open pipe as binary file
        for i in range(10):
            pipe = rf"\\.\pipe\discord-ipc-{i}"
            try:
                f = open(pipe, "r+b", buffering=0)
                self._sock = _PipeFile(f)
                self._handshake()
                return True
            except Exception:
                continue
        return False

    def _handshake(self) -> None:
        payload = {"v": 1, "client_id": str(self.client_id)}
        self._send(OP_HANDSHAKE, payload)
        resp = self._recv()
        if not resp:
            raise RuntimeError("Нет ответа на HANDSHAKE")
        evt = resp.get("evt")
        if evt == "ERROR":
            raise RuntimeError(str(resp.get("data")))
        # READY event expected

    def _ensure_auth(self) -> bool:
        # Load cached token
        if self.token_path.exists():
            try:
                data = json.loads(self.token_path.read_text(encoding="utf-8"))
                self.access_token = data.get("access_token")
            except Exception:
                pass

        if self.access_token:
            ok = self._authenticate(self.access_token)
            if ok:
                return True

        # AUTHORIZE — Discord client shows prompt to user
        code = self._authorize()
        if not code:
            return False
        # Without client_secret we can't exchange code via HTTPS easily.
        # Discord RPC AUTHENTICATE expects access_token from OAuth2 token endpoint.
        # For apps that only need local detection, try using code as token (won't work).
        # Store authorize code and instruct user — OR use APPLICATION with public client.
        self.on_status(
            "Discord запросил авторизацию. Добавьте discord_client_secret в config "
            "или используйте режим без OAuth (детекция ограниченная)."
        )
        return False

    def _authorize(self) -> str | None:
        nonce = str(uuid.uuid4())
        self._send(OP_FRAME, {
            "cmd": "AUTHORIZE",
            "args": {
                "client_id": str(self.client_id),
                "scopes": ["rpc", "rpc.voice.read"],
            },
            "nonce": nonce,
        })
        # Wait for response (user must click Allow in Discord)
        for _ in range(60):
            resp = self._recv(timeout=2)
            if not resp:
                continue
            if resp.get("nonce") == nonce:
                if resp.get("evt") == "ERROR":
                    self.on_status(f"AUTHORIZE ошибка: {resp.get('data')}")
                    return None
                data = resp.get("data") or {}
                return data.get("code")
        return None

    def _authenticate(self, token: str) -> bool:
        nonce = str(uuid.uuid4())
        self._send(OP_FRAME, {
            "cmd": "AUTHENTICATE",
            "args": {"access_token": token},
            "nonce": nonce,
        })
        resp = self._recv(timeout=5)
        if resp and resp.get("cmd") == "AUTHENTICATE" and resp.get("evt") != "ERROR":
            return True
        return False

    def _get_selected_voice_channel(self) -> dict | None:
        nonce = str(uuid.uuid4())
        self._send(OP_FRAME, {
            "cmd": "GET_SELECTED_VOICE_CHANNEL",
            "args": {},
            "nonce": nonce,
        })
        for _ in range(5):
            resp = self._recv(timeout=2)
            if not resp:
                continue
            if resp.get("nonce") == nonce:
                if resp.get("evt") == "ERROR":
                    # Not authorized — try without auth fails often
                    return None
                data = resp.get("data")
                return data if isinstance(data, dict) else None
            # Ignore unrelated events
        return None

    def _send(self, op: int, payload: dict) -> None:
        data = json.dumps(payload).encode("utf-8")
        header = struct.pack("<II", op, len(data))
        self._sock.sendall(header + data)

    def _recv(self, timeout: float = 2.0) -> dict | None:
        self._sock.settimeout(timeout)
        try:
            header = self._recvexact(8)
            if not header:
                return None
            op, length = struct.unpack("<II", header)
            body = self._recvexact(length)
            if not body:
                return None
            if op == OP_PING:
                self._send(OP_PONG, json.loads(body))
                return self._recv(timeout)
            if op == OP_CLOSE:
                self.connected = False
                return None
            return json.loads(body.decode("utf-8"))
        except Exception:
            return None

    def _recvexact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self._sock.recv(n - len(buf))
            if not chunk:
                return b""
            buf += chunk
        return buf

    def _close(self) -> None:
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
        self._sock = None
        self.connected = False


class _PipeFile:
    """Adapter for Windows named pipe opened as file."""

    def __init__(self, f):
        self._f = f
        self._timeout = 2.0

    def sendall(self, data: bytes) -> None:
        self._f.write(data)
        self._f.flush()

    def recv(self, n: int) -> bytes:
        return self._f.read(n)

    def settimeout(self, t: float) -> None:
        self._timeout = t

    def close(self) -> None:
        try:
            self._f.close()
        except Exception:
            pass


class DiscordVoiceWatcher:
    """
    Hybrid watcher:
    1) Discord IPC GET_SELECTED_VOICE_CHANNEL (official RPC)
    2) Fallback: window title / process hint when IPC unavailable
    """

    def __init__(
        self,
        client_id: str,
        on_voice_join: Callable[[dict], None] | None = None,
        on_voice_leave: Callable[[], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        poll_seconds: float = 3.0,
    ):
        self.on_voice_join = on_voice_join
        self.on_voice_leave = on_voice_leave
        self.on_status = on_status or (lambda _s: None)
        self._ipc = DiscordIPC(
            client_id=client_id,
            on_voice_join=on_voice_join,
            on_voice_leave=on_voice_leave,
            on_status=on_status,
            poll_seconds=poll_seconds,
        )
        self._stop = threading.Event()
        self._fallback_thread: threading.Thread | None = None
        self._fallback_in_voice = False

    def start(self) -> None:
        client_id = (self._ipc.client_id or "").strip()
        if client_id and client_id not in ("0", "YOUR_CLIENT_ID"):
            self._ipc.start()
        else:
            self.on_status("нет Application ID — только UI-детект голосового канала")
        self._stop.clear()
        self._fallback_thread = threading.Thread(target=self._fallback_loop, daemon=True)
        self._fallback_thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._ipc.stop()
        if self._fallback_thread:
            self._fallback_thread.join(timeout=2)

    def _fallback_loop(self) -> None:
        """Detect Discord voice via UI Automation / window hints when IPC has no channel."""
        while not self._stop.is_set():
            if self._ipc.voice_channel:
                self._stop.wait(5)
                continue
            in_voice = self._detect_discord_voice_ui()
            if in_voice and not self._fallback_in_voice:
                self._fallback_in_voice = True
                self.on_status("Discord: голосовой канал (UI-детект)")
                if self.on_voice_join:
                    self.on_voice_join({"id": "ui", "name": "Discord Voice"})
            elif not in_voice and self._fallback_in_voice:
                self._fallback_in_voice = False
                if self.on_voice_leave:
                    self.on_voice_leave()
            self._stop.wait(4)

    def _detect_discord_voice_ui(self) -> bool:
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            found = {"voice": False}

            @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
            def enum_proc(hwnd, _lparam):
                if not user32.IsWindowVisible(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length < 3:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.lower()
                # Discord window titles rarely say "voice"; check class
                cls = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, cls, 256)
                if "discord" in title and ("voice" in title or "голосовой" in title):
                    found["voice"] = True
                    return False
                return True

            user32.EnumWindows(enum_proc, 0)

            # Also check UIA for "Disconnect" / "Отключиться" button in Discord
            try:
                import uiautomation as auto
                root = auto.GetRootControl()
                for win in root.GetChildren():
                    name = (win.Name or "").lower()
                    if "discord" not in name:
                        continue
                    # Search for disconnect button text
                    for btn in win.GetChildren():
                        bn = (btn.Name or "").lower()
                        if "disconnect" in bn or "отключ" in bn or "leave" in bn:
                            found["voice"] = True
                            break
            except Exception:
                pass

            return found["voice"]
        except Exception:
            return False
