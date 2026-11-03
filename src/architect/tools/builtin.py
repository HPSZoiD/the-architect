"""Harmless built-in tools used to exercise the agent loop (P1-T5, P3)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

from architect.tools.base import RiskLevel, Tool
from architect.tools.permissions import PermissionManager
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


def default_registry(
    *,
    settings: Any = None,
    permissions: PermissionManager | None = None,
    reminder_service: Any = None,
    fact_store: Any = None,
    note_index: Any = None,
    journal_dir: str | Path = "~/Journal",
) -> ToolRegistry:
    """Build the default tool registry with all available tools configured."""
    if settings is not None:
        if permissions is None:
            permissions = PermissionManager(
                paths_config=settings.paths,
                security_config=settings.security,
            )
        if reminder_service is None:
            from architect.scheduler.service import ReminderService

            reminder_service = ReminderService()
        if fact_store is None:
            from architect.memory.facts import FactStore

            fact_store = FactStore()
        if note_index is None:
            from architect.memory.index import NoteIndex

            note_index = NoteIndex()
        journal_dir = settings.paths.journal_dir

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

    if fact_store is not None:
        from architect.tools.memory import ForgetFactTool, ListFactsTool, RememberFactTool

        tools.extend(
            [
                RememberFactTool(fact_store),
                ForgetFactTool(fact_store),
                ListFactsTool(fact_store),
            ]
        )

    if note_index is not None:
        from architect.tools.notes import SearchNotesTool

        tools.append(SearchNotesTool(note_index, permissions=permissions))

    if permissions is not None:
        from architect.tools.apps import OpenAppTool
        from architect.tools.files import ListDirTool, ReadFileTool, WriteFileTool
        from architect.tools.journal import JournalAppendTool, JournalReadTool

        tools.extend(
            [
                ReadFileTool(permissions),
                WriteFileTool(permissions),
                ListDirTool(permissions),
                OpenAppTool(permissions),
                JournalAppendTool(journal_dir=journal_dir, permissions=permissions),
                JournalReadTool(journal_dir=journal_dir, permissions=permissions),
            ]
        )

    return ToolRegistry(tools, permissions=permissions)
