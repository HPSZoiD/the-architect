"""Background service daemon orchestration (P5-T1)."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any

from architect.core.logging_setup import get_logger
from architect.core.settings import Settings
from architect.daemon.pidfile import PidLock, is_process_alive
from architect.memory.facts import FactStore
from architect.memory.index import NoteIndex
from architect.scheduler.service import ReminderService
from architect.tools.apps import OpenAppTool
from architect.tools.builtin import EchoTool, GetTimeTool
from architect.tools.files import ListDirTool, ReadFileTool, WriteFileTool
from architect.tools.journal import JournalAppendTool, JournalReadTool
from architect.tools.memory import ForgetFactTool, ListFactsTool, RememberFactTool
from architect.tools.notes import SearchNotesTool
from architect.tools.permissions import AuditLogger, PermissionManager
from architect.tools.registry import ToolRegistry
from architect.tools.reminders import CancelReminderTool, ListRemindersTool, SetReminderTool

logger = get_logger("daemon.service")


class DaemonService:
    """The central background daemon owning the scheduler, memory, and voice loop."""

    def __init__(
        self,
        *,
        config_dir: str | None = None,
        pid_file: str | Path = "~/.architect/daemon.pid",
    ) -> None:
        self.settings = Settings.load(config_dir)
        self.pid_lock = PidLock(pid_file)
        self.shutdown_event = asyncio.Event()

        # Core subsystems
        self.fact_store = FactStore()
        self.note_index = NoteIndex()
        self.reminder_service = ReminderService()

        # Tools & Permissions
        self.permission_mgr = PermissionManager(
            paths_config=self.settings.paths,
            security_config=self.settings.security,
        )
        self.audit_logger = AuditLogger(self.settings.security.audit_log)
        self.registry = self._build_tool_registry()

    def _build_tool_registry(self) -> ToolRegistry:
        reg = ToolRegistry(permissions=self.permission_mgr)
        # Builtin & time
        reg.register(EchoTool())
        reg.register(GetTimeTool())
        # Reminders
        reg.register(SetReminderTool(self.reminder_service))
        reg.register(ListRemindersTool(self.reminder_service))
        reg.register(CancelReminderTool(self.reminder_service))
        # Journal & Files
        reg.register(
            JournalAppendTool(
                journal_dir=self.settings.paths.journal_dir,
                permissions=self.permission_mgr,
            )
        )
        reg.register(
            JournalReadTool(
                journal_dir=self.settings.paths.journal_dir,
                permissions=self.permission_mgr,
            )
        )
        reg.register(ReadFileTool(permissions=self.permission_mgr))
        reg.register(WriteFileTool(permissions=self.permission_mgr))
        reg.register(ListDirTool(permissions=self.permission_mgr))
        # Apps
        reg.register(OpenAppTool(self.permission_mgr))
        # Memory & Notes
        reg.register(RememberFactTool(self.fact_store))
        reg.register(ForgetFactTool(self.fact_store))
        reg.register(ListFactsTool(self.fact_store))
        reg.register(SearchNotesTool(self.note_index, permissions=self.permission_mgr))
        return reg

    async def start(self) -> None:
        """Run the daemon service until stopped or signaled."""
        self.pid_lock.acquire()
        logger.info(f"Architect Daemon started (PID {os.getpid()})")

        # Start persistent reminder scheduler
        await self.reminder_service.start()
        logger.info("Reminder service running with persistent SQLite store.")

        # Hook signals
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, self.request_stop)

        try:
            while not self.shutdown_event.is_set():
                await asyncio.sleep(1.0)
        finally:
            await self._cleanup()

    def request_stop(self) -> None:
        logger.info("Stop requested for Architect Daemon.")
        self.shutdown_event.set()

    async def _cleanup(self) -> None:
        logger.info("Performing graceful shutdown of Architect Daemon...")
        await self.reminder_service.shutdown()
        self.fact_store.close()
        self.pid_lock.release()
        logger.info("Architect Daemon stopped cleanly.")

    def status(self) -> dict[str, Any]:
        """Check live daemon status."""
        is_running, pid = self.pid_lock.is_locked()
        jobs_count = 0
        with contextlib.suppress(Exception):
            jobs_count = len(self.reminder_service.list_reminders())

        facts_count = 0
        with contextlib.suppress(Exception):
            facts_count = len(self.fact_store.list_facts())

        notes_count = 0
        with contextlib.suppress(Exception):
            notes_count = self.note_index.count()

        return {
            "running": is_running,
            "pid": pid,
            "reminders_count": jobs_count,
            "facts_count": facts_count,
            "notes_indexed_count": notes_count,
        }

    def stop_running_process(self, timeout_s: float = 5.0) -> bool:
        """Stop an external running daemon process."""
        is_running, pid = self.pid_lock.is_locked()
        if not is_running or pid is None:
            logger.info("No active daemon is running.")
            return True

        logger.info(f"Terminating daemon process {pid}...")
        if sys.platform == "win32":
            import ctypes

            kernel32 = ctypes.windll.kernel32
            process_terminate = 0x0001
            handle = kernel32.OpenProcess(process_terminate, False, pid)
            if handle:
                kernel32.TerminateProcess(handle, 0)
                kernel32.CloseHandle(handle)
        else:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGTERM)

        # Wait for exit
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if not is_process_alive(pid):
                with contextlib.suppress(OSError):
                    self.pid_lock.path.unlink()
                return True
            time.sleep(0.2)

        return not is_process_alive(pid)
