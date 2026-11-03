"""Journal tools for appending and reading daily notes (P3-T7)."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any, ClassVar

from architect.tools.base import RiskLevel, Tool, ToolExecutionError
from architect.tools.permissions import PermissionManager, delimit_untrusted_data


class JournalAppendTool(Tool):
    name: ClassVar[str] = "journal_append"
    description: ClassVar[str] = (
        "Append a timestamped entry to today's daily journal in Markdown format. "
        "Never overwrites existing entries."
    )
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "The thought, update, reflection, or note to record.",
                "minLength": 1,
            },
        },
        "required": ["text"],
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.CONFIRM

    def __init__(
        self,
        *,
        journal_dir: str | Path = "~/Journal",
        permissions: PermissionManager | None = None,
    ) -> None:
        self.journal_dir = Path(journal_dir).expanduser()
        self.permissions = permissions

    async def run(self, args: dict[str, Any]) -> str:
        text = str(args.get("text", "")).strip()
        if not text:
            raise ToolExecutionError("Journal entry text cannot be empty.")

        now = datetime.datetime.now().astimezone()
        date_str = now.strftime("%Y-%m-%d")
        time_str = now.strftime("%H:%M:%S")

        target_file = self.journal_dir / f"{date_str}.md"
        if self.permissions is not None:
            target_file = self.permissions.validate_path(target_file)

        target_file.parent.mkdir(parents=True, exist_ok=True)

        is_new = not target_file.exists() or target_file.stat().st_size == 0
        header = f"# {date_str}\n\n" if is_new else ""
        entry = f"{header}## {time_str}\n\n{text}\n\n"

        # Atomic append
        try:
            with target_file.open("a", encoding="utf-8") as f:
                f.write(entry)
                f.flush()
        except Exception as exc:
            raise ToolExecutionError(f"Failed to append to journal: {exc}") from exc

        return f"Journal entry recorded at {time_str} in {date_str}.md."


class JournalReadTool(Tool):
    name: ClassVar[str] = "journal_read"
    description: ClassVar[str] = "Read the journal entries for a given date (defaults to today)."
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "date": {
                "type": "string",
                "description": "The date to read in YYYY-MM-DD format (defaults to today).",
            },
        },
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.SAFE
    returns_untrusted: ClassVar[bool] = True

    def __init__(
        self,
        *,
        journal_dir: str | Path = "~/Journal",
        permissions: PermissionManager | None = None,
    ) -> None:
        self.journal_dir = Path(journal_dir).expanduser()
        self.permissions = permissions

    async def run(self, args: dict[str, Any]) -> str:
        raw_date = args.get("date")
        if raw_date:
            date_str = str(raw_date).strip()
            try:
                datetime.date.fromisoformat(date_str)
            except ValueError as exc:
                raise ToolExecutionError(
                    f"Invalid date format '{date_str}'. Expected YYYY-MM-DD."
                ) from exc
        else:
            date_str = datetime.datetime.now().astimezone().strftime("%Y-%m-%d")

        target_file = self.journal_dir / f"{date_str}.md"
        if self.permissions is not None:
            target_file = self.permissions.validate_path(target_file)

        if not target_file.exists():
            return f"No journal entries found for {date_str}."

        try:
            content = target_file.read_text(encoding="utf-8")
        except Exception as exc:
            raise ToolExecutionError(f"Could not read journal file: {exc}") from exc

        return delimit_untrusted_data(content, source=f"Journal/{date_str}.md")
