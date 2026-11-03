"""Reminder tools for LLM agent integration (P3-T5)."""

from __future__ import annotations

from typing import Any, ClassVar

from architect.scheduler.service import ReminderService
from architect.scheduler.time_parse import TimeParseError
from architect.tools.base import RiskLevel, Tool, ToolExecutionError


class SetReminderTool(Tool):
    name: ClassVar[str] = "set_reminder"
    description: ClassVar[str] = (
        "Schedule a reminder. Specify the time using a natural expression "
        "(e.g. 'in 20 minutes', '4 PM', 'tomorrow at 9 am', 'tonight') or ISO format."
    )
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "when": {
                "type": "string",
                "description": "When to fire the reminder (e.g. 'in 15 minutes', '4 PM', 'tomorrow 9 am').",
            },
            "message": {
                "type": "string",
                "description": "What to remind the user about.",
            },
        },
        "required": ["when", "message"],
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.CONFIRM

    def __init__(self, service: ReminderService) -> None:
        self.service = service

    async def run(self, args: dict[str, Any]) -> str:
        when = str(args.get("when", ""))
        message = str(args.get("message", ""))
        try:
            reminder = self.service.set_reminder(when, message)
            return reminder.format_tts()
        except TimeParseError as exc:
            raise ToolExecutionError(f"Cannot schedule reminder: {exc}") from exc
        except Exception as exc:
            raise ToolExecutionError(f"Failed to set reminder: {exc}") from exc


class ListRemindersTool(Tool):
    name: ClassVar[str] = "list_reminders"
    description: ClassVar[str] = "List all pending upcoming reminders."
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {},
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.SAFE

    def __init__(self, service: ReminderService) -> None:
        self.service = service

    async def run(self, args: dict[str, Any]) -> str:
        del args
        reminders = self.service.list_reminders()
        if not reminders:
            return "You have no upcoming reminders."
        lines = [r.format_listing() for r in reminders]
        return f"Upcoming reminders ({len(reminders)}):\n" + "\n".join(lines)


class CancelReminderTool(Tool):
    name: ClassVar[str] = "cancel_reminder"
    description: ClassVar[str] = "Cancel an existing scheduled reminder using its ID."
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "id": {
                "type": "string",
                "description": "The reminder ID to cancel.",
            },
        },
        "required": ["id"],
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.CONFIRM

    def __init__(self, service: ReminderService) -> None:
        self.service = service

    async def run(self, args: dict[str, Any]) -> str:
        rid = str(args.get("id", "")).strip()
        if not rid:
            raise ToolExecutionError("Reminder ID cannot be empty.")
        ok = self.service.cancel_reminder(rid)
        if not ok:
            return f"No active reminder found with ID '{rid}'."
        return f"Reminder '{rid}' has been cancelled."
