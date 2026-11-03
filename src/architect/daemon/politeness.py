"""Politeness controls: media pausing, skip/resume, and notification delivery (P5-T6, P5-T7)."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable
from typing import Any

from architect.core.logging_setup import get_logger
from architect.scheduler.delivery import show_system_notification

logger = get_logger("daemon.politeness")

VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002


def toggle_system_media() -> bool:
    """Send OS media play/pause key event."""
    if sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            # Key down
            user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 0, 0)
            # Key up
            user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, KEYEVENTF_KEYUP, 0)
            return True
        except Exception as exc:
            logger.debug(f"Media key simulation failed: {exc}")
            return False
    return False


class BriefingPlaybackController:
    """Manages audio delivery of briefing with polite media pausing and instant skip."""

    def __init__(
        self,
        *,
        speak_fn: Callable[[str], Any] | None = None,
        pause_media_enabled: bool = True,
        fallback_to_notification: bool = True,
    ) -> None:
        self.speak_fn = speak_fn
        self.pause_media_enabled = pause_media_enabled
        self.fallback_to_notification = fallback_to_notification
        self.is_speaking = False
        self._skip_event = asyncio.Event()

    def skip(self) -> None:
        """Interrupt and skip the currently playing briefing."""
        if self.is_speaking:
            logger.info("Briefing skipped by user request.")
            self._skip_event.set()

    async def deliver_briefing(
        self,
        script: str,
        *,
        audio_available: bool = True,
    ) -> bool:
        """Deliver morning briefing via audio (with politeness) or OS notification."""
        self._skip_event.clear()

        # If audio is unavailable or speaking is disabled, deliver as notification (P5-T7)
        if not audio_available or self.speak_fn is None:
            logger.info("Delivering briefing via OS desktop notification.")
            return show_system_notification("Morning Briefing — The Architect", script)

        media_paused = False
        if self.pause_media_enabled:
            media_paused = toggle_system_media()

        self.is_speaking = True
        try:
            # Dispatch spoken audio
            res = self.speak_fn(script)
            if asyncio.iscoroutine(res):
                # Await speech task while watching for skip
                speech_task = asyncio.create_task(res)
                skip_task = asyncio.create_task(self._skip_event.wait())

                _done, pending = await asyncio.wait(
                    [speech_task, skip_task],
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for t in pending:
                    t.cancel()

                if self._skip_event.is_set():
                    logger.info("Briefing audio playback cancelled early.")
                    return True

            return True
        except Exception as exc:
            logger.warning(f"Audio briefing delivery error: {exc}")
            if self.fallback_to_notification:
                show_system_notification("Morning Briefing", script)
            return False
        finally:
            self.is_speaking = False
            if media_paused:
                toggle_system_media()
