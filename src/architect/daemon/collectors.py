"""Briefing data collectors for schedule, reminders, journal, and memory (P5-T3)."""

from __future__ import annotations

import contextlib
import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path

from architect.core.logging_setup import get_logger
from architect.memory.facts import FactStore
from architect.scheduler.service import ReminderService

logger = get_logger("daemon.collectors")

TIME_EVENT_RE = re.compile(
    r"^[-*]\s*(\d{1,2}:\d{2}(?:\s*-\s*\d{1,2}:\d{2})?)\s*[:—–-]?\s*(.+)$"  # noqa: RUF001
)
TODO_RE = re.compile(r"^[-*]\s*\[ \]\s*(.+)$")


def parse_schedule_markdown(text: str, *, max_lines: int = 100) -> tuple[list[str], list[str]]:
    """Parse schedule markdown extracting (events, pending_tasks).

    Never raises on malformed, huge, or corrupted input.
    """
    clean = text.strip()
    if not clean:
        return [], []

    events: list[str] = []
    tasks: list[str] = []

    lines = clean.splitlines()[:max_lines]
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#"):
            continue

        # Check for uncompleted todo: - [ ] Task
        todo_match = TODO_RE.match(s)
        if todo_match:
            task_desc = todo_match.group(1).strip()
            if task_desc:
                tasks.append(task_desc)
            continue

        # Check for timed event: - 09:00 - 10:00 Standup
        time_match = TIME_EVENT_RE.match(s)
        if time_match:
            time_span = time_match.group(1).strip()
            desc = time_match.group(2).strip()
            if desc:
                events.append(f"{time_span}: {desc}")
            continue

        # If bullet point under Events section or plain bullet
        if s.startswith(("- ", "* ")):
            bullet_text = s[2:].strip()
            if bullet_text and not bullet_text.startswith("[x]"):
                tasks.append(bullet_text)

    return events, tasks


@dataclass(slots=True)
class BriefingData:
    date: str
    events: list[str] = field(default_factory=list)
    tasks: list[str] = field(default_factory=list)
    today_reminders: list[str] = field(default_factory=list)
    missed_reminders: list[str] = field(default_factory=list)
    yesterday_journal: str = ""
    facts: list[str] = field(default_factory=list)

    def format_prompt_data(self) -> str:
        """Format raw collected data into structured context for the briefing LLM."""
        sections = [f"Date: {self.date}"]

        if self.missed_reminders:
            sections.append("MISSED REMINDERS (Action required):")
            for r in self.missed_reminders:
                sections.append(f"- {r}")

        if self.events:
            sections.append("SCHEDULED EVENTS FOR TODAY:")
            for ev in self.events:
                sections.append(f"- {ev}")
        else:
            sections.append("SCHEDULED EVENTS FOR TODAY:\n- None scheduled.")

        if self.today_reminders:
            sections.append("REMINDERS SET FOR TODAY:")
            for rem in self.today_reminders:
                sections.append(f"- {rem}")

        if self.tasks:
            sections.append("PRIORITY TASKS:")
            for t in self.tasks:
                sections.append(f"- {t}")

        if self.yesterday_journal:
            sections.append(f"YESTERDAY'S RECAP:\n{self.yesterday_journal}")

        return "\n\n".join(sections)

    def format_fallback_briefing(self, *, user_address: str = "sir") -> str:
        """Deterministic templated briefing when LLM is unavailable (P5-T8)."""
        lines = [f"Good morning, {user_address}. Here is your briefing for {self.date}."]

        if self.missed_reminders:
            lines.append(f"Notice: You missed {len(self.missed_reminders)} reminder while offline.")

        if self.events:
            ev_count = len(self.events)
            lines.append(f"You have {ev_count} scheduled event{'s' if ev_count > 1 else ''} today: " + "; ".join(self.events) + ".")
        else:
            lines.append("You have no events on your calendar today.")

        if self.today_reminders:
            lines.append(f"You have {len(self.today_reminders)} active reminder{'s' if len(self.today_reminders) > 1 else ''} set.")

        if self.tasks:
            top_tasks = self.tasks[:3]
            lines.append("Key tasks to focus on: " + ", ".join(top_tasks) + ".")

        lines.append("How can I assist you today?")
        return " ".join(lines)


class BriefingDataCollector:
    """Collects briefing data across schedule files, reminders, journal, and memory."""

    def __init__(
        self,
        *,
        schedule_dir: str | Path = "~/Schedule",
        journal_dir: str | Path = "~/Journal",
        reminder_service: ReminderService | None = None,
        fact_store: FactStore | None = None,
    ) -> None:
        self.schedule_dir = Path(schedule_dir).expanduser()
        self.journal_dir = Path(journal_dir).expanduser()
        self.reminder_service = reminder_service
        self.fact_store = fact_store

    def collect(self, target_date: dt.date | None = None) -> BriefingData:
        """Collect all briefing inputs. Fails soft on missing or corrupted data."""
        today = target_date or dt.date.today()
        date_str = today.isoformat()
        yesterday_str = (today - dt.timedelta(days=1)).isoformat()

        # 1. Schedule & Today's tasks (fails soft)
        events: list[str] = []
        tasks: list[str] = []
        today_file = self.schedule_dir / f"{date_str}.md"
        if not today_file.is_file():
            today_file = self.schedule_dir / "Today.md"

        if today_file.is_file():
            with contextlib.suppress(Exception):
                text = today_file.read_text(encoding="utf-8", errors="replace")
                events, tasks = parse_schedule_markdown(text)

        # 2. Today's active reminders & missed reminders (fails soft)
        today_reminders: list[str] = []
        missed_reminders: list[str] = []
        if self.reminder_service:
            with contextlib.suppress(Exception):
                for rem in self.reminder_service.list_reminders():
                    if rem.run_time.date() == today:
                        today_reminders.append(f"{rem.run_time.strftime('%I:%M %p')}: {rem.message}")

            with contextlib.suppress(Exception):
                for missed in self.reminder_service.get_missed_reminders():
                    time_info = f" ({missed.get('scheduled_run_time', '')})" if missed.get("scheduled_run_time") else ""
                    missed_reminders.append(f"Job {missed['job_id']}{time_info}")

        # 3. Yesterday's journal tail (fails soft)
        yesterday_journal = ""
        yesterday_file = self.journal_dir / f"{yesterday_str}.md"
        if yesterday_file.is_file():
            with contextlib.suppress(Exception):
                content = yesterday_file.read_text(encoding="utf-8", errors="replace").strip()
                # Take last 300 characters or last paragraph
                paragraphs = [p.strip() for p in content.split("\n\n") if p.strip()]
                if paragraphs:
                    yesterday_journal = paragraphs[-1]

        # 4. User profile facts (fails soft)
        facts: list[str] = []
        if self.fact_store:
            with contextlib.suppress(Exception):
                facts = [f.fact for f in self.fact_store.list_facts()]

        return BriefingData(
            date=date_str,
            events=events,
            tasks=tasks,
            today_reminders=today_reminders,
            missed_reminders=missed_reminders,
            yesterday_journal=yesterday_journal,
            facts=facts,
        )
