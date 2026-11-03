"""Unit tests for briefing generator and offline fallback (P5-T4, P5-T8)."""

from collections.abc import AsyncIterator
from typing import Any

import pytest

from architect.brain.events import Done, ErrorEvent, LLMEvent, TextDelta
from architect.brain.llm import LLMError, LLMProvider
from architect.daemon.collectors import BriefingData
from architect.daemon.generator import BriefingGenerator


class FakeProvider(LLMProvider):
    def __init__(self, response_text: str = "", should_fail: bool = False) -> None:
        self.response_text = response_text
        self.should_fail = should_fail

    async def complete(
        self,
        messages: Any,
        tools: Any = None,
        *,
        stream: bool = True,
    ) -> AsyncIterator[LLMEvent]:
        if self.should_fail:
            yield ErrorEvent(message="Network connection unreachable")
            raise LLMError("API connection error")

        words = self.response_text.split()
        for w in words:
            yield TextDelta(text=w + " ")
        yield Done()


@pytest.mark.asyncio
async def test_briefing_generator_success():
    data = BriefingData(
        date="2026-11-04",
        events=["09:00: Standup", "14:00: Design Review"],
        tasks=["Ship MVP"],
    )
    fake_provider = FakeProvider(
        "Good morning sir. You have standup at 9 AM followed by a design review at 2 PM. "
        "Top task is to ship MVP. How can I assist you today?"
    )
    generator = BriefingGenerator(provider=fake_provider, user_address="sir")
    script = await generator.generate(data)

    assert "Good morning sir" in script
    assert "standup" in script
    assert "How can I assist you today?" in script
    # Under 90s spoken (under 200 words)
    assert len(script.split()) < 200


@pytest.mark.asyncio
async def test_briefing_generator_offline_fallback():
    data = BriefingData(
        date="2026-11-04",
        events=["10:00: Product Sync"],
        tasks=["Review PR"],
    )
    # Provider fails (network down)
    failing_provider = FakeProvider(should_fail=True)
    generator = BriefingGenerator(provider=failing_provider, user_address="sir")

    # Must seamlessly return fallback briefing without crashing
    script = await generator.generate(data)
    assert "Good morning, sir" in script
    assert "10:00: Product Sync" in script
    assert "Review PR" in script
    assert "How can I assist you today?" in script


@pytest.mark.asyncio
async def test_briefing_generator_no_provider():
    data = BriefingData(
        date="2026-11-04",
        events=[],
        tasks=[],
    )
    generator = BriefingGenerator(provider=None, user_address="sir")
    script = await generator.generate(data)
    assert "Good morning, sir" in script
    assert "no events on your calendar" in script


@pytest.mark.asyncio
async def test_briefing_generator_truncates_oversized_output():
    data = BriefingData(date="2026-11-04")
    # 300 words
    long_response = "word " * 300
    provider = FakeProvider(response_text=long_response)
    generator = BriefingGenerator(provider=provider, user_address="sir")
    script = await generator.generate(data)
    # Must be clamped
    assert len(script.split()) <= 220
