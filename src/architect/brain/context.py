"""Context assembly engine with strict token budget and priority order (P4-T8)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from architect.brain.conversation import estimate_tokens
from architect.core.logging_setup import get_logger
from architect.memory.facts import FactStore
from architect.memory.index import NoteIndex

logger = get_logger("brain.context")

MEMORY_QUERY_PATTERNS = re.compile(
    r"\b(remember|notes?|journal|yesterday|last week|last month|meeting|wrote|log|second brain)\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class ContextBreakdown:
    system_tokens: int
    core_memory_tokens: int
    notes_tokens: int
    user_tokens: int
    history_tokens: int
    total_tokens: int
    reasons: list[str]

    def log_summary(self) -> str:
        return (
            f"Context budget: total={self.total_tokens} (system={self.system_tokens}, "
            f"core_mem={self.core_memory_tokens}, notes={self.notes_tokens}, "
            f"user={self.user_tokens}, history={self.history_tokens}) | "
            f"included: {'; '.join(self.reasons)}"
        )


class ContextAssembler:
    """Assembles prompt context adhering to token budgets and strict priority order."""

    def __init__(
        self,
        base_system_prompt: str,
        *,
        fact_store: FactStore | None = None,
        note_index: NoteIndex | None = None,
        max_total_tokens: int = 6000,
        core_memory_max_tokens: int = 800,
        notes_max_tokens: int = 1200,
    ) -> None:
        self.base_system_prompt = base_system_prompt.strip()
        self.fact_store = fact_store
        self.note_index = note_index
        self.max_total_tokens = max_total_tokens
        self.core_memory_max_tokens = core_memory_max_tokens
        self.notes_max_tokens = notes_max_tokens

    def is_memory_query(self, query: str) -> bool:
        """Heuristic check if query references memory, notes, or past journal entries."""
        return bool(MEMORY_QUERY_PATTERNS.search(query))

    def assemble(
        self,
        user_query: str,
        history: list[dict[str, Any]],
        *,
        force_notes_retrieval: bool = False,
    ) -> tuple[list[dict[str, Any]], ContextBreakdown]:
        """Build messages list adhering to priority order:

        1. Base System Prompt (mandatory, never trimmed)
        2. Core Memory Block (bounded <= core_memory_max_tokens)
        3. User Query (mandatory, never trimmed)
        4. Retrieved Notes (if memory query and note_index present, bounded)
        5. Recent Conversation History (oldest dropped first to stay under max_total_tokens)
        """
        reasons: list[str] = ["base_system_prompt"]
        system_parts = [self.base_system_prompt]
        base_sys_tokens = estimate_tokens(self.base_system_prompt)

        # 1. Core Memory Block
        core_mem_tokens = 0
        if self.fact_store:
            # FactStore.build_core_memory_block takes max_chars
            max_chars = self.core_memory_max_tokens * 4
            core_block = self.fact_store.build_core_memory_block(max_chars=max_chars)
            if core_block:
                core_mem_tokens = min(self.core_memory_max_tokens, estimate_tokens(core_block))
                system_parts.append(core_block)
                reasons.append("core_memory_block")

        # 2. Retrieved Notes (if applicable)
        notes_tokens = 0
        notes_section = ""
        should_retrieve = force_notes_retrieval or self.is_memory_query(user_query)
        if should_retrieve and self.note_index and self.note_index.count() > 0:
            results = self.note_index.search(user_query, k=3)
            if results:
                snippets: list[str] = []
                for res in results:
                    header = f"- [{res.path}" + (f" | {res.date}" if res.date else "") + "]"
                    snippets.append(f"{header} {res.content.strip()}")
                combined_notes = "## Relevant Notes from Second Brain\n" + "\n\n".join(snippets)
                # Cap notes to notes_max_tokens
                if estimate_tokens(combined_notes) > self.notes_max_tokens:
                    combined_notes = combined_notes[: self.notes_max_tokens * 4]
                notes_tokens = estimate_tokens(combined_notes)
                notes_section = combined_notes
                system_parts.append(notes_section)
                reasons.append("retrieved_notes")

        full_system_prompt = "\n\n".join(system_parts)
        total_system_tokens = estimate_tokens(full_system_prompt)

        # 3. User Query tokens
        user_tokens = estimate_tokens(user_query) + 4

        # 4. History trimming: calculate remaining budget for history
        used_so_far = total_system_tokens + user_tokens + 8
        remaining_for_history = max(0, self.max_total_tokens - used_so_far)

        kept_history: list[dict[str, Any]] = []
        history_tokens = 0

        # Traverse history backwards (most recent first) to keep recent turns
        for msg in reversed(history):
            msg_tokens = estimate_tokens(msg.get("content", "")) + 4
            for tc in msg.get("tool_calls", []) or []:
                msg_tokens += estimate_tokens(tc)

            if history_tokens + msg_tokens <= remaining_for_history:
                kept_history.insert(0, msg)
                history_tokens += msg_tokens
            else:
                break

        if kept_history:
            reasons.append(f"history_turns={len(kept_history)}")

        # Construct final message array
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": full_system_prompt},
            *kept_history,
            {"role": "user", "content": user_query},
        ]

        total_tokens = total_system_tokens + history_tokens + user_tokens
        breakdown = ContextBreakdown(
            system_tokens=base_sys_tokens,
            core_memory_tokens=core_mem_tokens,
            notes_tokens=notes_tokens,
            user_tokens=user_tokens,
            history_tokens=history_tokens,
            total_tokens=total_tokens,
            reasons=reasons,
        )

        logger.info(breakdown.log_summary())
        return messages, breakdown

