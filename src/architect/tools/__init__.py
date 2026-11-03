"""Tools exposed to the LLM (P1-T5, P3-T1)."""

from architect.tools.base import (
    ConfirmationDeniedError,
    ConfirmationTimeoutError,
    DangerousToolDisabledError,
    PermissionDeniedError,
    RiskLevel,
    Tool,
    ToolError,
    ToolExecutionError,
    ToolValidationError,
    UnknownToolError,
)
from architect.tools.builtin import EchoTool, GetTimeTool, default_registry
from architect.tools.permissions import AuditLogger, PermissionManager
from architect.tools.registry import ToolRegistry

__all__ = [
    "AuditLogger",
    "ConfirmationDeniedError",
    "ConfirmationTimeoutError",
    "DangerousToolDisabledError",
    "EchoTool",
    "GetTimeTool",
    "PermissionDeniedError",
    "PermissionManager",
    "RiskLevel",
    "Tool",
    "ToolError",
    "ToolExecutionError",
    "ToolRegistry",
    "ToolValidationError",
    "UnknownToolError",
    "default_registry",
]
