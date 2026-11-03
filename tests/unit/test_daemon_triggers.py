"""Unit tests for briefing trigger logic, DND, state persistence, and politeness (P5-T5, P5-T6, P5-T7)."""

import asyncio
import datetime as dt
from pathlib import Path

import pytest

from architect.daemon.politeness import BriefingPlaybackController
from architect.daemon.trigger import BriefingTriggerManager


def test_trigger_manager_once_per_day(tmp_path: Path):
    state_file = tmp_path / "trigger_state.json"
    mgr = BriefingTriggerManager(state_path=state_file, earliest_time=dt.time(5, 0))

    # Day 1: 04:30 (before earliest time) -> False
    early_dt = dt.datetime(2026, 11, 4, 4, 30, tzinfo=dt.UTC)
    assert mgr.should_trigger(early_dt) is False

    # Day 1: 07:00 -> True
    morning_dt = dt.datetime(2026, 11, 4, 7, 0, tzinfo=dt.UTC)
    assert mgr.should_trigger(morning_dt) is True

    # Record triggered
    mgr.record_triggered(morning_dt)

    # Re-check on Day 1: 07:15 -> False (never repeat on same day!)
    later_dt = dt.datetime(2026, 11, 4, 7, 15, tzinfo=dt.UTC)
    assert mgr.should_trigger(later_dt) is False

    # Simulate restart by creating new instance loading same state file
    mgr2 = BriefingTriggerManager(state_path=state_file, earliest_time=dt.time(5, 0))
    assert mgr2.should_trigger(later_dt) is False

    # Day 2: 07:00 -> True
    next_day_dt = dt.datetime(2026, 11, 5, 7, 0, tzinfo=dt.UTC)
    assert mgr2.should_trigger(next_day_dt) is True


def test_trigger_manager_dnd_window(tmp_path: Path):
    mgr = BriefingTriggerManager(
        state_path=tmp_path / "dnd_state.json",
        earliest_time=dt.time(5, 0),
        dnd_start=dt.time(22, 0),
        dnd_end=dt.time(6, 0),
        dnd_enabled=True,
    )
    # 23:00 is inside DND
    night_dt = dt.datetime(2026, 11, 4, 23, 0, tzinfo=dt.UTC)
    assert mgr.is_in_dnd(night_dt.time()) is True
    assert mgr.should_trigger(night_dt) is False

    # 05:30 is inside DND (ends at 6)
    early_dt = dt.datetime(2026, 11, 4, 5, 30, tzinfo=dt.UTC)
    assert mgr.is_in_dnd(early_dt.time()) is True
    assert mgr.should_trigger(early_dt) is False

    # 06:15 is outside DND
    morning_dt = dt.datetime(2026, 11, 4, 6, 15, tzinfo=dt.UTC)
    assert mgr.is_in_dnd(morning_dt.time()) is False
    assert mgr.should_trigger(morning_dt) is True


@pytest.mark.asyncio
async def test_politeness_skip():
    spoken_chunks: list[str] = []

    async def mock_speak(text: str) -> None:
        spoken_chunks.append("start")
        # Simulate long speech playback
        await asyncio.sleep(2.0)
        spoken_chunks.append("end")

    controller = BriefingPlaybackController(
        speak_fn=mock_speak,
        pause_media_enabled=False,
    )

    # Start briefing in background
    task = asyncio.create_task(controller.deliver_briefing("Hello world", audio_available=True))

    await asyncio.sleep(0.05)
    assert controller.is_speaking is True
    # User calls skip
    controller.skip()

    await task
    assert controller.is_speaking is False
    # "end" should never have been appended because it was cancelled early
    assert "end" not in spoken_chunks


@pytest.mark.asyncio
async def test_politeness_notification_fallback():
    # If audio_available is False or speak_fn is None, falls back to notification
    controller = BriefingPlaybackController(
        speak_fn=None,
        pause_media_enabled=False,
    )
    success = await controller.deliver_briefing("Notification test script", audio_available=False)
    # On Windows or non-audio, should return boolean result without crashing
    assert isinstance(success, bool)
