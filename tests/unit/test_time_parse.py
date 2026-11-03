import datetime

import pytest

from architect.scheduler.time_parse import (
    AmbiguousTimeError,
    PastTimeError,
    TimeParseError,
    parse_time,
)

FIXED_NOW = datetime.datetime(2026, 11, 4, 14, 0, 0, tzinfo=datetime.UTC)  # 2:00 PM UTC


def test_relative_minutes():
    parsed = parse_time("in 20 minutes", now=FIXED_NOW)
    assert parsed.is_relative
    assert parsed.target == FIXED_NOW + datetime.timedelta(minutes=20)


def test_relative_hours_and_seconds():
    p_sec = parse_time("30 seconds", now=FIXED_NOW)
    assert p_sec.target == FIXED_NOW + datetime.timedelta(seconds=30)

    p_hr = parse_time("in 2 hours", now=FIXED_NOW)
    assert p_hr.target == FIXED_NOW + datetime.timedelta(hours=2)


def test_clock_time_future_today():
    # 4 PM is in the future relative to 2 PM
    parsed = parse_time("4 PM", now=FIXED_NOW)
    assert parsed.target == datetime.datetime(2026, 11, 4, 16, 0, 0, tzinfo=datetime.UTC)


def test_clock_time_past_today_rolls_to_tomorrow():
    # 10 AM is in the past for today (now is 2 PM), so rolls to tomorrow 10 AM
    parsed = parse_time("10 AM", now=FIXED_NOW)
    assert parsed.target == datetime.datetime(2026, 11, 5, 10, 0, 0, tzinfo=datetime.UTC)


def test_tomorrow_at_clock_time():
    parsed = parse_time("tomorrow at 4 PM", now=FIXED_NOW)
    assert parsed.target == datetime.datetime(2026, 11, 5, 16, 0, 0, tzinfo=datetime.UTC)


def test_tonight_keyword():
    parsed = parse_time("tonight", now=FIXED_NOW)
    assert parsed.target == datetime.datetime(2026, 11, 4, 20, 0, 0, tzinfo=datetime.UTC)


def test_ambiguous_time_raises():
    # "at 4" without AM/PM is ambiguous
    with pytest.raises(AmbiguousTimeError, match="specify AM or PM"):
        parse_time("at 4", now=FIXED_NOW)

    with pytest.raises(AmbiguousTimeError, match="specify AM or PM"):
        parse_time("tomorrow at 5", now=FIXED_NOW)


def test_past_iso_time_raises():
    past_iso = "2020-01-01T12:00:00+00:00"
    with pytest.raises(PastTimeError):
        parse_time(past_iso, now=FIXED_NOW)


def test_future_iso_time_succeeds():
    future_iso = "2026-12-01T10:00:00+00:00"
    parsed = parse_time(future_iso, now=FIXED_NOW)
    assert parsed.target == datetime.datetime.fromisoformat(future_iso)


def test_unparseable_phrase_raises():
    with pytest.raises(TimeParseError):
        parse_time("when the moon is full", now=FIXED_NOW)
