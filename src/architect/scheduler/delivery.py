"""Reminder delivery: notifications, audio alerting, and polite re-announcements (P3-T6)."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from collections.abc import Callable
from typing import Any

from architect.core.events import EventBus
from architect.core.logging_setup import get_logger

SpeakCallback = Callable[[str], Any]


def show_system_notification(title: str, message: str) -> bool:
    """Display an OS-native desktop notification without third-party dependencies."""
    logger = get_logger("scheduler.notify")
    if sys.platform == "win32":
        # PowerShell notification using Windows Runtime toast
        escaped_title = title.replace('"', '`"')
        escaped_msg = message.replace('"', '`"')
        ps_cmd = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
            "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
            f"$template.GetElementsByTagName('text')[0].AppendChild($template.CreateTextNode('{escaped_title}')) > $null; "
            f"$template.GetElementsByTagName('text')[1].AppendChild($template.CreateTextNode('{escaped_msg}')) > $null; "
            "$toast = [Windows.UI.Notifications.ToastNotification]::new($template); "
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('The Architect').Show($toast);"
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                capture_output=True,
                check=False,
                timeout=5,
            )
            return True
        except Exception as exc:
            logger.debug(f"PowerShell toast failed: {exc}")
            return False

    return False


class ReminderDelivery:
    """Handles polite announcement of reminders, OS notifications, and re-announcements."""

    def __init__(
        self,
        *,
        event_bus: EventBus | None = None,
        speak_fn: SpeakCallback | None = None,
        notify_fn: Callable[[str, str], bool] | None = None,
        reannounce_after_s: float = 60.0,
    ) -> None:
        self.bus = event_bus
        self.speak_fn = speak_fn
        self.notify_fn = notify_fn or show_system_notification
        self.reannounce_after_s = reannounce_after_s
        self.acknowledged_ids: set[str] = set()
        self._tasks: set[asyncio.Task[Any]] = set()
        self._logger = get_logger("scheduler.delivery")

    def acknowledge(self, reminder_id: str) -> None:
        self.acknowledged_ids.add(reminder_id)

    async def deliver(self, reminder_id: str, message: str) -> None:
        """Deliver a reminder through system notifications and spoken output."""
        self._logger.info("delivering reminder", extra={"id": reminder_id, "detail": message})

        # 1. Show OS desktop notification
        await asyncio.to_thread(self.notify_fn, "The Architect — Reminder", message)

        # 2. Spoken output if available
        spoken_text = f"Reminder: {message}"
        if self.speak_fn is not None:
            try:
                res = self.speak_fn(spoken_text)
                if asyncio.iscoroutine(res):
                    await res
            except Exception as exc:
                self._logger.warning("failed to speak reminder", extra={"error": str(exc)})

        # 3. Emit event on event bus
        if self.bus is not None:
            await self.bus.emit_async("reminder_fired", {"id": reminder_id, "message": message})

        # 4. Schedule polite re-announcement once if unacknowledged after timeout
        if self.reannounce_after_s > 0:
            task = asyncio.create_task(self._reannounce_if_unacknowledged(reminder_id, message))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _reannounce_if_unacknowledged(self, reminder_id: str, message: str) -> None:
        await asyncio.sleep(self.reannounce_after_s)
        if reminder_id not in self.acknowledged_ids:
            self._logger.info("re-announcing unacknowledged reminder", extra={"id": reminder_id})
            await asyncio.to_thread(
                self.notify_fn, "The Architect — Unacknowledged Reminder", message
            )
            if self.speak_fn is not None:
                try:
                    res = self.speak_fn(f"Still pending reminder: {message}")
                    if asyncio.iscoroutine(res):
                        await res
                except Exception:
                    pass
