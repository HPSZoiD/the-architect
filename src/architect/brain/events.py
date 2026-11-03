"""Normalized LLM event stream (P1-T2).

Every provider emits the same four event kinds, regardless of the vendor SDK
underneath: `text_delta`, `tool_call`, `done`, and `error`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar


@dataclass(slots=True)
class TextDelta:
    text: str
    type: ClassVar[str] = "text_delta"


@dataclass(slots=True)
class ToolCallEvent:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    raw_arguments: str = ""
    parse_error: str | None = None
    type: ClassVar[str] = "tool_call"


@dataclass(slots=True)
class Done:
    stop_reason: str | None = None
    type: ClassVar[str] = "done"


@dataclass(slots=True)
class ErrorEvent:
    message: str
    retryable: bool = False
    type: ClassVar[str] = "error"


LLMEvent = TextDelta | ToolCallEvent | Done | ErrorEvent
