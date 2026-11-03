"""Tool-calling agent loop (P1-T6)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from architect.brain.conversation import ConversationState
from architect.brain.events import Done, ErrorEvent, TextDelta, ToolCallEvent
from architect.brain.llm import LLMError, LLMProvider
from architect.brain.router import Router, RoutingDecision
from architect.core.logging_setup import get_logger
from architect.tools.base import ToolError
from architect.tools.permissions import ConfirmCallback
from architect.tools.registry import ToolRegistry

EventCallback = Callable[["AgentEvent"], None]


@dataclass(slots=True)
class AgentEvent:
    type: str
    text: str = ""
    name: str = ""
    arguments: dict[str, Any] | None = None
    result: str = ""
    tier: str = ""
    reason: str = ""


@dataclass(slots=True)
class AgentResult:
    text: str
    tier: str
    reason: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


class Agent:
    def __init__(
        self,
        *,
        get_provider: Callable[[str], LLMProvider],
        registry: ToolRegistry,
        router: Router,
        conversation: ConversationState,
        max_tool_steps: int = 5,
        confirm_fn: ConfirmCallback | None = None,
    ) -> None:
        self._get_provider = get_provider
        self.registry = registry
        self.router = router
        self.conversation = conversation
        self.max_tool_steps = max_tool_steps
        self.confirm_fn = confirm_fn
        self._logger = get_logger("brain.agent")

    async def run(
        self,
        user_text: str,
        *,
        override: str | None = None,
        on_event: EventCallback | None = None,
        confirm_fn: ConfirmCallback | None = None,
    ) -> AgentResult:
        emit = on_event or (lambda event: None)
        active_confirm = confirm_fn or self.confirm_fn
        decision = self.router.decide(user_text, override)
        emit(AgentEvent(type="routing", tier=decision.tier, reason=decision.reason))
        provider = self._get_provider(decision.tier)

        self.conversation.add_user(user_text)
        tool_calls_log: list[dict[str, Any]] = []
        malformed_seen = False
        untrusted_context = False

        for _ in range(self.max_tool_steps):
            text, calls, error = await self._collect(provider, emit, tools=self.registry.schemas())
            if error is not None:
                return self._finish_error(decision, error, emit)

            if not calls:
                self.conversation.add_assistant(text)
                emit(AgentEvent(type="final", text=text, tier=decision.tier))
                return AgentResult(text, decision.tier, decision.reason, tool_calls_log)

            assistant_tool_calls = [self._tool_call_message(call) for call in calls]
            self.conversation.add_assistant(text, tool_calls=assistant_tool_calls)

            for call in calls:
                if call.parse_error is not None:
                    if malformed_seen:
                        message = (
                            "I stopped because the model sent a malformed tool call twice. "
                            "Please rephrase the request."
                        )
                        self.conversation.add_assistant(message)
                        emit(AgentEvent(type="final", text=message, tier=decision.tier))
                        return AgentResult(message, decision.tier, decision.reason, tool_calls_log)
                    malformed_seen = True
                    result = (
                        f"Error: malformed tool call '{call.name}': {call.parse_error}. "
                        "Re-issue the call with a valid JSON object."
                    )
                    self.conversation.add_tool_result(call.id, result)
                    emit(AgentEvent(type="tool_result", name=call.name, result=result))
                    tool_calls_log.append(
                        {"name": call.name, "arguments": call.arguments, "result": result}
                    )
                    continue

                emit(
                    AgentEvent(
                        type="tool_call",
                        name=call.name,
                        arguments=call.arguments,
                    )
                )
                result = await self._execute(
                    call,
                    untrusted_context=untrusted_context,
                    confirm_fn=active_confirm,
                )
                try:
                    tool = self.registry.get(call.name)
                    if getattr(tool, "returns_untrusted", False):
                        untrusted_context = True
                except Exception:
                    pass
                self.conversation.add_tool_result(call.id, result)
                emit(AgentEvent(type="tool_result", name=call.name, result=result))
                tool_calls_log.append(
                    {"name": call.name, "arguments": call.arguments, "result": result}
                )

        return await self._finalize_after_steps(provider, decision, tool_calls_log, emit)

    async def _collect(
        self,
        provider: LLMProvider,
        emit: EventCallback,
        *,
        tools: list[dict[str, Any]] | None,
    ) -> tuple[str, list[ToolCallEvent], str | None]:
        text_parts: list[str] = []
        calls: list[ToolCallEvent] = []
        try:
            async for event in provider.complete(self.conversation.messages(), tools, stream=True):
                if isinstance(event, TextDelta):
                    text_parts.append(event.text)
                    emit(AgentEvent(type="text_delta", text=event.text))
                elif isinstance(event, ToolCallEvent):
                    calls.append(event)
                elif isinstance(event, ErrorEvent):
                    emit(AgentEvent(type="error", text=event.message))
                    return "".join(text_parts), calls, event.message
                elif isinstance(event, Done):
                    break
        except LLMError as exc:
            emit(AgentEvent(type="error", text=str(exc)))
            return "".join(text_parts), calls, str(exc)
        return "".join(text_parts), calls, None

    async def _execute(
        self,
        call: ToolCallEvent,
        *,
        untrusted_context: bool = False,
        confirm_fn: ConfirmCallback | None = None,
    ) -> str:
        try:
            return await self.registry.execute(
                call.name,
                call.arguments,
                untrusted_context=untrusted_context,
                confirm_fn=confirm_fn,
            )
        except ToolError as exc:
            return f"Error: {exc}"
        except Exception as exc:
            return f"Error: tool '{call.name}' failed: {type(exc).__name__}: {exc}"

    async def _finalize_after_steps(
        self,
        provider: LLMProvider,
        decision: RoutingDecision,
        tool_calls_log: list[dict[str, Any]],
        emit: EventCallback,
    ) -> AgentResult:
        text, calls, error = await self._collect(provider, emit, tools=None)
        del calls
        if error is None and text.strip():
            self.conversation.add_assistant(text)
            emit(AgentEvent(type="final", text=text, tier=decision.tier))
            return AgentResult(text, decision.tier, decision.reason, tool_calls_log)

        message = (
            f"I stopped after {self.max_tool_steps} tool steps without a final answer. "
            "Please rephrase or narrow the request."
        )
        self.conversation.add_assistant(message)
        emit(AgentEvent(type="final", text=message, tier=decision.tier))
        return AgentResult(message, decision.tier, decision.reason, tool_calls_log)

    def _finish_error(
        self, decision: RoutingDecision, error: str, emit: EventCallback
    ) -> AgentResult:
        message = f"The language model returned an error: {error}"
        self.conversation.add_assistant(message)
        emit(AgentEvent(type="final", text=message, tier=decision.tier))
        return AgentResult(message, decision.tier, decision.reason, [])

    @staticmethod
    def _tool_call_message(call: ToolCallEvent) -> dict[str, Any]:
        raw = call.raw_arguments
        if not raw:
            raw = json.dumps(call.arguments, ensure_ascii=False)
        return {
            "id": call.id,
            "type": "function",
            "function": {"name": call.name, "arguments": raw},
        }
