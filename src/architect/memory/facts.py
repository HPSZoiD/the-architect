"""Persistent agent memory backed by SQLite (P4-T5, P4-T6)."""

from __future__ import annotations

import datetime
import json
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from architect.core.logging_setup import get_logger


@dataclass(slots=True)
class Fact:
    id: str
    fact: str
    category: str
    source: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "fact": self.fact,
            "category": self.category,
            "source": self.source,
            "created_at": self.created_at,
        }


@dataclass(slots=True)
class Summary:
    id: str
    summary: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "summary": self.summary,
            "created_at": self.created_at,
        }


class FactStore:
    """Stores user facts and rolling conversation summaries in SQLite."""

    def __init__(self, db_path: str | Path = "~/.architect/memory.sqlite") -> None:
        if str(db_path) == ":memory:":
            self.db_path = Path(":memory:")
            self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        else:
            self.db_path = Path(db_path).expanduser().resolve()
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)

        self._conn.row_factory = sqlite3.Row
        self._logger = get_logger("memory.facts")
        self._init_db()

    def _init_db(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS facts (
                    id TEXT PRIMARY KEY,
                    fact TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    source TEXT NOT NULL DEFAULT 'user_direct',
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS summaries (
                    id TEXT PRIMARY KEY,
                    summary TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def remember(
        self,
        fact: str,
        *,
        category: str = "general",
        source: str = "user_direct",
        fact_id: str | None = None,
    ) -> Fact:
        """Store a new fact about the user."""
        clean_fact = fact.strip()
        if not clean_fact:
            raise ValueError("Fact cannot be empty.")

        fid = fact_id or uuid.uuid4().hex[:8]
        now_iso = datetime.datetime.now(datetime.UTC).isoformat()
        clean_cat = category.strip().lower() or "general"
        clean_src = source.strip() or "user_direct"

        with self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO facts (id, fact, category, source, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (fid, clean_fact, clean_cat, clean_src, now_iso),
            )

        self._logger.info("remembered fact", extra={"id": fid, "category": clean_cat})
        return Fact(
            id=fid, fact=clean_fact, category=clean_cat, source=clean_src, created_at=now_iso
        )

    def forget(self, fact_id: str) -> bool:
        """Remove a fact by ID. Returns True if deleted."""
        with self._conn:
            cursor = self._conn.execute("DELETE FROM facts WHERE id = ?", (fact_id.strip(),))
            deleted = cursor.rowcount > 0

        if deleted:
            self._logger.info("forgot fact", extra={"id": fact_id})
        return deleted

    def list_facts(self, *, category: str | None = None) -> list[Fact]:
        """List stored facts, optionally filtered by category."""
        if category:
            cursor = self._conn.execute(
                "SELECT id, fact, category, source, created_at FROM facts WHERE category = ? ORDER BY created_at ASC, rowid ASC",
                (category.strip().lower(),),
            )
        else:
            cursor = self._conn.execute(
                "SELECT id, fact, category, source, created_at FROM facts ORDER BY created_at ASC, rowid ASC"
            )

        rows = cursor.fetchall()
        return [
            Fact(
                id=r["id"],
                fact=r["fact"],
                category=r["category"],
                source=r["source"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def add_summary(self, summary: str) -> Summary:
        """Store a rolling session summary."""
        clean_summary = summary.strip()
        if not clean_summary:
            raise ValueError("Summary cannot be empty.")

        sid = uuid.uuid4().hex[:8]
        now_iso = datetime.datetime.now(datetime.UTC).isoformat()
        with self._conn:
            self._conn.execute(
                "INSERT INTO summaries (id, summary, created_at) VALUES (?, ?, ?)",
                (sid, clean_summary, now_iso),
            )
        return Summary(id=sid, summary=clean_summary, created_at=now_iso)

    def get_recent_summaries(self, limit: int = 3) -> list[Summary]:
        """Retrieve recent conversation summaries."""
        cursor = self._conn.execute(
            "SELECT id, summary, created_at FROM summaries ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        )
        rows = cursor.fetchall()
        return [
            Summary(id=r["id"], summary=r["summary"], created_at=r["created_at"])
            for r in reversed(rows)
        ]

    def build_core_memory_block(self, *, max_chars: int = 3200) -> str:
        """Format facts into a bounded block for injection into system prompts (<= 800 tokens / 3200 chars)."""
        facts = self.list_facts()
        if not facts:
            return ""

        lines = ["## Core Memory (Facts about the user)"]
        char_count = len(lines[0])

        for f in facts:
            line = f"- [{f.id}] ({f.category}): {f.fact}"
            if char_count + len(line) + 1 > max_chars:
                lines.append("- ... [more facts truncated to fit memory budget]")
                break
            lines.append(line)
            char_count += len(line) + 1

        return "\n".join(lines)

    def export_json(self) -> str:
        """Export all stored facts and summaries to JSON string."""
        facts = [f.to_dict() for f in self.list_facts()]
        summaries = [s.to_dict() for s in self.get_recent_summaries(limit=1000)]
        data = {
            "version": 1,
            "exported_at": datetime.datetime.now(datetime.UTC).isoformat(),
            "facts": facts,
            "summaries": summaries,
        }
        return json.dumps(data, indent=2, ensure_ascii=False)

    def wipe(self) -> None:
        """Permanently delete all facts and summaries."""
        with self._conn:
            self._conn.execute("DELETE FROM facts")
            self._conn.execute("DELETE FROM summaries")
        self._logger.warning("wiped all memory")

    def close(self) -> None:
        self._conn.close()
