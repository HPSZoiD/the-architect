"""Push-to-talk triggers (P2-T4).

A global Windows hotkey is the primary trigger; terminal ENTER is the
always-available fallback. Both are press-to-start: after the trigger the
utterance ends when the VAD detects silence.
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
import threading
from abc import ABC, abstractmethod
from typing import Any

from architect.core.logging_setup import get_logger

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000


class PushToTalkError(Exception):
    """Raised when a push-to-talk trigger cannot be registered."""


class PushToTalk(ABC):
    @abstractmethod
    async def start(self) -> None:
        """Begin listening for the trigger."""

    @abstractmethod
    async def wait(self) -> None:
        """Block until the user triggers push-to-talk."""

    @abstractmethod
    async def stop(self) -> None:
        """Stop listening and unblock any waiter."""


class EventPushToTalk(PushToTalk):
    """Test/in-process trigger driven by :meth:`trigger` or another task."""

    def __init__(self) -> None:
        self._event = asyncio.Event()

    def trigger(self) -> None:
        self._event.set()

    async def start(self) -> None:
        return None

    async def wait(self) -> None:
        await self._event.wait()
        self._event.clear()

    async def stop(self) -> None:
        self._event.set()


class StdinPushToTalk(PushToTalk):
    """Press ENTER in the terminal to start listening."""

    def __init__(self) -> None:
        self._event = asyncio.Event()
        self._thread: threading.Thread | None = None
        self._stopped = False
        self._logger = get_logger("audio.ptt")

    async def start(self) -> None:
        if self._thread is not None:
            return
        loop = asyncio.get_running_loop()

        def reader() -> None:
            while not self._stopped:
                try:
                    input()
                except (EOFError, KeyboardInterrupt):
                    return
                loop.call_soon_threadsafe(self._event.set)

        self._thread = threading.Thread(target=reader, name="ptt-stdin", daemon=True)
        self._thread.start()

    async def wait(self) -> None:
        await self._event.wait()
        self._event.clear()

    async def stop(self) -> None:
        self._stopped = True
        self._event.set()


def parse_hotkey(value: str) -> tuple[int, int]:
    """Return (modifiers, virtual-key code) for a string like `ctrl+alt+space`."""
    parts = [part.strip().lower() for part in value.split("+") if part.strip()]
    if not parts:
        raise PushToTalkError("Hotkey is empty")

    modifiers = MOD_NOREPEAT
    key: str | None = None
    for part in parts:
        if part in {"ctrl", "control"}:
            modifiers |= MOD_CONTROL
        elif part == "alt":
            modifiers |= MOD_ALT
        elif part == "shift":
            modifiers |= MOD_SHIFT
        elif part in {"win", "windows", "meta"}:
            modifiers |= MOD_WIN
        else:
            if key is not None:
                raise PushToTalkError(f"Hotkey '{value}' has more than one non-modifier key")
            key = part

    if key is None:
        raise PushToTalkError(f"Hotkey '{value}' has no non-modifier key")

    virtual_key = _virtual_key(key)
    if virtual_key is None:
        raise PushToTalkError(f"Unsupported hotkey key '{key}'")
    return modifiers, virtual_key


def _virtual_key(key: str) -> int | None:
    special = {
        "space": 0x20,
        "enter": 0x0D,
        "return": 0x0D,
        "tab": 0x09,
        "esc": 0x1B,
        "escape": 0x1B,
        "backspace": 0x08,
        "pause": 0x13,
        "insert": 0x2D,
        "delete": 0x2E,
        "home": 0x24,
        "end": 0x23,
        "pageup": 0x21,
        "pagedown": 0x22,
        "up": 0x26,
        "down": 0x28,
        "left": 0x25,
        "right": 0x27,
    }
    if key in special:
        return special[key]
    if len(key) == 1 and key.isalnum():
        return ord(key.upper())
    if key.startswith("f") and key[1:].isdigit():
        number = int(key[1:])
        if 1 <= number <= 24:
            return 0x70 + number - 1
    return None


class GlobalHotkeyPushToTalk(PushToTalk):
    """Windows global hotkey listener implemented with ctypes message loop."""

    def __init__(self, hotkey: str = "ctrl+alt+space") -> None:
        self.hotkey = hotkey
        self._event = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._error: BaseException | None = None
        self._thread_id: int | None = None
        self._logger = get_logger("audio.ptt")

    async def start(self) -> None:
        if sys.platform != "win32":
            raise PushToTalkError("Global hotkeys are only implemented on Windows")
        if self._thread is not None:
            return
        self._loop = asyncio.get_running_loop()
        self._thread = threading.Thread(
            target=self._run,
            name="ptt-global-hotkey",
            daemon=True,
        )
        self._thread.start()
        await asyncio.to_thread(self._ready.wait, 3.0)
        if self._error is not None:
            raise PushToTalkError(f"Could not register hotkey '{self.hotkey}': {self._error}")
        if not self._ready.is_set():
            raise PushToTalkError("Timed out while registering the global hotkey")

    def _run(self) -> None:
        import ctypes
        from ctypes import wintypes

        try:
            modifiers, virtual_key = parse_hotkey(self.hotkey)
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            if not user32.RegisterHotKey(None, 1, modifiers, virtual_key):
                raise OSError("RegisterHotKey failed (already in use?)")
            self._thread_id = int(kernel32.GetCurrentThreadId())
            self._ready.set()
            message = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == WM_HOTKEY and self._loop is not None:
                    self._loop.call_soon_threadsafe(self._event.set)
            user32.UnregisterHotKey(None, 1)
        except BaseException as exc:
            self._error = exc
            self._ready.set()

    async def wait(self) -> None:
        await self._event.wait()
        self._event.clear()

    async def stop(self) -> None:
        self._event.set()
        thread_id = self._thread_id
        if thread_id is not None:
            with contextlib.suppress(Exception):
                import ctypes

                ctypes.windll.user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(self._thread.join, 1.0)
            self._thread = None


def build_push_to_talk(config: Any) -> PushToTalk | None:
    """Create the configured trigger; returns None when disabled."""
    if not config.enabled:
        return None
    if config.use_global_hotkey and sys.platform == "win32":
        return GlobalHotkeyPushToTalk(config.hotkey)
    return StdinPushToTalk()
