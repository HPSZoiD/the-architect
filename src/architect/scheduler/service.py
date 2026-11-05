"""Reminder service with SQLite job store (P3-T3, P3-T6)."""

from __future__ import annotations

import asyncio
import datetime
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from apscheduler.events import (
    EVENT_JOB_ERROR,
    EVENT_JOB_EXECUTED,
    EVENT_JOB_MISSED,
    JobExecutionEvent,
)
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from architect.core.logging_setup import get_logger
from architect.scheduler.time_parse import ParsedTime, parse_time

ReminderCallback = Callable[[str, str], Awaitable[None] | None]

_ACTIVE_DISPATCHER: ReminderCallback | None = None
_ACTIVE_LOOP: asyncio.AbstractEventLoop | None = None
_RUNNER_TASKS: set[asyncio.Task[Any]] = set()


def _reminder_job_runner(reminder_id: str, message: str) -> None:
    """Module-level entry point called by APScheduler when a job triggers.

    Must remain top-level so it can be unpickled from SQLite across restarts.
    Dispatches safely whether invoked from the asyncio thread or a thread pool.
    """
    if _ACTIVE_DISPATCHER is not None:
        res = _ACTIVE_DISPATCHER(reminder_id, message)
        if asyncio.iscoroutine(res):
            if _ACTIVE_LOOP is not None and _ACTIVE_LOOP.is_running():
                try:
                    # If we are already in the loop thread
                    current_loop = asyncio.get_running_loop()
                    if current_loop is _ACTIVE_LOOP:
                        task = current_loop.create_task(res)
                        _RUNNER_TASKS.add(task)
                        task.add_done_callback(_RUNNER_TASKS.discard)
                        return
                except RuntimeError:
                    pass
                asyncio.run_coroutine_threadsafe(res, _ACTIVE_LOOP)
            else:
                try:
                    loop = asyncio.get_running_loop()
                    task = loop.create_task(res)
                    _RUNNER_TASKS.add(task)
                    task.add_done_callback(_RUNNER_TASKS.discard)
                except RuntimeError:
                    asyncio.run(res)


@dataclass(slots=True)
class Reminder:
    id: str
    run_time: datetime.datetime
    message: str

    def format_tts(self) -> str:
        """Human-readable, spoken string suitable for TTS."""
        time_str = self.run_time.strftime("%I:%M %p").lstrip("0")
        date_str = self.run_time.strftime("%A, %B %d")
        return f"Reminder: '{self.message}' scheduled for {time_str} on {date_str}."

    def format_listing(self) -> str:
        time_str = self.run_time.strftime("%Y-%m-%d %H:%M")
        return f"[{self.id}] {time_str} — {self.message}"


class ReminderService:
    """Persistent reminder service backed by APScheduler and SQLite."""

    def __init__(
        self,
        *,
        db_path: str | Path = "~/.architect/jobs.sqlite",
        on_fire: ReminderCallback | None = None,
        misfire_grace_time: int = 3600,
    ) -> None:
        self.db_path = Path(db_path).expanduser().resolve()
        self.misfire_grace_time = misfire_grace_time
        self.on_fire = on_fire
        self._logger = get_logger("scheduler.service")
        self._missed_jobs: list[dict[str, Any]] = []

        if str(self.db_path) == ":memory:":
            db_url = "sqlite:///:memory:"
        else:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            db_url = f"sqlite:///{self.db_path}"

        self._scheduler = AsyncIOScheduler(
            jobstores={"default": SQLAlchemyJobStore(url=db_url)},
            job_defaults={
                "coalesce": True,
                "misfire_grace_time": misfire_grace_time,
                "max_instances": 3,
            },
        )
        self._scheduler.add_listener(
            self._on_event, EVENT_JOB_EXECUTED | EVENT_JOB_MISSED | EVENT_JOB_ERROR
        )

    def _on_event(self, event: JobExecutionEvent) -> None:
        if event.code == EVENT_JOB_MISSED:
            self._logger.warning("missed scheduled job", extra={"job_id": event.job_id})
            self._missed_jobs.append(
                {
                    "job_id": event.job_id,
                    "scheduled_run_time": (
                        event.scheduled_run_time.isoformat() if event.scheduled_run_time else None
                    ),
                }
            )

    async def start(self) -> None:
        global _ACTIVE_DISPATCHER, _ACTIVE_LOOP
        _ACTIVE_DISPATCHER = self._dispatch_fire
        _ACTIVE_LOOP = asyncio.get_running_loop()
        if not self._scheduler.running:
            self._scheduler.start()
            self._logger.info("reminder service started", extra={"db": str(self.db_path)})

    async def shutdown(self) -> None:
        global _ACTIVE_DISPATCHER, _ACTIVE_LOOP
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            self._logger.info("reminder service stopped")
        _ACTIVE_DISPATCHER = None
        _ACTIVE_LOOP = None

    async def _dispatch_fire(self, reminder_id: str, message: str) -> None:
        self._logger.info("reminder firing", extra={"id": reminder_id, "detail": message})
        if self.on_fire is not None:
            res = self.on_fire(reminder_id, message)
            if asyncio.iscoroutine(res):
                await res

    def set_reminder(
        self,
        when: str | datetime.datetime,
        message: str,
        *,
        reminder_id: str | None = None,
    ) -> Reminder:
        """Schedule a new reminder.

        `when` can be an ISO string, natural language phrase ('in 20 min', '4 PM'),
        or a datetime object.
        """
        if isinstance(when, datetime.datetime):
            target_dt = when
        else:
            parsed: ParsedTime = parse_time(when)
            target_dt = parsed.target

        rid = reminder_id or uuid.uuid4().hex[:8]
        clean_msg = message.strip()
        if not clean_msg:
            raise ValueError("Reminder message cannot be empty.")

        self._scheduler.add_job(
            _reminder_job_runner,
            trigger="date",
            run_date=target_dt,
            args=[rid, clean_msg],
            id=rid,
            replace_existing=True,
            misfire_grace_time=self.misfire_grace_time,
        )

        return Reminder(id=rid, run_time=target_dt, message=clean_msg)

    def list_reminders(self) -> list[Reminder]:
        """Return all upcoming scheduled reminders."""
        jobs = self._scheduler.get_jobs()
        reminders: list[Reminder] = []
        for job in jobs:
            if job.next_run_time is not None and job.args and len(job.args) >= 2:
                reminders.append(
                    Reminder(
                        id=str(job.args[0]),
                        run_time=job.next_run_time,
                        message=str(job.args[1]),
                    )
                )
        reminders.sort(key=lambda r: r.run_time)
        return reminders

    def cancel_reminder(self, reminder_id: str) -> bool:
        """Cancel a reminder by ID. Returns True if found and cancelled."""
        job = self._scheduler.get_job(reminder_id)
        if job is None:
            return False
        job.remove()
        return True

    def get_missed_reminders(self) -> list[dict[str, Any]]:
        """Return and clear records of reminders that were missed while offline."""
        missed = list(self._missed_jobs)
        self._missed_jobs.clear()
        return missed
