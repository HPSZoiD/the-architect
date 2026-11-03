"""CLI command for daemon management (P5-T1)."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

from architect.daemon.service import DaemonService


def run_daemon(
    *,
    action: str,
    foreground: bool = False,
    json_output: bool = False,
    config_dir: str | None = None,
) -> int:
    service = DaemonService(config_dir=config_dir)

    if action == "status":
        info = service.status()
        if json_output:
            print(json.dumps(info, indent=2))
        else:
            state_str = f"RUNNING (PID: {info['pid']})" if info["running"] else "STOPPED"
            print("Architect Daemon Status")
            print("-----------------------")
            print(f"State:            {state_str}")
            print(f"Voice Loop:       {'Enabled' if info.get('voice_enabled') else 'Disabled'}")
            print(f"DND Window:       {'Active' if info.get('dnd_active') else 'Inactive'}")
            print(f"Next Reminder:    {info.get('next_reminder') or 'None'}")
            print(f"Last Briefing:    {info.get('last_briefing_time') or 'Never'}")
            print(f"Reminders Active: {info.get('reminders_count', 0)}")
            print(f"Facts in Memory:  {info.get('facts_count', 0)}")
            print(f"Notes Indexed:    {info.get('notes_indexed_count', 0)}")
        return 0 if info["running"] else 1

    if action == "stop":
        success = service.stop_running_process()
        if success:
            print("Daemon stopped successfully.")
            return 0
        print("Failed to stop daemon process.", file=sys.stderr)
        return 1

    if action == "restart":
        service.stop_running_process()
        # Fall through to start

    if action in ("start", "restart"):
        status_info = service.status()
        if status_info["running"]:
            print(f"Daemon already running (PID {status_info['pid']}).")
            return 0

        if foreground:
            print("Starting Architect daemon in foreground (Ctrl+C to exit)...")
            try:
                asyncio.run(service.start())
                return 0
            except KeyboardInterrupt:
                return 130
        else:
            # Launch in background
            print("Launching Architect daemon in background...")
            cmd = [sys.executable, "-m", "architect.cli", "daemon", "start", "--foreground"]
            if config_dir:
                cmd.extend(["--config-dir", config_dir])

            # In Windows: CREATE_NEW_PROCESS_GROUP and DETACHED_PROCESS
            creation_flags = 0
            if sys.platform == "win32":
                detached_process = 0x00000008
                create_new_process_group = 0x00000200
                creation_flags = detached_process | create_new_process_group

            subprocess.Popen(
                cmd,
                creationflags=creation_flags,
                close_fds=True,
                cwd=str(Path.cwd()),
            )
            print("Daemon launched.")
            return 0

    print(f"Unknown daemon action: {action}", file=sys.stderr)
    return 1
