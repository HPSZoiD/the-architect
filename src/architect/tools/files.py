"""Sandboxed file operations (P3-T8). No delete operations in MVP."""

from __future__ import annotations

import datetime
from typing import Any, ClassVar

from architect.tools.base import RiskLevel, Tool, ToolExecutionError
from architect.tools.permissions import PermissionManager, delimit_untrusted_data


class ReadFileTool(Tool):
    name: ClassVar[str] = "read_file"
    description: ClassVar[str] = (
        "Read the contents of a text file inside an allowed sandbox directory."
    )
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Path to the file to read (must be inside allowed_paths).",
            },
        },
        "required": ["path"],
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.SAFE
    returns_untrusted: ClassVar[bool] = True

    def __init__(self, permissions: PermissionManager) -> None:
        self.permissions = permissions

    async def run(self, args: dict[str, Any]) -> str:
        raw_path = str(args.get("path", "")).strip()
        if not raw_path:
            raise ToolExecutionError("Path cannot be empty.")

        target = self.permissions.validate_path(raw_path)
        if not target.is_file():
            raise ToolExecutionError(f"File not found: '{raw_path}'")

        try:
            content = target.read_text(encoding="utf-8", errors="replace")
            # Bounded read to prevent prompt overflow
            if len(content) > 60_000:
                content = content[:60_000] + "\n... [TRUNCATED DUE TO SIZE] ..."
            return delimit_untrusted_data(content, source=str(target))
        except Exception as exc:
            raise ToolExecutionError(f"Failed to read file '{raw_path}': {exc}") from exc


class WriteFileTool(Tool):
    name: ClassVar[str] = "write_file"
    description: ClassVar[str] = (
        "Write or overwrite a text file inside an allowed sandbox directory. Requires confirmation."
    )
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Path to the file to write (must be inside allowed_paths).",
            },
            "content": {
                "type": "string",
                "description": "Text content to write into the file.",
            },
        },
        "required": ["path", "content"],
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.CONFIRM

    def __init__(self, permissions: PermissionManager) -> None:
        self.permissions = permissions

    async def run(self, args: dict[str, Any]) -> str:
        raw_path = str(args.get("path", "")).strip()
        content = str(args.get("content", ""))
        if not raw_path:
            raise ToolExecutionError("Path cannot be empty.")

        target = self.permissions.validate_path(raw_path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            # Atomic write via temporary file
            tmp_target = target.with_suffix(target.suffix + ".tmp")
            tmp_target.write_text(content, encoding="utf-8")
            tmp_target.replace(target)
            return f"Successfully wrote {len(content)} characters to '{target.name}'."
        except Exception as exc:
            raise ToolExecutionError(f"Failed to write file '{raw_path}': {exc}") from exc


class ListDirTool(Tool):
    name: ClassVar[str] = "list_dir"
    description: ClassVar[str] = (
        "List files and subdirectories inside an allowed sandbox directory."
    )
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Directory path to list (must be inside allowed_paths).",
            },
        },
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.SAFE
    returns_untrusted: ClassVar[bool] = True

    def __init__(self, permissions: PermissionManager) -> None:
        self.permissions = permissions

    async def run(self, args: dict[str, Any]) -> str:
        raw_path = args.get("path")
        if raw_path:
            target = self.permissions.validate_path(str(raw_path).strip())
        else:
            if not self.permissions.allowed_paths:
                raise ToolExecutionError("No allowed sandbox directories configured.")
            target = self.permissions.allowed_paths[0]

        if not target.is_dir():
            raise ToolExecutionError(f"Path is not a directory: '{target}'")

        try:
            entries = []
            for item in sorted(target.iterdir()):
                kind = "DIR " if item.is_dir() else "FILE"
                size = item.stat().st_size if item.is_file() else 0
                mtime = datetime.datetime.fromtimestamp(
                    item.stat().st_mtime, tz=datetime.UTC
                ).strftime("%Y-%m-%d %H:%M")
                entries.append(f"{kind}  {size:>8} B  {mtime}  {item.name}")

            listing = "\n".join(entries) if entries else "(empty directory)"
            return delimit_untrusted_data(f"Contents of {target}:\n{listing}", source=str(target))
        except Exception as exc:
            raise ToolExecutionError(f"Failed to list directory '{target}': {exc}") from exc
