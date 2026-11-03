from datetime import UTC, datetime

import pytest

from architect.brain.prompts import PromptBuilder, PromptError
from architect.core.settings import ProfileConfig
from architect.tools import default_registry


def test_build_injects_profile_tools_and_time():
    builder = PromptBuilder()
    prompt = builder.build(
        profile=ProfileConfig(name="Korvus", user_address="chief"),
        tools=default_registry().list_tools(),
        now=datetime(2026, 11, 3, 9, 30, tzinfo=UTC),
    )
    assert "Korvus" in prompt
    assert "chief" in prompt
    assert "2026-11-03T09:30:00+00:00" in prompt
    assert "get_time" in prompt
    assert "echo" in prompt


def test_custom_template_is_used():
    builder = PromptBuilder(template="Hello $assistant_name, tools: $tool_list")
    prompt = builder.build(profile=ProfileConfig(name="X"), tools=[])
    assert prompt.startswith("Hello X")
    assert "no tools" in prompt


def test_missing_template_raises_prompt_error(tmp_path):
    with pytest.raises(PromptError):
        PromptBuilder(template_path=tmp_path / "missing.md")


def test_unknown_placeholders_are_left_alone():
    builder = PromptBuilder(template="$assistant_name $not_a_variable")
    prompt = builder.build(profile=ProfileConfig(name="X"), tools=[])
    assert prompt == "X $not_a_variable"


def test_voice_mode_appends_addendum():
    builder = PromptBuilder()
    prompt = builder.build(profile=ProfileConfig(name="Korvus"), tools=[], voice=True)
    assert "Voice mode" in prompt
    assert "Do not use Markdown" in prompt


def test_voice_mode_can_be_disabled():
    builder = PromptBuilder()
    prompt = builder.build(profile=ProfileConfig(name="Korvus"), tools=[], voice=False)
    assert "Voice mode" not in prompt


def test_custom_voice_addendum_is_used():
    builder = PromptBuilder(template="Base", voice_addendum="Speak briefly.")
    assert builder.build(profile=ProfileConfig(name="X"), tools=[], voice=True) == (
        "Base\n\nSpeak briefly.\n"
    )
