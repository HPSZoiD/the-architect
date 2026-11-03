"""Briefing generator formatting collected data into spoken scripts via fast LLM (P5-T4)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from architect.brain.events import Done, ErrorEvent, TextDelta
from architect.brain.llm import LLMError, LLMProvider
from architect.core.logging_setup import get_logger
from architect.daemon.collectors import BriefingData

logger = get_logger("daemon.generator")

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "brain" / "prompts" / "briefing.md"


class BriefingGenerator:
    """Generates concise (<90 seconds spoken) morning briefings from BriefingData."""

    def __init__(
        self,
        *,
        provider: LLMProvider | None = None,
        user_address: str = "sir",
    ) -> None:
        self.provider = provider
        self.user_address = user_address
        self._prompt_template = self._load_prompt_template()

    def _load_prompt_template(self) -> str:
        if _PROMPT_PATH.is_file():
            return _PROMPT_PATH.read_text(encoding="utf-8")
        return (
            "You are the voice briefing system for The Architect. "
            "Generate a natural morning briefing under 150 words. Never invent events. "
            "End with one offer of help."
        )

    async def generate(self, data: BriefingData) -> str:
        """Generate morning briefing script.

        If provider is None or throws LLMError/timeout, gracefully falls back
        to deterministic templated briefing (P5-T8).
        """
        fallback_script = data.format_fallback_briefing(user_address=self.user_address)

        if self.provider is None:
            logger.info("No LLM provider configured; using templated fallback briefing.")
            return fallback_script

        system_prompt = self._prompt_template.replace("{{ user_address }}", self.user_address)
        user_content = data.format_prompt_data()

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Here is today's data:\n\n{user_content}"},
        ]

        text_chunks: list[str] = []
        try:
            async for event in self.provider.complete(messages):
                if isinstance(event, TextDelta):
                    text_chunks.append(event.text)
                elif isinstance(event, ErrorEvent):
                    raise LLMError(f"LLM streaming error: {event.message}")
                elif isinstance(event, Done):
                    break
        except Exception as exc:
            logger.warning(
                f"LLM briefing generation failed ({exc}); falling back to deterministic template."
            )
            return fallback_script

        generated_text = "".join(text_chunks).strip()
        if not generated_text:
            return fallback_script

        # Post-process: clean stray markdown characters
        clean_text = generated_text.replace("*", "").replace("#", "").strip()

        # Enforce reasonable length (~150 words / ~90s spoken)
        words = clean_text.split()
        if len(words) > 220:
            logger.warning(f"Briefing script exceeded word limit ({len(words)} words); truncating.")
            clean_text = " ".join(words[:200]) + "... How can I help you start your day?"

        return clean_text
