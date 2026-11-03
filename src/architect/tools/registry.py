"""Tool registry and argument validation (P1-T5)."""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from architect.core.logging_setup import get_logger
from architect.tools.base import (
    Tool,
    ToolError,
    ToolExecutionError,
    ToolValidationError,
    UnknownToolError,
)
from architect.tools.schema import SchemaError, validate_instance


class ToolRegistry:
    """Holds tools and validates arguments before execution."""

    def __init__(self, tools: Iterable[Tool] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        self._logger = get_logger("tools.registry")
        for tool in tools or ():
            self.register(tool)

    def register(self, tool: Tool) -> Tool:
        if not tool.name:
            raise ValueError("A tool must define a non-empty name.")
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered.")
        self._tools[tool.name] = tool
        return tool

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise UnknownToolError(f"Unknown tool '{name}'.") from exc

    def list_tools(self) -> list[Tool]:
        return list(self._tools.values())

    def schemas(self) -> list[dict[str, Any]]:
        return [tool.to_openai_schema() for tool in self._tools.values()]

    async def execute(self, name: str, args: dict[str, Any]) -> str:
        tool = self.get(name)
        try:
            validate_instance(args, tool.parameters)
        except SchemaError as exc:
            raise ToolValidationError(f"Invalid arguments for '{name}': {exc}") from exc

        self._logger.info(
            "tool call",
            extra={
                "event": "tool_call",
                "detail": {"tool": name, "risk_level": tool.risk_level.value},
            },
        )
        try:
            result = await tool.run(args)
        except ToolError:
            raise
        except Exception as exc:
            raise ToolExecutionError(f"Tool '{name}' failed: {type(exc).__name__}: {exc}") from exc

        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False, default=str)
