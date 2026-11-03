from collections.abc import AsyncIterator, Sequence
from typing import Any

from architect.brain.agent import Agent, AgentEvent
from architect.brain.conversation import ConversationState
from architect.brain.events import Done, ErrorEvent, LLMEvent, TextDelta, ToolCallEvent
from architect.brain.llm import LLMProvider, _arg_text
from architect.brain.router import Router
from architect.core.settings import RouterConfig
from architect.tools import default_registry


class ScriptedProvider(LLMProvider):
    def __init__(self, scripts: list[list[LLMEvent]]) -> None:
        self.scripts = scripts
        self.calls: list[tuple[list[dict[str, Any]], Any]] = []

    def complete(
        self,
        messages: Sequence[dict[str, Any]],
        tools: Sequence[dict[str, Any]] | None = None,
        *,
        stream: bool = True,
    ) -> AsyncIterator[LLMEvent]:
        del stream
        self.calls.append((list(messages), tools))
        script = self.scripts.pop(0) if self.scripts else [Done()]

        async def gen() -> AsyncIterator[LLMEvent]:
            for event in script:
                yield event

        return gen()


def make_agent(provider, *, max_tool_steps=5, budget=6000):
    conversation = ConversationState(system_prompt="SYS", token_budget=budget)
    tiers: list[str] = []

    def get_provider(tier: str) -> LLMProvider:
        tiers.append(tier)
        return provider

    agent = Agent(
        get_provider=get_provider,
        registry=default_registry(),
        router=Router(RouterConfig()),
        conversation=conversation,
        max_tool_steps=max_tool_steps,
    )
    return agent, conversation, tiers


async def test_plain_text_answer():
    provider = ScriptedProvider([[TextDelta("Hello"), TextDelta(" there"), Done()]])
    agent, conversation, tiers = make_agent(provider)
    events: list[AgentEvent] = []
    result = await agent.run("hi", on_event=events.append)

    assert result.text == "Hello there"
    assert tiers == ["fast"]
    assert [e.type for e in events] == ["routing", "text_delta", "text_delta", "final"]
    assert conversation.history[-1] == {"role": "assistant", "content": "Hello there"}


async def test_system_prompt_and_tool_schemas_are_sent():
    provider = ScriptedProvider([[TextDelta("ok"), Done()]])
    agent, _, _ = make_agent(provider)
    await agent.run("hi")
    messages, tools = provider.calls[0]
    assert messages[0] == {"role": "system", "content": "SYS"}
    assert {tool["function"]["name"] for tool in tools} == {"get_time", "echo"}


async def test_manual_override_selects_tier():
    provider = ScriptedProvider([[TextDelta("ok"), Done()]])
    agent, _, tiers = make_agent(provider)
    result = await agent.run("hi", override="heavy")
    assert tiers == ["heavy"]
    assert result.tier == "heavy"


async def test_tool_call_is_executed_and_result_fed_back():
    provider = ScriptedProvider(
        [
            [
                ToolCallEvent(
                    id="c1",
                    name="echo",
                    arguments={"text": "hi"},
                    raw_arguments='{"text": "hi"}',
                ),
                Done(),
            ],
            [TextDelta("done"), Done()],
        ]
    )
    agent, conversation, _ = make_agent(provider)
    result = await agent.run("echo hi")

    assert result.text == "done"
    assert result.tool_calls[0]["name"] == "echo"
    assert result.tool_calls[0]["result"] == "hi"
    assistant = conversation.history[1]
    assert assistant["tool_calls"][0]["function"]["name"] == "echo"
    assert {"role": "tool", "tool_call_id": "c1", "content": "hi"} in conversation.history


