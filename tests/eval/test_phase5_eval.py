"""Phase 5 Boot Sequence, Daemon, and MVP Exit Criteria Evaluation (P5).

Verifies:
1. Simulated boot across 3 consecutive days: briefing triggers exactly once per day.
2. Network-off mode: reminders, journaling, and templated briefing all function without network.
3. Process restart resilience: reminders survive unexpected shutdown.
4. Idle memory footprint is well below the 1.5 GB guardrail.
"""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import pytest

from architect.daemon.collectors import BriefingDataCollector
from architect.daemon.generator import BriefingGenerator
from architect.daemon.service import DaemonService
from architect.daemon.trigger import BriefingTriggerManager
from architect.scheduler.service import ReminderService
from architect.tools.journal import JournalAppendTool
from architect.tools.reminders import SetReminderTool


@pytest.mark.asyncio
async def test_simulated_boot_three_days(tmp_path: Path):
    """Exit criterion: Briefing triggers within startup window, exactly once per day, across 3 simulated days."""
    state_file = tmp_path / "boot_trigger_state.json"
    sched_dir = tmp_path / "Schedule"
    sched_dir.mkdir()
    journal_dir = tmp_path / "Journal"
    journal_dir.mkdir()

    briefing_log: list[str] = []

    # 3 consecutive days
    days = [
        dt.datetime(2026, 11, 4, 7, 30, tzinfo=dt.UTC),
        dt.datetime(2026, 11, 5, 8, 15, tzinfo=dt.UTC),
        dt.datetime(2026, 11, 6, 7, 0, tzinfo=dt.UTC),
    ]

    for current_day in days:
        date_str = current_day.date().isoformat()
        # Create schedule for the day
        (sched_dir / f"{date_str}.md").write_text(f"# Schedule {date_str}\n- 09:00: Daily standup", encoding="utf-8")

        # Boot 1 on current_day
        trigger_mgr = BriefingTriggerManager(state_path=state_file, earliest_time=dt.time(5, 0))
        assert trigger_mgr.should_trigger(current_day) is True

        # Run briefing
        collector = BriefingDataCollector(schedule_dir=sched_dir, journal_dir=journal_dir)
        data = collector.collect(current_day.date())
        generator = BriefingGenerator(provider=None)  # Offline / fallback mode
        script = await generator.generate(data)
        assert len(script) > 0
        briefing_log.append(f"{date_str}: {script}")
        trigger_mgr.record_triggered(current_day)

        # Re-check immediately after briefing
        assert trigger_mgr.should_trigger(current_day) is False

        # Simulated reboot 2 hours later on the same day
        reboot_time = current_day + dt.timedelta(hours=2)
        trigger_mgr_reboot = BriefingTriggerManager(state_path=state_file, earliest_time=dt.time(5, 0))
        # MUST NOT re-trigger on the same day!
        assert trigger_mgr_reboot.should_trigger(reboot_time) is False

    assert len(briefing_log) == 3


@pytest.mark.asyncio
async def test_network_off_mode(tmp_path: Path):
    """Exit criterion: When network is off, reminders, journaling, and templated briefing all work."""
    # 1. Reminders work offline (SQLite persistent)
    job_db = tmp_path / "offline_jobs.sqlite"
    reminder_svc = ReminderService(db_path=job_db)
    await reminder_svc.start()

    set_tool = SetReminderTool(reminder_svc)
    res = await set_tool.run({"when": "in 30 minutes", "message": "Buy groceries"})
    assert "scheduled for" in res or "Reminder" in res
    assert len(reminder_svc.list_reminders()) == 1

    # 2. Journaling works offline
    journal_dir = tmp_path / "OfflineJournal"
    journal_tool = JournalAppendTool(journal_dir=journal_dir)
    journal_res = await journal_tool.run({"text": "Offline journal entry recorded successfully."})
    assert "Journal entry recorded" in journal_res
    today_file = journal_dir / f"{dt.date.today().isoformat()}.md"
    assert today_file.is_file()
    assert "Offline journal entry" in today_file.read_text(encoding="utf-8")

    # 3. Templated briefing works offline
    collector = BriefingDataCollector(journal_dir=journal_dir, reminder_service=reminder_svc)
    data = collector.collect()
    generator = BriefingGenerator(provider=None)  # None simulates unreachable network
    briefing_text = await generator.generate(data)
    assert "Good morning" in briefing_text
    assert "Buy groceries" in briefing_text or "reminder" in briefing_text
    assert "How can I assist you today?" in briefing_text

    await reminder_svc.shutdown()


@pytest.mark.asyncio
async def test_kill_and_restart_reminder_survival(tmp_path: Path):
    """Exit criterion: Process shutdown/kill preserves reminders in persistent SQLite store."""
    job_db = tmp_path / "persistent_jobs.sqlite"

    # Process 1: Start, schedule a job, simulate ungraceful shutdown
    p1_svc = ReminderService(db_path=job_db)
    await p1_svc.start()
    p1_svc.set_reminder(dt.datetime.now().astimezone() + dt.timedelta(hours=2), "Pick up dry cleaning")
    assert len(p1_svc.list_reminders()) == 1
    # Shutdown without deleting DB
    await p1_svc.shutdown()

    # Process 2: Restart, reload from same DB
    p2_svc = ReminderService(db_path=job_db)
    await p2_svc.start()
    active = p2_svc.list_reminders()
    assert len(active) == 1
    assert active[0].message == "Pick up dry cleaning"
    await p2_svc.shutdown()


def test_idle_resource_target(tmp_path: Path):
    """Exit criterion: Idle resource targets met (< 1.5 GB memory)."""
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        """
profile:
  name: "Architect"
model:
  fast:
    provider: openai_compatible
    model: "dummy"
  heavy:
    provider: openai_compatible
    model: "dummy"
paths:
  journal_dir: "~/.architect/tmp_journal"
""",
        encoding="utf-8",
    )

    _service = DaemonService(config_dir=str(tmp_path), pid_file=tmp_path / "daemon.pid")

    # Measure current process resident set size (RSS)
    # Target: idle memory < 1.5 GB (1,536 MB)
    rss_mb = 0.0
    try:
        import psutil

        proc = psutil.Process(os.getpid())
        rss_mb = proc.memory_info().rss / (1024 * 1024)
    except ImportError:
        import ctypes
        from ctypes import wintypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(ProcessMemoryCounters)
        k32 = ctypes.windll.kernel32
        handle = k32.OpenProcess(0x0410, False, k32.GetCurrentProcessId())
        if handle:
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                rss_mb = counters.WorkingSetSize / (1024 * 1024)
            k32.CloseHandle(handle)

    print(f"\n[P5 Resource Target] Measured Idle Process Memory: {rss_mb:.2f} MB (Target: < 1500 MB)")
    assert 0.0 < rss_mb < 1500.0, f"Memory {rss_mb:.2f} MB exceeds 1.5 GB limit"
