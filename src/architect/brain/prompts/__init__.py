"""Prompt templates (P1-T3).

Prompt text lives in files here, not inline in Python. `PromptBuilder` injects
runtime values (profile, clock, tool list) into the system template.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from string import Template

from architect.core.settings import ProfileConfig
from architect.tools.base import Tool

DEFAULT_TEMPLATE = Path(__file__).with_name("system.md")
DEFAULT_VOICE_ADDENDUM = Path(__file__).with_name("voice_addendum.md")


class PromptError(Exception):
    """Raised when a prompt template cannot be loaded or rendered."""


class PromptBuilder:
    def __init__(
        self,
        template: str | None = None,
        template_path: Path | None = None,
        voice_addendum: str | None = None,
        voice_addendum_path: Path | None = None,
    ) -> None:
        if template is None:
            path = template_path or DEFAULT_TEMPLATE
            try:
                template = path.read_text(encoding="utf-8")
            except OSError as exc:
                raise PromptError(f"Could not load prompt template {path}: {exc}") from exc
        self._template = template

        if voice_addendum is None:
            path = voice_addendum_path or DEFAULT_VOICE_ADDENDUM
            try:
                voice_addendum = path.read_text(encoding="utf-8")
            except OSError:
                voice_addendum = ""
        self._voice_addendum = voice_addendum

    @property
    def template(self) -> str:
        return self._template

    def build(
        self,
        *,
        profile: ProfileConfig,
        tools: Iterable[Tool],
        now: datetime | None = None,
        voice: bool = False,
    ) -> str:
        tool_list = self._format_tools(tools)
        current = now or datetime.now().astimezone()
        time_str = current.strftime("%I:%M %p").lstrip("0")
        formatted_dt = f"{current.strftime('%A, %B %d, %Y')}, {time_str}"
        day_str = current.strftime("%A")

        values = {
            "assistant_name": profile.name,
            "user_address": profile.user_address,
            "current_datetime": formatted_dt,
            "current_day": day_str,
            "tool_list": tool_list,
        }
        prompt = Template(self._template).safe_substitute(values)
        if voice and self._voice_addendum.strip():
            prompt = f"{prompt.rstrip()}\n\n{self._voice_addendum.strip()}\n"
        return prompt

    @staticmethod
    def _format_tools(tools: Iterable[Tool]) -> str:
        lines = []
        for tool in tools:
            lines.append(f"- {tool.name} ({tool.risk_level.value}): {tool.description}")
        return "\n".join(lines) if lines else "- (no tools are available)"
