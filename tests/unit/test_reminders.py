import asyncio
import datetime
from pathlib import Path
from typing import Any

import pytest

from architect.core.events import EventBus
from architect.scheduler.delivery import ReminderDelivery
from architect.scheduler.service import ReminderService
from architect.tools.reminders import CancelReminderTool, ListRemindersTool, SetReminderTool


@pytest.mark.asyncio
async def test_reminder_service_scheduling_and_listing(tmp_path: Path):
    db_file = tmp_path / "jobs.sqlite"
    service = ReminderService(db_path=db_file)
    await service.start()

    try:
        when = datetime.datetime.now(datetime.UTC) + datetime.timedelta(minutes=30)
        reminder = service.set_reminder(when, "Do the dishes", reminder_id="dish_1")

        assert reminder.id == "dish_1"
        assert reminder.message == "Do the dishes"

        listed = service.list_reminders()
        assert len(listed) == 1
        assert listed[0].id == "dish_1"
        assert listed[0].message == "Do the dishes"
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_reminder_service_survives_restart(tmp_path: Path):
    db_file = tmp_path / "persistent_jobs.sqlite"

    # 1. Start first instance and add job
    s1 = ReminderService(db_path=db_file)
    await s1.start()
    when = datetime.datetime.now(datetime.UTC) + datetime.timedelta(hours=2)
    s1.set_reminder(when, "Water the plants", reminder_id="plant_1")
    await s1.shutdown()

    # 2. Start new instance on same SQLite database
    s2 = ReminderService(db_path=db_file)
    await s2.start()
    try:
        listed = s2.list_reminders()
        assert len(listed) == 1
        assert listed[0].id == "plant_1"
        assert listed[0].message == "Water the plants"
    finally:
        await s2.shutdown()


@pytest.mark.asyncio
async def test_reminder_cancellation(tmp_path: Path):
    db_file = tmp_path / "cancel_jobs.sqlite"
    service = ReminderService(db_path=db_file)
    await service.start()
    try:
        when = datetime.datetime.now(datetime.UTC) + datetime.timedelta(minutes=15)
        service.set_reminder(when, "Call mom", reminder_id="mom_1")
        assert len(service.list_reminders()) == 1

        assert service.cancel_reminder("mom_1") is True
        assert len(service.list_reminders()) == 0
        assert service.cancel_reminder("nonexistent") is False
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_reminder_tools(tmp_path: Path):
    db_file = tmp_path / "tool_jobs.sqlite"
    service = ReminderService(db_path=db_file)
    await service.start()

    set_tool = SetReminderTool(service)
    list_tool = ListRemindersTool(service)
    cancel_tool = CancelReminderTool(service)

    try:
        # Initially empty
        res_empty = await list_tool.run({})
        assert "no upcoming reminders" in res_empty.lower()

        # Set reminder
        res_set = await set_tool.run({"when": "in 45 minutes", "message": "Stretch"})
        assert "Stretch" in res_set
        assert "Reminder:" in res_set

        # List reminders
        res_list = await list_tool.run({})
        assert "Stretch" in res_list
        assert "Upcoming reminders (1):" in res_list

        # Extract ID from listing to cancel
        listed = service.list_reminders()
        rid = listed[0].id
        res_cancel = await cancel_tool.run({"id": rid})
        assert f"Reminder '{rid}' has been cancelled." == res_cancel

        assert len(service.list_reminders()) == 0
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_reminder_delivery():
    spoken: list[str] = []
    events: list[dict[str, Any]] = []
    notifications: list[tuple[str, str]] = []

    def mock_notify(t: str, m: str) -> bool:
        notifications.append((t, m))
        return True

    bus = EventBus()
    bus.on("reminder_fired", events.append)

    delivery = ReminderDelivery(
        event_bus=bus,
        speak_fn=spoken.append,
        notify_fn=mock_notify,
        reannounce_after_s=0.01,
    )

    await delivery.deliver("rem_1", "Check deployment status")
    assert spoken == ["Reminder: Check deployment status"]
    assert len(events) == 1
    assert events[0]["message"] == "Check deployment status"

    # Wait for reannouncement
    await asyncio.sleep(0.05)
    assert len(spoken) == 2
    assert "Still pending reminder" in spoken[1]
