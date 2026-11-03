"""LLM provider interface and adapters (P1-T1, P1-T2).

The rest of the application only speaks the normalized event protocol in
:mod:`architect.brain.events`. Provider/model/base-url choices come from
`config.yaml` and `.env`; nothing is hard-coded here.
"""

from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Sequence
from typing import Any

from architect.brain.events import Done, ErrorEvent, LLMEvent, TextDelta, ToolCallEvent
from architect.core.settings import LLMConfig, env_value

Message = dict[str, Any]
ToolSchema = dict[str, Any]


class LLMError(Exception):
    """Typed error for provider setup and runtime failures."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        retryable: bool = False,
        status_code: int | None = None,
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable
        self.status_code = status_code
        self.cause = cause


class LLMProvider(ABC):
    """Common interface implemented by every LLM backend."""

    name: str = "llm"

    @abstractmethod
    def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema] | None = None,
        *,
        stream: bool = True,
    ) -> AsyncIterator[LLMEvent]:
        """Return an async iterator over normalized events."""

    async def aclose(self) -> None:
        """Release network resources. Safe to call more than once."""
        return None


def _arg_text(raw: str) -> tuple[dict[str, Any], str | None]:
    raw = (raw or "").strip()
    if not raw:
        return {}, None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {}, f"invalid JSON arguments: {exc.msg}"
    if not isinstance(parsed, dict):
        return {}, f"tool arguments must be a JSON object, got {type(parsed).__name__}"
    return parsed, None


def _classify_exception(exc: BaseException) -> bool:
    """Best-effort retryability check that does not depend on SDK internals."""
    name = type(exc).__name__
    if name in {"APIConnectionError", "APITimeoutError", "ConnectError", "ReadTimeout"}:
        return True
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return status == 429 or status >= 500
    return isinstance(exc, (TimeoutError, ConnectionError))


def _wrap_error(exc: BaseException, provider: str) -> LLMError:
    status = getattr(exc, "status_code", None)
    if not isinstance(status, int):
        status = None
    return LLMError(
        f"{provider} request failed: {type(exc).__name__}: {exc}",
        provider=provider,
        retryable=_classify_exception(exc),
        status_code=status,
        cause=exc,
    )


def _tool_call_event(data: dict[str, Any], fallback_id: str) -> ToolCallEvent:
    arguments, parse_error = _arg_text(data.get("arguments", ""))
    return ToolCallEvent(
        id=data.get("id") or fallback_id,
        name=data.get("name", ""),
        arguments=arguments,
        raw_arguments=data.get("arguments", ""),
        parse_error=parse_error,
    )


class OpenAICompatibleProvider(LLMProvider):
    """Works with OpenAI, Groq, Ollama, and other OpenAI-compatible servers."""

    name = "openai_compatible"

    def __init__(
        self,
        *,
        model: str,
        api_key: str | None,
        base_url: str | None = None,
        temperature: float = 0.3,
        timeout_s: float = 30.0,
        max_tokens: int = 1024,
        max_retries: int = 2,
        retry_backoff_s: float = 0.5,
        client: Any | None = None,
    ) -> None:
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.max_retries = max_retries
        self.retry_backoff_s = retry_backoff_s
        self._owns_client = client is None
        if client is not None:
            self._client = client
        else:
            from openai import AsyncOpenAI

            kwargs: dict[str, Any] = {
                "api_key": api_key or "not-needed",
                "timeout": timeout_s,
            }
            if base_url:
                kwargs["base_url"] = base_url
            self._client = AsyncOpenAI(**kwargs)

    async def aclose(self) -> None:
        if self._owns_client:
            close = getattr(self._client, "close", None)
            if close is not None:
                await close()

    def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema] | None = None,
        *,
        stream: bool = True,
    ) -> AsyncIterator[LLMEvent]:
        del stream
        return self._complete_with_retry(messages, tools)

    async def _complete_with_retry(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema] | None,
    ) -> AsyncIterator[LLMEvent]:
        attempt = 0
        while True:
            emitted = False
            try:
                async for event in self._stream_once(messages, tools):
                    emitted = True
                    yield event
                return
            except Exception as exc:
                error = _wrap_error(exc, self.name)
                if not emitted and error.retryable and attempt < self.max_retries:
                    attempt += 1
                    await asyncio.sleep(self.retry_backoff_s * (2 ** (attempt - 1)))
                    continue
                yield ErrorEvent(message=str(error), retryable=error.retryable)
                return

    async def _stream_once(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema] | None,
    ) -> AsyncIterator[LLMEvent]:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": True,
        }
        if tools:
            kwargs["tools"] = list(tools)

        stream = await self._client.chat.completions.create(**kwargs)
        accumulated: dict[int, dict[str, str]] = {}
        finish_reason: str | None = None

        async for chunk in stream:
            choices = getattr(chunk, "choices", None) or []
            if not choices:
                continue
            choice = choices[0]
            delta = getattr(choice, "delta", None)
            if delta is not None:
                content = getattr(delta, "content", None)
                if content:
                    yield TextDelta(str(content))
                for call_delta in getattr(delta, "tool_calls", None) or []:
                    index = getattr(call_delta, "index", 0) or 0
                    entry = accumulated.setdefault(index, {"id": "", "name": "", "arguments": ""})
                    call_id = getattr(call_delta, "id", None)
                    if call_id:
                        entry["id"] = str(call_id)
                    function = getattr(call_delta, "function", None)
                    if function is not None:
                        name = getattr(function, "name", None)
                        if name:
                            entry["name"] += str(name)
                        args = getattr(function, "arguments", None)
                        if args:
                            entry["arguments"] += str(args)
            reason = getattr(choice, "finish_reason", None)
            if reason:
                finish_reason = str(reason)

        for index in sorted(accumulated):
            yield _tool_call_event(accumulated[index], fallback_id=f"call_{index}")
        yield Done(stop_reason=finish_reason)


class AnthropicProvider(LLMProvider):
    """Anthropic Messages API adapter using the same normalized events."""

    name = "anthropic"

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        base_url: str | None = None,
        temperature: float = 0.3,
        timeout_s: float = 30.0,
        max_tokens: int = 1024,
        max_retries: int = 2,
        retry_backoff_s: float = 0.5,
        client: Any | None = None,
    ) -> None:
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.max_retries = max_retries
        self.retry_backoff_s = retry_backoff_s
        self._owns_client = client is None
        if client is not None:
            self._client = client
        else:
            import anthropic

            kwargs: dict[str, Any] = {"api_key": api_key, "timeout": timeout_s}
            if base_url:
                kwargs["base_url"] = base_url
            self._client = anthropic.AsyncAnthropic(**kwargs)

    async def aclose(self) -> None:
        if self._owns_client:
            close = getattr(self._client, "close", None)
            if close is not None:
                await close()

    def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema] | None = None,
        *,
        stream: bool = True,
    ) -> AsyncIterator[LLMEvent]:
        del stream
        return self._complete_with_retry(messages, tools)

    async def _complete_with_retry(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema] | None,
    ) -> AsyncIterator[LLMEvent]:
        attempt = 0
        while True:
            emitted = False
            try:
                async for event in self._stream_once(messages, tools):
                    emitted = True
                    yield event
                return
            except Exception as exc:
                error = _wrap_error(exc, self.name)
                if not emitted and error.retryable and attempt < self.max_retries:
                    attempt += 1
                    await asyncio.sleep(self.retry_backoff_s * (2 ** (attempt - 1)))
                    continue
                yield ErrorEvent(message=str(error), retryable=error.retryable)
                return

    async def _stream_once(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema] | None,
    ) -> AsyncIterator[LLMEvent]:
        system, converted = to_anthropic_messages(messages)
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "messages": converted,
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = to_anthropic_tools(tools)

        blocks: dict[int, dict[str, str]] = {}
        stop_reason: str | None = None
        async with self._client.messages.stream(**kwargs) as stream:
            async for event in stream:
                event_type = getattr(event, "type", "")
                if event_type == "content_block_start":
                    block = getattr(event, "content_block", None)
                    if getattr(block, "type", "") == "tool_use":
                        blocks[int(event.index)] = {
                            "id": str(getattr(block, "id", "")),
                            "name": str(getattr(block, "name", "")),
                            "arguments": "",
                        }
                elif event_type == "content_block_delta":
                    delta = getattr(event, "delta", None)
                    delta_type = getattr(delta, "type", "")
                    if delta_type == "text_delta":
                        yield TextDelta(str(getattr(delta, "text", "")))
                    elif delta_type == "input_json_delta":
                        entry = blocks.get(int(event.index))
                        if entry is not None:
                            entry["arguments"] += str(getattr(delta, "partial_json", ""))
                elif event_type == "content_block_stop":
                    entry = blocks.pop(int(event.index), None)
                    if entry is not None:
                        yield _tool_call_event(entry, fallback_id=f"call_{event.index}")
                elif event_type == "message_delta":
                    delta = getattr(event, "delta", None)
                    reason = getattr(delta, "stop_reason", None)
                    if reason:
                        stop_reason = str(reason)

        yield Done(stop_reason=stop_reason)


def to_anthropic_messages(
    messages: Sequence[Message],
) -> tuple[str, list[dict[str, Any]]]:
    """Convert OpenAI-style internal messages to Anthropic message params."""
    system_parts: list[str] = []
    converted: list[dict[str, Any]] = []

    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if role == "system":
            if content:
                system_parts.append(str(content))
            continue
        if role == "tool":
            block = {
                "type": "tool_result",
                "tool_use_id": message.get("tool_call_id", ""),
                "content": "" if content is None else str(content),
            }
            last = converted[-1] if converted else None
            if (
                last is not None
                and last.get("role") == "user"
                and isinstance(last.get("content"), list)
                and any(b.get("type") == "tool_result" for b in last["content"])
            ):
                last["content"].append(block)
            else:
                converted.append({"role": "user", "content": [block]})
            continue
        if role == "assistant":
            blocks: list[dict[str, Any]] = []
            if content:
                blocks.append({"type": "text", "text": str(content)})
            for tool_call in message.get("tool_calls", []) or []:
                function = tool_call.get("function", {})
                arguments = function.get("arguments", "{}")
                try:
                    parsed = json.loads(arguments) if arguments else {}
                except json.JSONDecodeError:
                    parsed = {}
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": tool_call.get("id", ""),
                        "name": function.get("name", ""),
                        "input": parsed,
                    }
                )
            converted.append({"role": "assistant", "content": blocks or str(content or "")})
            continue
        if role == "user":
            converted.append({"role": "user", "content": "" if content is None else str(content)})

    return "\n\n".join(system_parts), converted


def to_anthropic_tools(tools: Sequence[ToolSchema]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for tool in tools:
        function = tool.get("function", {})
        converted.append(
            {
                "name": function.get("name", ""),
                "description": function.get("description", ""),
                "input_schema": function.get("parameters", {"type": "object"}),
            }
        )
    return converted


def build_provider(
    config: LLMConfig,
    tier: str,
    *,
    client: Any | None = None,
) -> LLMProvider:
    """Build the configured provider for `tier` ("fast" or "heavy")."""
    env_slug = tier.upper()
    api_key = env_value(f"ARCHITECT_{env_slug}_API_KEY")
    base_url = env_value(f"ARCHITECT_{env_slug}_BASE_URL")
    provider = config.provider.lower()

    common: dict[str, Any] = {
        "model": config.model,
        "base_url": base_url or None,
        "temperature": config.temperature,
        "timeout_s": config.timeout_s,
        "max_tokens": config.max_tokens,
        "max_retries": config.max_retries,
        "retry_backoff_s": config.retry_backoff_s,
        "client": client,
    }

    if provider == "anthropic":
        if not api_key:
            raise LLMError(
                f"Missing ARCHITECT_{env_slug}_API_KEY for the Anthropic {tier} tier.",
                provider=provider,
            )
        return AnthropicProvider(api_key=api_key, **common)

    if provider in {"openai_compatible", "openai", "groq"}:
        if not api_key and not base_url:
            raise LLMError(
                f"Missing ARCHITECT_{env_slug}_API_KEY (or ARCHITECT_{env_slug}_BASE_URL "
                f"for a keyless endpoint) for the {tier} tier.",
                provider=provider,
            )
        return OpenAICompatibleProvider(api_key=api_key, **common)

    raise LLMError(f"Unsupported provider '{config.provider}' for tier '{tier}'.")