async def test_invalid_tool_args_are_returned_to_the_model():
    provider = ScriptedProvider(
        [
            [
                ToolCallEvent(id="c1", name="echo", arguments={}, raw_arguments="{}"),
                Done(),
            ],
            [TextDelta("recovered"), Done()],
        ]
    )
    agent, _, _ = make_agent(provider)
    result = await agent.run("bad args")
    assert result.text == "recovered"
    assert result.tool_calls[0]["result"].startswith("Error:")


async def test_unknown_tool_is_returned_to_the_model():
    provider = ScriptedProvider(
        [
            [ToolCallEvent(id="c1", name="nope", arguments={}, raw_arguments="{}"), Done()],
            [TextDelta("recovered"), Done()],
        ]
    )
    agent, _, _ = make_agent(provider)
    result = await agent.run("unknown")
    assert result.text == "recovered"
    assert "Unknown tool" in result.tool_calls[0]["result"]


async def test_malformed_call_is_reported_once_then_recovers():
    provider = ScriptedProvider(
        [
            [
                ToolCallEvent(
                    id="c1",
                    name="echo",
                    raw_arguments="{bad",
                    parse_error="invalid JSON arguments: Expecting property name",
                ),
                Done(),
            ],
            [TextDelta("recovered"), Done()],
        ]
    )
    agent, _, _ = make_agent(provider)
    result = await agent.run("malformed")
    assert result.text == "recovered"
    assert result.tool_calls[0]["result"].startswith("Error: malformed")


async def test_two_malformed_calls_gives_up():
    bad = ToolCallEvent(
        id="c1",
        name="echo",
        raw_arguments="{bad",
        parse_error="invalid JSON arguments",
    )
    provider = ScriptedProvider([[bad, Done()], [bad, Done()]])
    agent, _, _ = make_agent(provider)
    result = await agent.run("malformed twice")
    assert "malformed tool call twice" in result.text


async def test_max_tool_steps_then_final_summary():
    def call(call_id):
        return ToolCallEvent(
            id=call_id,
            name="get_time",
            arguments={},
            raw_arguments="{}",
        )

    provider = ScriptedProvider(
        [
            [call("c1"), Done()],
            [call("c2"), Done()],
            [TextDelta("summary"), Done()],
        ]
    )
    agent, _, _ = make_agent(provider, max_tool_steps=2)
    result = await agent.run("loop")

    assert result.text == "summary"
    assert len(result.tool_calls) == 2
    assert provider.calls[-1][1] is None


async def test_error_event_is_surfaced():
    provider = ScriptedProvider([[ErrorEvent("boom")]])
    agent, _, _ = make_agent(provider)
    events: list[AgentEvent] = []
    result = await agent.run("hi", on_event=events.append)
    assert "boom" in result.text
    assert any(event.type == "error" for event in events)
    assert any(event.type == "final" for event in events)


GARBAGE_TOOL_OUTPUTS = [
    "",
    "   ",
    "{",
    "}",
    "{bad}",
    '{"text":}',
    '{"text": 1,}',
    "[1, 2]",
    "null",
    "42",
    '"just a string"',
    "true",
    "{'text': 'hi'}",
    '{"text": "a" extra}',
    '{"text": "unterminated}',
    '{"a": [1,}',
    "NaN",
    '{"text": "\\\\"}',
    '{"text": "hi"}garbage',
    '{{"text": "hi"}}',
    "\x00\x01",
]


async def test_twenty_garbage_tool_outputs_never_crash():
    assert len(GARBAGE_TOOL_OUTPUTS) >= 20
    for index, garbage in enumerate(GARBAGE_TOOL_OUTPUTS):
        arguments, parse_error = _arg_text(garbage)
        call = ToolCallEvent(
            id=f"c{index}",
            name="echo",
            arguments=arguments,
            raw_arguments=garbage,
            parse_error=parse_error,
        )
        provider = ScriptedProvider([[call, Done()], [TextDelta(f"ok-{index}"), Done()]])
        agent, _, _ = make_agent(provider)
        result = await agent.run("fuzz")
        assert result.text == f"ok-{index}"
