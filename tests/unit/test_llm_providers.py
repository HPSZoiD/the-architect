import json
from types import SimpleNamespace
from typing import Any

import pytest

from architect.brain.events import Done, ErrorEvent, TextDelta, ToolCallEvent
from architect.brain.llm import (
    AnthropicProvider,
    LLMError,
    OpenAICompatibleProvider,
    build_provider,
    to_anthropic_messages,
    to_anthropic_tools,
)
from architect.core.settings import LLMConfig


def _aiter(items):
    async def gen():
        for item in items:
            yield item

    return gen()


def _chunk(content=None, tool_calls=None, finish=None):
    delta = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason=finish)])


def _tool_delta(index=0, call_id=None, name=None, arguments=None):
    return SimpleNamespace(
        index=index, id=call_id, function=SimpleNamespace(name=name, arguments=arguments)
    )


class FakeCompletions:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return _aiter(outcome)


class FakeClient:
    def __init__(self, outcomes):
        self.completions = FakeCompletions(outcomes)
        self.chat = SimpleNamespace(completions=self.completions)
        self.closed = False

    async def close(self):
        self.closed = True


def make_openai(outcomes, **kwargs):
    client = FakeClient(outcomes)
    provider = OpenAICompatibleProvider(
        model="test-model",
        api_key="x",
        client=client,
        retry_backoff_s=0,
        **kwargs,
    )
    return provider, client


async def collect(provider, messages=None, tools=None):
    return [event async for event in provider.complete(messages or [], tools)]


async def test_openai_text_stream():
    provider, _ = make_openai([[_chunk("Hello"), _chunk(" world"), _chunk(finish="stop")]])
    events = await collect(provider)
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Hello", " world"]
    assert isinstance(events[-1], Done)
    assert events[-1].stop_reason == "stop"


async def test_openai_tool_call_accumulation():
    provider, _ = make_openai(
        [
            [
                _chunk(tool_calls=[_tool_delta(0, "call_1", "echo", '{"text":')]),
                _chunk(tool_calls=[_tool_delta(0, None, None, '"hi"}')]),
                _chunk(finish="tool_calls"),
            ]
        ]
    )
    events = await collect(provider)
    calls = [e for e in events if isinstance(e, ToolCallEvent)]
    assert len(calls) == 1
    assert calls[0].id == "call_1"
    assert calls[0].name == "echo"
    assert calls[0].arguments == {"text": "hi"}
    assert calls[0].parse_error is None
    assert events[-1].stop_reason == "tool_calls"


async def test_openai_malformed_arguments_are_reported():
    provider, _ = make_openai(
        [
            [
                _chunk(tool_calls=[_tool_delta(0, "c1", "echo", "{not json")]),
                _chunk(finish="tool_calls"),
            ]
        ]
    )
    calls = [e for e in await collect(provider) if isinstance(e, ToolCallEvent)]
    assert calls[0].parse_error is not None
    assert calls[0].arguments == {}


class ServerError(Exception):
    status_code = 500


class BadRequestError(Exception):
    status_code = 400


async def test_openai_retries_retryable_errors():
    provider, client = make_openai(
        [ServerError("temporary"), [_chunk("recovered"), _chunk(finish="stop")]]
    )
    events = await collect(provider)
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["recovered"]
    assert len(client.completions.calls) == 2


async def test_openai_does_not_retry_client_errors():
    provider, client = make_openai([BadRequestError("bad")])
    events = await collect(provider)
    assert isinstance(events[0], ErrorEvent)
    assert len(client.completions.calls) == 1


async def test_openai_injected_client_is_not_closed():
    provider, client = make_openai([[Done()]])
    await provider.aclose()
    assert client.closed is False


def test_to_anthropic_messages_groups_tool_results():
    system, messages = to_anthropic_messages(
        [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "hi"},
            {
                "role": "assistant",
                "content": "calling",
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text": "hi"}'},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "c1", "content": "hi"},
            {"role": "tool", "tool_call_id": "c2", "content": "again"},
        ]
    )
    assert system == "SYS"
    assert messages[0] == {"role": "user", "content": "hi"}
    assert messages[1]["role"] == "assistant"
    assert messages[1]["content"][1] == {
        "type": "tool_use",
        "id": "c1",
        "name": "echo",
        "input": {"text": "hi"},
    }
    assert messages[2]["role"] == "user"
    assert len(messages[2]["content"]) == 2
    assert messages[2]["content"][1]["tool_use_id"] == "c2"


