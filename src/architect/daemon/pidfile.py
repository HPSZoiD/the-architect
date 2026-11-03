"""PID and single-instance lock file management (P5-T1)."""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path
from typing import Any

from architect.core.logging_setup import get_logger

logger = get_logger("daemon.pid")


def is_process_alive(pid: int) -> bool:
    """Check if process with given PID is currently active."""
    if pid <= 0:
        return False

    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        process_query_limited_info = 0x1000
        synchronize = 0x00100000
        handle = kernel32.OpenProcess(
            process_query_limited_info | synchronize, False, pid
        )
        if not handle:
            return False
        exit_code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
        kernel32.CloseHandle(handle)
        still_active = 259
        return bool(exit_code.value == still_active)

    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class PidLockError(RuntimeError):
    """Raised when PID lock cannot be acquired or manipulated."""


class PidLock:
    """Guarantees a single running instance of the background daemon."""

    def __init__(self, lock_path: str | Path = "~/.architect/daemon.pid") -> None:
        self.path = Path(lock_path).expanduser().resolve()
        self._acquired = False

    def is_locked(self) -> tuple[bool, int | None]:
        """Check if lock exists and points to a running process."""
        if not self.path.is_file():
            return False, None

        try:
            pid_str = self.path.read_text(encoding="utf-8").strip()
            pid = int(pid_str)
        except (ValueError, OSError):
            # Corrupted lock file; consider stale
            return False, None

        if is_process_alive(pid):
            return True, pid

        # Stale PID file
        logger.warning(f"Cleaning up stale PID file for dead process {pid}")
        with contextlib.suppress(OSError):
            self.path.unlink()
        return False, None

    def acquire(self) -> int:
        """Acquire lock for current process. Raises PidLockError if already running."""
        locked, active_pid = self.is_locked()
        if locked:
            raise PidLockError(f"Daemon already running with PID {active_pid}")

        self.path.parent.mkdir(parents=True, exist_ok=True)
        my_pid = os.getpid()
        self.path.write_text(f"{my_pid}\n", encoding="utf-8")
        self._acquired = True
        logger.info(f"Acquired daemon PID lock: PID {my_pid} at {self.path}")
        return my_pid

    def release(self) -> None:
        """Release lock file if owned by current process."""
        if not self._acquired:
            return
        if self.path.is_file():
            try:
                pid = int(self.path.read_text(encoding="utf-8").strip())
                if pid == os.getpid():
                    self.path.unlink()
                    logger.info(f"Released daemon PID lock: PID {pid}")
            except (ValueError, OSError):
                pass
        self._acquired = False

    def __enter__(self) -> PidLock:
        self.acquire()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.release()
