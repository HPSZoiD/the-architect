"""Tool base types (P1-T5)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any, ClassVar


class RiskLevel(StrEnum):
    SAFE = "safe"
    CONFIRM = "confirm"
    DANGEROUS = "dangerous"


class ToolError(Exception):
    """Base class for tool failures that are safe to report to the model."""


class UnknownToolError(ToolError):
    pass


class ToolValidationError(ToolError):
    pass


class ToolExecutionError(ToolError):
    pass


class PermissionDeniedError(ToolError):
    """Raised when an operation violates sandbox or permission policies."""


class ConfirmationDeniedError(PermissionDeniedError):
    """Raised when the user denies confirmation for a tool."""


class ConfirmationTimeoutError(PermissionDeniedError):
    """Raised when confirmation times out without an answer."""


class DangerousToolDisabledError(PermissionDeniedError):
    """Raised when a dangerous tool is invoked but disabled in configuration."""


class Tool(ABC):
    """A callable capability exposed to the LLM.

    `parameters` is a JSON Schema object. The registry validates arguments
    against it before `run()` is called.
    """

    name: ClassVar[str] = ""
    description: ClassVar[str] = ""
    parameters: ClassVar[dict[str, Any]] = {"type": "object", "properties": {}}
    risk_level: ClassVar[RiskLevel] = RiskLevel.SAFE
    returns_untrusted: ClassVar[bool] = False

    @abstractmethod
    async def run(self, args: dict[str, Any]) -> Any:
        """Execute the tool and return a string (or JSON-serializable) result."""

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }
