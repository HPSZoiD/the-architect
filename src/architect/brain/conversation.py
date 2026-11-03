"""In-memory conversation state with a token budget (P1-T7).

Token counts are estimates (roughly four characters per token) because the
project deliberately avoids adding a tokenizer dependency. The system prompt
is always retained; the oldest complete turns are dropped first.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

_TIME_ANCHOR_RE = re.compile(r"Current Date & Time: [^\n]+")
_DAY_ANCHOR_RE = re.compile(r"Current Day of Week: [^\n]+")


def anchor_temporal_prompt(prompt: str, now: dt.datetime | None = None) -> str:
    """Dynamically update temporal anchor to the exact current datetime."""
    current = now or dt.datetime.now().astimezone()
    time_str = current.strftime("%I:%M %p").lstrip("0")
    formatted_dt = f"{current.strftime('%A, %B %d, %Y')}, {time_str}"
    day_str = current.strftime("%A")

    updated = _TIME_ANCHOR_RE.sub(f"Current Date & Time: {formatted_dt}", prompt)
    return _DAY_ANCHOR_RE.sub(f"Current Day of Week: {day_str}", updated)


def estimate_tokens(value: Any) -> int:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return max(1, len(text) // 4)


class ConversationState:
    def __init__(self, *, system_prompt: str, token_budget: int = 6000) -> None:
        self.system_prompt = system_prompt
        self.token_budget = token_budget
        self.history: list[dict[str, Any]] = []

    def add_user(self, content: str) -> None:
        self.history.append({"role": "user", "content": content})
        self._trim()

    def add_assistant(self, content: str, tool_calls: list[dict[str, Any]] | None = None) -> None:
        message: dict[str, Any] = {"role": "assistant", "content": content}
        if tool_calls:
            message["tool_calls"] = tool_calls
        self.history.append(message)
        self._trim()

    def add_tool_result(self, tool_call_id: str, content: str) -> None:
        self.history.append({"role": "tool", "tool_call_id": tool_call_id, "content": content})
        self._trim()

    def messages(self) -> list[dict[str, Any]]:
        live_prompt = anchor_temporal_prompt(self.system_prompt)
        return [{"role": "system", "content": live_prompt}, *self.history]

    def reset(self) -> None:
        self.history.clear()

    def update_system_prompt(self, new_prompt: str) -> None:
        self.system_prompt = new_prompt

    def total_tokens(self) -> int:
        tokens = estimate_tokens(self.system_prompt) + 4
        for message in self.history:
            tokens += self._message_tokens(message)
        return tokens

    @staticmethod
    def _message_tokens(message: dict[str, Any]) -> int:
        tokens = 4
        tokens += estimate_tokens(message.get("content") or "")
        for tool_call in message.get("tool_calls", []) or []:
            tokens += estimate_tokens(tool_call)
        return tokens

    def _trim(self) -> None:
        while self.total_tokens() > self.token_budget:
            start = next(
                (i for i, message in enumerate(self.history) if message.get("role") == "user"),
                None,
            )
            if start is None:
                break
            end = next(
                (
                    j
                    for j in range(start + 1, len(self.history))
                    if self.history[j].get("role") == "user"
                ),
                len(self.history),
            )
            if start == 0 and end == len(self.history):
                break
            del self.history[start:end]
