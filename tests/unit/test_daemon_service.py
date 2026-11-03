"""Unit tests for background daemon service and PID lock (P5-T1)."""

import asyncio
from pathlib import Path

import pytest

from architect.daemon.pidfile import PidLock, PidLockError, is_process_alive
from architect.daemon.service import DaemonService


def test_is_process_alive():
    import os

    my_pid = os.getpid()
    assert is_process_alive(my_pid) is True
    # Non-existent PID
    assert is_process_alive(99999999) is False
    assert is_process_alive(-1) is False


def test_pid_lock_lifecycle(tmp_path: Path):
    lock_file = tmp_path / "test.pid"
    lock = PidLock(lock_file)

    assert lock.is_locked() == (False, None)

    # Acquire
    pid = lock.acquire()
    assert lock_file.is_file()
    assert int(lock_file.read_text().strip()) == pid
    assert lock.is_locked()[0] is True

    # Duplicate acquire from another PidLock should fail
    lock2 = PidLock(lock_file)
    with pytest.raises(PidLockError, match="already running"):
        lock2.acquire()

    # Release
    lock.release()
    assert not lock_file.is_file()
    assert lock.is_locked() == (False, None)


def test_pid_lock_stale_cleanup(tmp_path: Path):
    lock_file = tmp_path / "stale.pid"
    # Write a dead PID
    lock_file.write_text("99999999\n", encoding="utf-8")

    lock = PidLock(lock_file)
    is_locked, _ = lock.is_locked()
    # Should identify dead PID, clean it, and report not locked
    assert is_locked is False
    assert not lock_file.is_file()


@pytest.mark.asyncio
async def test_daemon_service_start_and_stop(tmp_path: Path):
    pid_file = tmp_path / "daemon.pid"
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

    service = DaemonService(config_dir=str(tmp_path), pid_file=pid_file)

    # Verify status when stopped
    status_before = service.status()
    assert status_before["running"] is False

    # Start service in background task
    task = asyncio.create_task(service.start())

    # Wait for acquire
    await asyncio.sleep(0.1)
    status_running = service.status()
    assert status_running["running"] is True
    assert status_running["pid"] is not None

    # Request stop
    service.request_stop()
    await task

    # Verify cleaned up
    status_after = service.status()
    assert status_after["running"] is False
    assert not pid_file.is_file()
