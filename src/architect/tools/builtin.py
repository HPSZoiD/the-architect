"""Harmless built-in tools used to exercise the agent loop (P1-T5)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar

from architect.tools.base import RiskLevel, Tool
from architect.tools.registry import ToolRegistry


class GetTimeTool(Tool):
    name: ClassVar[str] = "get_time"
    description: ClassVar[str] = "Return the current local date and time in ISO 8601 format."
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {},
        "required": [],
        "additionalProperties": False,
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.SAFE

    async def run(self, args: dict[str, Any]) -> str:
        del args
        return datetime.now().astimezone().isoformat(timespec="seconds")


class EchoTool(Tool):
    name: ClassVar[str] = "echo"
    description: ClassVar[str] = "Repeat the provided text back verbatim. Useful for testing."
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "minLength": 1},
        },
        "required": ["text"],
        "additionalProperties": False,
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.SAFE

    async def run(self, args: dict[str, Any]) -> str:
        return str(args["text"])


def default_registry(reminder_service: Any = None) -> ToolRegistry:
    tools: list[Tool] = [GetTimeTool(), EchoTool()]
    if reminder_service is not None:
        from architect.tools.reminders import CancelReminderTool, ListRemindersTool, SetReminderTool

        tools.extend(
            [
                SetReminderTool(reminder_service),
                ListRemindersTool(reminder_service),
                CancelReminderTool(reminder_service),
            ]
        )
    return ToolRegistry(tools)
