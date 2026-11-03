"""Tool registry and argument validation (P1-T5, P3-T1)."""

from __future__ import annotations

import json
import time
from collections.abc import Iterable
from typing import Any

from architect.core.logging_setup import get_logger
from architect.tools.base import (
    ConfirmationDeniedError,
    ConfirmationTimeoutError,
    DangerousToolDisabledError,
    PermissionDeniedError,
    Tool,
    ToolError,
    ToolExecutionError,
    ToolValidationError,
    UnknownToolError,
)
from architect.tools.permissions import ConfirmCallback, PermissionManager
from architect.tools.schema import SchemaError, validate_instance


class ToolRegistry:
    """Holds tools, validates arguments, checks permissions, and audits calls."""

    def __init__(
        self,
        tools: Iterable[Tool] | None = None,
        *,
        permissions: PermissionManager | None = None,
    ) -> None:
        self._tools: dict[str, Tool] = {}
        self.permissions = permissions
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

    async def execute(
        self,
        name: str,
        args: dict[str, Any],
        *,
        untrusted_context: bool = False,
        confirm_fn: ConfirmCallback | None = None,
    ) -> str:
        tool = self.get(name)
        try:
            validate_instance(args, tool.parameters)
        except SchemaError as exc:
            raise ToolValidationError(f"Invalid arguments for '{name}': {exc}") from exc

        approval = "auto"
        if self.permissions is not None:
            try:
                approval = await self.permissions.authorize(
                    tool,
                    args,
                    untrusted_context=untrusted_context,
                    confirm_fn=confirm_fn,
                )
            except DangerousToolDisabledError as exc:
                self.permissions.audit.log(
                    tool=name,
                    args=args,
                    risk_level=tool.risk_level.value,
                    approval="disabled",
                    status="denied",
                    error=str(exc),
                )
                raise
            except (
                ConfirmationDeniedError,
                ConfirmationTimeoutError,
                PermissionDeniedError,
            ) as exc:
                self.permissions.audit.log(
                    tool=name,
                    args=args,
                    risk_level=tool.risk_level.value,
                    approval="denied",
                    status="denied",
                    error=str(exc),
                )
                raise

        self._logger.info(
            "tool call",
            extra={
                "event": "tool_call",
                "detail": {"tool": name, "risk_level": tool.risk_level.value, "approval": approval},
            },
        )

        start = time.perf_counter()
        try:
            result = await tool.run(args)
        except ToolError as exc:
            if self.permissions is not None:
                self.permissions.audit.log(
                    tool=name,
                    args=args,
                    risk_level=tool.risk_level.value,
                    approval=approval,
                    status="error",
                    duration_ms=(time.perf_counter() - start) * 1000,
                    error=str(exc),
                )
            raise
        except Exception as exc:
            err_msg = f"Tool '{name}' failed: {type(exc).__name__}: {exc}"
            if self.permissions is not None:
                self.permissions.audit.log(
                    tool=name,
                    args=args,
                    risk_level=tool.risk_level.value,
                    approval=approval,
                    status="error",
                    duration_ms=(time.perf_counter() - start) * 1000,
                    error=err_msg,
                )
            raise ToolExecutionError(err_msg) from exc

        duration_ms = (time.perf_counter() - start) * 1000
        result_str = (
            result
            if isinstance(result, str)
            else json.dumps(result, ensure_ascii=False, default=str)
        )

        if self.permissions is not None:
            self.permissions.audit.log(
                tool=name,
                args=args,
                risk_level=tool.risk_level.value,
                approval=approval,
                status="success",
                duration_ms=duration_ms,
                result=result_str,
            )

        return result_str
