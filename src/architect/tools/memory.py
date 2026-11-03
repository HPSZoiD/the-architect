"""Memory tools for managing long-term user facts (P4-T5, P4-T6)."""

from __future__ import annotations

from typing import Any, ClassVar

from architect.memory.facts import FactStore
from architect.tools.base import RiskLevel, Tool, ToolExecutionError


class RememberFactTool(Tool):
    name: ClassVar[str] = "remember_fact"
    description: ClassVar[str] = (
        "Remember a permanent fact or preference about the user (e.g. name, work routines, preferred tone). "
        "Requires confirmation."
    )
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "fact": {
                "type": "string",
                "description": "The piece of information to remember.",
                "minLength": 1,
            },
            "category": {
                "type": "string",
                "description": "Optional category (e.g. 'preference', 'routine', 'identity', 'work').",
            },
        },
        "required": ["fact"],
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.CONFIRM

    def __init__(self, store: FactStore) -> None:
        self.store = store

    async def run(self, args: dict[str, Any]) -> str:
        fact_text = str(args.get("fact", "")).strip()
        cat = str(args.get("category", "general")).strip()
        if not fact_text:
            raise ToolExecutionError("Fact text cannot be empty.")

        try:
            stored = self.store.remember(fact_text, category=cat, source="user_direct")
            return f"Remembered: '{stored.fact}' (ID: {stored.id}, category: {stored.category})."
        except Exception as exc:
            raise ToolExecutionError(f"Failed to store fact: {exc}") from exc


class ForgetFactTool(Tool):
    name: ClassVar[str] = "forget_fact"
    description: ClassVar[str] = (
        "Remove a previously remembered fact about the user by ID. Requires confirmation."
    )
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "id": {
                "type": "string",
                "description": "The ID of the fact to remove.",
            },
        },
        "required": ["id"],
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.CONFIRM

    def __init__(self, store: FactStore) -> None:
        self.store = store

    async def run(self, args: dict[str, Any]) -> str:
        fact_id = str(args.get("id", "")).strip()
        if not fact_id:
            raise ToolExecutionError("Fact ID cannot be empty.")

        ok = self.store.forget(fact_id)
        if not ok:
            return f"No stored fact found with ID '{fact_id}'."
        return f"Forgot fact with ID '{fact_id}'."


class ListFactsTool(Tool):
    name: ClassVar[str] = "list_facts"
    description: ClassVar[str] = "List what the assistant currently remembers about the user."
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "category": {
                "type": "string",
                "description": "Optional category to filter by.",
            },
        },
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.SAFE

    def __init__(self, store: FactStore) -> None:
        self.store = store

    async def run(self, args: dict[str, Any]) -> str:
        cat = args.get("category")
        category_str = str(cat).strip() if cat else None

        facts = self.store.list_facts(category=category_str)
        if not facts:
            if category_str:
                return f"No remembered facts found under category '{category_str}'."
            return "I don't have any saved facts about you yet."

        lines = [f"- [{f.id}] ({f.category}): {f.fact}" for f in facts]
        return f"Remembered facts ({len(facts)}):\n" + "\n".join(lines)
