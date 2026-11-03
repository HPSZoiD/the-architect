"""Notes search tool with hybrid vector + keyword matching and date filtering (P4-T3)."""

from __future__ import annotations

import calendar
import datetime as dt
import re
from typing import Any, ClassVar

from architect.memory.index import NoteIndex
from architect.tools.base import RiskLevel, Tool
from architect.tools.permissions import PermissionManager, delimit_untrusted_data

WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def parse_date_query(
    phrase: str, *, now: dt.date | None = None
) -> tuple[str | None, str | None]:
    """Parse natural language date phrases into (start_date, end_date) in YYYY-MM-DD format."""
    raw = phrase.strip().lower()
    if not raw:
        return None, None

    today = now or dt.date.today()

    # Exact date: YYYY-MM-DD
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return raw, raw

    # Month: YYYY-MM
    if re.fullmatch(r"\d{4}-\d{2}", raw):
        year, month = map(int, raw.split("-"))
        _, last_day = calendar.monthrange(year, month)
        return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last_day:02d}"

    # Range: YYYY-MM-DD to YYYY-MM-DD
    range_match = re.search(r"(\d{4}-\d{2}-\d{2})\s*(?:to|through|--?)\s*(\d{4}-\d{2}-\d{2})", raw)
    if range_match:
        return range_match.group(1), range_match.group(2)

    if raw == "today":
        d_str = today.isoformat()
        return d_str, d_str

    if raw == "yesterday":
        y_str = (today - dt.timedelta(days=1)).isoformat()
        return y_str, y_str

    if raw in ("last week", "past week"):
        start = (today - dt.timedelta(days=7)).isoformat()
        return start, today.isoformat()

    if raw in ("last month", "past month"):
        start = (today - dt.timedelta(days=30)).isoformat()
        return start, today.isoformat()

    if raw == "this week":
        # Monday of current week
        start = (today - dt.timedelta(days=today.weekday())).isoformat()
        return start, today.isoformat()

    if raw == "this month":
        start = f"{today.year:04d}-{today.month:02d}-01"
        return start, today.isoformat()

    # Weekday parsing: e.g. "last tuesday", "tuesday", "last friday"
    weekday_match = re.search(r"(?:last\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)", raw)
    if weekday_match:
        target_wd = WEEKDAYS[weekday_match.group(1)]
        # Days back to most recent occurrence
        days_back = (today.weekday() - target_wd) % 7
        if days_back == 0:
            days_back = 7  # "last Tuesday" on a Tuesday means 7 days ago
        target_date = today - dt.timedelta(days=days_back)
        d_str = target_date.isoformat()
        return d_str, d_str

    return None, None


class SearchNotesTool(Tool):
    """Tool for searching personal notes and journal entries with hybrid matching."""

    name = "search_notes"
    description = (
        "Search personal notes, journal entries, and documentation for relevant snippets. "
        "Supports semantic queries and optional date range filters (e.g. 'yesterday', 'last Tuesday', '2026-11-03')."
    )
    risk_level = RiskLevel.SAFE
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Keywords or semantic question to search for in notes",
            },
            "date_range": {
                "type": "string",
                "description": "Optional date filter: 'yesterday', 'last week', 'last Tuesday', '2026-11-03', or '2026-11-01 to 2026-11-05'",
            },
            "k": {
                "type": "integer",
                "description": "Maximum number of snippets to return (default: 5)",
            },
        },
        "required": ["query"],
    }

    def __init__(
        self,
        index: NoteIndex,
        *,
        permissions: PermissionManager | None = None,
        hybrid_alpha: float = 0.7,
    ) -> None:
        self.index = index
        self.permissions = permissions
        self.hybrid_alpha = hybrid_alpha

    async def run(self, args: dict[str, Any]) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            return "No query provided."

        raw_k = args.get("k", 5)
        try:
            k = max(1, min(20, int(raw_k)))
        except (ValueError, TypeError):
            k = 5

        start_date = None
        end_date = None
        date_range_arg = args.get("date_range")
        if date_range_arg:
            start_date, end_date = parse_date_query(str(date_range_arg))

        results = self.index.search(
            query,
            start_date=start_date,
            end_date=end_date,
            k=k,
            hybrid_alpha=self.hybrid_alpha,
        )

        if not results:
            if date_range_arg:
                return f"No relevant notes found for query: '{query}' within date range '{date_range_arg}'."
            return f"No relevant notes found for query: '{query}'."

        formatted_snippets: list[str] = []
        for i, res in enumerate(results, start=1):
            date_info = f" | Date: {res.date}" if res.date else ""
            heading_info = f" | Section: {res.heading}" if res.heading else ""
            header = f"[{i}] {res.path}{date_info}{heading_info} (relevance: {res.score:.2f})"
            snippet_body = res.content.strip()
            formatted_snippets.append(f"{header}\n{snippet_body}")

        full_output = "\n\n---\n\n".join(formatted_snippets)
        return delimit_untrusted_data(full_output, source="notes")
