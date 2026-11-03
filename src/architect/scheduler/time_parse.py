"""Natural-language time parsing and validation for scheduling (P3-T4)."""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass


class TimeParseError(ValueError):
    """Base error for time parsing and validation."""


class PastTimeError(TimeParseError):
    """Raised when the specified time has already passed."""


class AmbiguousTimeError(TimeParseError):
    """Raised when an expression is ambiguous and requires clarification."""


@dataclass(slots=True)
class ParsedTime:
    target: datetime.datetime
    original: str
    is_relative: bool

    @property
    def isoformat(self) -> str:
        return self.target.isoformat()


_RELATIVE_RE = re.compile(
    r"^(?:in\s+)?(\d+)\s*(s|sec|seconds?|m|min|mins|minutes?|h|hr|hrs|hours?|d|days?|w|weeks?)$",
    re.IGNORECASE,
)

_CLOCK_RE = re.compile(
    r"^(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$",
    re.IGNORECASE,
)

_DAY_KEYWORD_RE = re.compile(
    r"^(today|tomorrow|tonight)\s*(?:at\s+)?(?:(\d{1,2})(?::(\d{2}))?\s*(am|pm)?)?$",
    re.IGNORECASE,
)


def parse_time(
    phrase: str,
    *,
    now: datetime.datetime | None = None,
    tz: datetime.tzinfo | None = None,
) -> ParsedTime:
    """Parse a time string into an absolute datetime with timezone awareness.

    Supports:
      - ISO-8601 strings (e.g. "2026-11-04T16:00:00")
      - Relative offsets: "in 20 minutes", "10 seconds", "in 2 hours", "1 day"
      - Clock times: "4 PM", "4:30 pm", "16:00", "at 9 am"
      - Relative day times: "tomorrow at 4 PM", "tonight", "today at 5 pm"

    Raises:
      - `AmbiguousTimeError` if time is ambiguous (e.g. "at 4" without AM/PM).
      - `PastTimeError` if resolved time is in the past.
      - `TimeParseError` if unparseable.
    """
    raw = phrase.strip()
    if not raw:
        raise TimeParseError("Time phrase cannot be empty.")

    current = now or datetime.datetime.now(tz or datetime.datetime.now().astimezone().tzinfo)
    if current.tzinfo is None:
        current = current.replace(tzinfo=tz or datetime.datetime.now().astimezone().tzinfo)
    active_tz = current.tzinfo

    # 1. Try ISO-8601 direct parse
    dt: datetime.datetime | None = None
    try:
        dt = datetime.datetime.fromisoformat(raw)
    except (ValueError, TypeError):
        dt = None

    if dt is not None:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=active_tz)
        if dt < current - datetime.timedelta(seconds=5):
            raise PastTimeError(f"Specified time '{raw}' is in the past.")
        return ParsedTime(target=dt, original=raw, is_relative=False)

    # 2. Relative offsets: "in 20 minutes", "in 2 hours", etc.
    rel_match = _RELATIVE_RE.match(raw)
    if rel_match:
        qty = int(rel_match.group(1))
        unit = rel_match.group(2).lower()
        delta: datetime.timedelta
        if unit.startswith("s"):
            delta = datetime.timedelta(seconds=qty)
        elif unit.startswith("m"):
            delta = datetime.timedelta(minutes=qty)
        elif unit.startswith("h"):
            delta = datetime.timedelta(hours=qty)
        elif unit.startswith("d"):
            delta = datetime.timedelta(days=qty)
        elif unit.startswith("w"):
            delta = datetime.timedelta(weeks=qty)
        else:
            raise TimeParseError(f"Unsupported time unit '{unit}'.")

        target = current + delta
        return ParsedTime(target=target, original=raw, is_relative=True)

    # 3. Relative days: "tomorrow at 4 PM", "tonight", "today at 10 am"
    day_match = _DAY_KEYWORD_RE.match(raw)
    if day_match:
        day_kw = day_match.group(1).lower()
        h_str = day_match.group(2)
        m_str = day_match.group(3)
        ampm = day_match.group(4)

        base_date = current.date()
        if day_kw == "tomorrow":
            base_date += datetime.timedelta(days=1)

        if h_str is not None:
            hour = int(h_str)
            minute = int(m_str or 0)
            if ampm is None:
                if 1 <= hour <= 12:
                    raise AmbiguousTimeError(
                        f"Time '{raw}' is ambiguous. Please specify AM or PM (e.g. '{day_kw} at {hour} PM')."
                    )
            else:
                ampm_lower = ampm.lower()
                if ampm_lower == "pm" and hour < 12:
                    hour += 12
                elif ampm_lower == "am" and hour == 12:
                    hour = 0
            target = datetime.datetime.combine(
                base_date, datetime.time(hour, minute), tzinfo=active_tz
            )
        else:
            # Default named day time
            if day_kw == "tonight":
                target = datetime.datetime.combine(
                    base_date, datetime.time(20, 0), tzinfo=active_tz
                )
            elif day_kw == "tomorrow":
                target = datetime.datetime.combine(base_date, datetime.time(9, 0), tzinfo=active_tz)
            else:
                raise AmbiguousTimeError("Please specify a time for today (e.g. 'today at 4 PM').")

        if target < current - datetime.timedelta(seconds=5):
            raise PastTimeError(
                f"The time '{raw}' resolved to {target.isoformat()} which is in the past."
            )
        return ParsedTime(target=target, original=raw, is_relative=False)

    # 4. Standalone Clock Times: "4 PM", "4:30 pm", "16:00", "at 9 am", "at 4"
    clock_match = _CLOCK_RE.match(raw)
    if clock_match:
        hour = int(clock_match.group(1))
        minute = int(clock_match.group(2) or 0)
        ampm = clock_match.group(3)

        if ampm is None:
            if 1 <= hour <= 12:
                raise AmbiguousTimeError(
                    f"Time '{raw}' is ambiguous. Please specify AM or PM (e.g. '{hour} AM' or '{hour} PM')."
                )
        else:
            ampm_lower = ampm.lower()
            if ampm_lower == "pm" and hour < 12:
                hour += 12
            elif ampm_lower == "am" and hour == 12:
                hour = 0

        target = datetime.datetime.combine(
            current.date(), datetime.time(hour, minute), tzinfo=active_tz
        )
        # If the time today has already passed, schedule for tomorrow
        if target < current - datetime.timedelta(seconds=5):
            target += datetime.timedelta(days=1)
        return ParsedTime(target=target, original=raw, is_relative=False)

    raise TimeParseError(
        f"Could not parse '{raw}' as a time expression. "
        "Use formats like 'in 20 minutes', '4 PM', 'tomorrow at 9 am', or ISO format."
    )
