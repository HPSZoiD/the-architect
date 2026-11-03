"""Daily briefing trigger logic with state persistence and DND controls (P5-T5)."""

from __future__ import annotations

import contextlib
import datetime as dt
import json
from pathlib import Path
from typing import Any

from architect.core.logging_setup import get_logger

logger = get_logger("daemon.trigger")


class BriefingTriggerManager:
    """Controls when the daily morning briefing is eligible to trigger.

    Guarantees:
    - Exactly once per day.
    - Only after `earliest_hour` (default 05:00).
    - Respects Do Not Disturb (DND) window.
    - Survives machine restarts and sleep/wake cycles via persistent JSON state.
    """

    def __init__(
        self,
        *,
        state_path: str | Path = "~/.architect/briefing_state.json",
        earliest_time: dt.time = dt.time(5, 0),
        dnd_start: dt.time = dt.time(22, 0),
        dnd_end: dt.time = dt.time(5, 0),
        dnd_enabled: bool = True,
    ) -> None:
        self.state_path = Path(state_path).expanduser().resolve()
        self.earliest_time = earliest_time
        self.dnd_start = dnd_start
        self.dnd_end = dnd_end
        self.dnd_enabled = dnd_enabled
        self._state: dict[str, Any] = self._load_state()

    def _load_state(self) -> dict[str, Any]:
        if self.state_path.is_file():
            with contextlib.suppress(Exception):
                return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {}

    def _save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(Exception):
            self.state_path.write_text(json.dumps(self._state, indent=2), encoding="utf-8")

    def is_in_dnd(self, current_time: dt.time) -> bool:
        """Check if current time is within Do Not Disturb window."""
        if not self.dnd_enabled:
            return False

        if self.dnd_start > self.dnd_end:
            # Over midnight: e.g. 22:00 to 05:00
            return current_time >= self.dnd_start or current_time < self.dnd_end
        return self.dnd_start <= current_time < self.dnd_end

    def should_trigger(self, now: dt.datetime | None = None) -> bool:
        """Evaluate if morning briefing should fire now."""
        current_dt = now or dt.datetime.now().astimezone()
        today_str = current_dt.date().isoformat()
        current_time = current_dt.time()

        # 1. Already briefed today?
        last_briefed = self._state.get("last_briefed_date")
        if last_briefed == today_str:
            return False

        # 2. Before earliest allowed briefing time?
        if current_time < self.earliest_time:
            return False

        # 3. Inside Do Not Disturb?
        return not self.is_in_dnd(current_time)

    def record_triggered(self, now: dt.datetime | None = None) -> None:
        """Record successful briefing delivery for today."""
        current_dt = now or dt.datetime.now().astimezone()
        self._state["last_briefed_date"] = current_dt.date().isoformat()
        self._state["last_briefed_time"] = current_dt.isoformat()
        self._save_state()
        logger.info(f"Recorded morning briefing completion for {self._state['last_briefed_date']}")

    def last_briefing_time(self) -> str | None:
        return self._state.get("last_briefed_time")

    def reset(self) -> None:
        """Reset state (allows briefing again on the same day)."""
        self._state.clear()
        if self.state_path.is_file():
            with contextlib.suppress(OSError):
                self.state_path.unlink()