def test_to_anthropic_tools_conversion():
    converted = to_anthropic_tools(
        [
            {
                "type": "function",
                "function": {
                    "name": "echo",
                    "description": "d",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ]
    )
    assert converted[0]["name"] == "echo"
    assert converted[0]["input_schema"]["type"] == "object"


class FakeAnthropicStream:
    def __init__(self, events):
        self.events = events

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def __aiter__(self):
        return _aiter(self.events)


class FakeMessages:
    def __init__(self, events):
        self.events = events
        self.kwargs: dict[str, Any] = {}

    def stream(self, **kwargs):
        self.kwargs = kwargs
        return FakeAnthropicStream(self.events)


class FakeAnthropicClient:
    def __init__(self, events):
        self.messages = FakeMessages(events)
        self.closed = False

    async def close(self):
        self.closed = True


async def test_anthropic_streaming_text_and_tool_use():
    events = [
        SimpleNamespace(
            type="content_block_start", index=0, content_block=SimpleNamespace(type="text")
        ),
        SimpleNamespace(
            type="content_block_delta",
            index=0,
            delta=SimpleNamespace(type="text_delta", text="Hi"),
        ),
        SimpleNamespace(type="content_block_stop", index=0),
        SimpleNamespace(
            type="content_block_start",
            index=1,
            content_block=SimpleNamespace(type="tool_use", id="c1", name="echo"),
        ),
        SimpleNamespace(
            type="content_block_delta",
            index=1,
            delta=SimpleNamespace(type="input_json_delta", partial_json='{"text":'),
        ),
        SimpleNamespace(
            type="content_block_delta",
            index=1,
            delta=SimpleNamespace(type="input_json_delta", partial_json='"yo"}'),
        ),
        SimpleNamespace(type="content_block_stop", index=1),
        SimpleNamespace(type="message_delta", delta=SimpleNamespace(stop_reason="end_turn")),
    ]
    client = FakeAnthropicClient(events)
    provider = AnthropicProvider(model="claude-test", api_key="x", client=client)
    collected = await collect(
        provider,
        [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "hi"},
        ],
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "echo",
                    "description": "d",
                    "parameters": {"type": "object"},
                },
            }
        ],
    )
    assert [e.text for e in collected if isinstance(e, TextDelta)] == ["Hi"]
    calls = [e for e in collected if isinstance(e, ToolCallEvent)]
    assert calls[0].arguments == {"text": "yo"}
    assert isinstance(collected[-1], Done)
    assert client.messages.kwargs["system"] == "SYS"
    assert client.messages.kwargs["tools"][0]["name"] == "echo"


def test_build_provider_requires_credentials(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ARCHITECT_HEAVY_API_KEY", raising=False)
    monkeypatch.delenv("ARCHITECT_HEAVY_BASE_URL", raising=False)
    with pytest.raises(LLMError):
        build_provider(LLMConfig(model="m"), "heavy")


def test_build_provider_supports_keyless_endpoint(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ARCHITECT_HEAVY_API_KEY", "")
    monkeypatch.setenv("ARCHITECT_HEAVY_BASE_URL", "http://127.0.0.1:9/v1")
    sentinel = object()
    provider = build_provider(LLMConfig(model="m"), "heavy", client=sentinel)
    assert isinstance(provider, OpenAICompatibleProvider)


def test_build_provider_rejects_unknown_provider(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ARCHITECT_FAST_API_KEY", "x")
    with pytest.raises(LLMError):
        build_provider(LLMConfig(provider="mystery", model="m"), "fast")


def test_build_provider_anthropic(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ARCHITECT_FAST_API_KEY", "key")
    sentinel = object()
    provider = build_provider(
        LLMConfig(provider="anthropic", model="claude"), "fast", client=sentinel
    )
    assert isinstance(provider, AnthropicProvider)


def test_json_roundtrip_in_arguments():
    from architect.brain.llm import _arg_text

    args, error = _arg_text(json.dumps({"a": 1}))
    assert args == {"a": 1}
    assert error is None
    args, error = _arg_text("[1, 2]")
    assert args == {} and error is not None
