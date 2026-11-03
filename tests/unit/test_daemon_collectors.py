"""Unit tests for briefing collectors and 10 Today.md fixtures (P5-T3)."""

import datetime as dt
from pathlib import Path

from architect.daemon.collectors import (
    BriefingDataCollector,
    parse_schedule_markdown,
)
from architect.memory.facts import FactStore


def test_fixture_1_standard_schedule():
    text = """# Schedule — 2026-11-04
## Events
- 09:00 - 10:00: Team Standup
- 14:00 - 15:30: Design Review

## Tasks
- [ ] Implement briefing generator
- [ ] Fix memory edge case
- [x] Completed item from yesterday
"""
    events, tasks = parse_schedule_markdown(text)
    assert len(events) == 2
    assert "09:00 - 10:00: Team Standup" in events[0]
    assert len(tasks) == 2
    assert "Implement briefing generator" in tasks
    assert "Completed item from yesterday" not in tasks


def test_fixture_2_empty_file():
    events, tasks = parse_schedule_markdown("")
    assert events == []
    assert tasks == []


def test_fixture_3_whitespace_only():
    events, tasks = parse_schedule_markdown("   \n\n \t \r\n  ")
    assert events == []
    assert tasks == []


def test_fixture_4_malformed_corrupted():
    text = """### ??? ???
$$$ %%% ^^^
<<< broken html >>>
- not a valid time format
- [?] what is this checkbox
123456789
"""
    events, tasks = parse_schedule_markdown(text)
    assert events == []
    assert "not a valid time format" in tasks


def test_fixture_5_very_long_file():
    lines = [f"- {i:02d}:00: Event {i}" for i in range(500)]
    long_text = "\n".join(lines)
    events, _tasks = parse_schedule_markdown(long_text, max_lines=50)
    assert len(events) <= 50


def test_fixture_6_only_events():
    text = """
- 10:00: Coffee break
- 12:30 - 13:30: Lunch with Maria
- 16:00: Dentist
"""
    events, tasks = parse_schedule_markdown(text)
    assert len(events) == 3
    assert tasks == []


def test_fixture_7_only_tasks():
    text = """
- [ ] Task 1: Buy groceries
- [ ] Task 2: Call plumber
- [ ] Task 3: Finish report
"""
    events, tasks = parse_schedule_markdown(text)
    assert events == []
    assert len(tasks) == 3


def test_fixture_8_all_completed_tasks():
    text = """
- [x] Already done 1
- [x] Already done 2
- [x] Already done 3
"""
    events, tasks = parse_schedule_markdown(text)
    assert events == []
    assert tasks == []


def test_fixture_9_missing_file(tmp_path: Path):
    collector = BriefingDataCollector(schedule_dir=tmp_path / "nonexistent")
    data = collector.collect(dt.date(2026, 11, 4))
    assert data.events == []
    assert data.tasks == []


def test_fixture_10_mixed_bullets_and_unicode_dashes():
    text = (
        "* 09:00 — 10:00: Sprint Retrospective\n"
        "* 11:00 – 12:00: Architecture Meeting\n"  # noqa: RUF001
        "* Simple bullet task without checkbox\n"
    )
    events, tasks = parse_schedule_markdown(text)
    assert len(events) == 2
    assert "Sprint Retrospective" in events[0]
    assert "Architecture Meeting" in events[1]
    assert "Simple bullet task without checkbox" in tasks


def test_briefing_data_collector_end_to_end(tmp_path: Path):
    sched_dir = tmp_path / "Schedule"
    sched_dir.mkdir()
    journal_dir = tmp_path / "Journal"
    journal_dir.mkdir()

    # Create Today's schedule
    (sched_dir / "Today.md").write_text(
        """# Today
- 09:00 - 09:30: Kickoff
- [ ] Ship MVP
""",
        encoding="utf-8",
    )

    # Create yesterday's journal
    yesterday = dt.date(2026, 11, 3)
    (journal_dir / f"{yesterday.isoformat()}.md").write_text(
        "# Journal 2026-11-03\n\nMorning reflection.\n\nEvening: Finalized all P4 memory tests successfully.",
        encoding="utf-8",
    )

    # Create fact store
    mem_db = tmp_path / "mem.sqlite"
    store = FactStore(db_path=mem_db)
    store.remember("Prefers brief responses in the morning", category="preferences")

    collector = BriefingDataCollector(
        schedule_dir=sched_dir,
        journal_dir=journal_dir,
        fact_store=store,
    )

    data = collector.collect(dt.date(2026, 11, 4))
    assert len(data.events) == 1
    assert "09:00 - 09:30: Kickoff" in data.events[0]
    assert len(data.tasks) == 1
    assert "Ship MVP" in data.tasks[0]
    assert "Finalized all P4 memory tests" in data.yesterday_journal
    assert len(data.facts) == 1

    prompt_context = data.format_prompt_data()
    assert "SCHEDULED EVENTS FOR TODAY" in prompt_context
    assert "YESTERDAY'S RECAP" in prompt_context

    fallback = data.format_fallback_briefing(user_address="sir")
    assert "Good morning, sir" in fallback
    assert "Kickoff" in fallback
    assert "Ship MVP" in fallback
