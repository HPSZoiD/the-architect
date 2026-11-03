"""Auto-start service installer and uninstaller across platforms (P5-T2)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from architect.core.logging_setup import get_logger

logger = get_logger("daemon.autostart")

TASK_NAME = "ArchitectDaemon"


def get_startup_cmd_path() -> Path:
    """Return Windows user startup folder command path."""
    appdata = os.environ.get("APPDATA", "~\\AppData\\Roaming")
    startup_dir = Path(appdata).expanduser() / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return startup_dir / f"{TASK_NAME}.cmd"


def get_linux_service_path() -> Path:
    return Path("~/.config/systemd/user/architect.service").expanduser()


def get_macos_plist_path() -> Path:
    return Path("~/Library/LaunchAgents/com.architect.daemon.plist").expanduser()


def is_service_installed() -> bool:
    """Check if auto-start service is registered."""
    if sys.platform == "win32":
        # Check task scheduler
        res = subprocess.run(
            ["schtasks", "/query", "/tn", TASK_NAME],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            return True
        return get_startup_cmd_path().is_file()

    if sys.platform == "darwin":
        return get_macos_plist_path().is_file()

    return get_linux_service_path().is_file()


def install_service(python_exe: str | Path | None = None) -> tuple[bool, str]:
    """Install auto-start service for current user. Idempotent."""
    py = str(python_exe or sys.executable)

    if sys.platform == "win32":
        cmd_str = f'"{py}" -m architect.cli daemon start'
        # 1. Try Windows Task Scheduler
        res = subprocess.run(
            ["schtasks", "/create", "/tn", TASK_NAME, "/tr", cmd_str, "/sc", "ONLOGON", "/f"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            logger.info("Installed Windows Task Scheduler task: " + TASK_NAME)
            return True, f"Service installed successfully via Windows Task Scheduler ('{TASK_NAME}')."

        # 2. Fallback to Startup folder batch file
        try:
            startup_file = get_startup_cmd_path()
            startup_file.parent.mkdir(parents=True, exist_ok=True)
            startup_file.write_text(f'@echo off\r\nstart "" {cmd_str}\r\n', encoding="utf-8")
            logger.info(f"Installed Windows Startup script at {startup_file}")
            return True, f"Service installed successfully in Windows Startup folder ({startup_file})."
        except Exception as exc:
            return False, f"Failed to install Windows auto-start: {exc}"

    if sys.platform == "darwin":
        plist_path = get_macos_plist_path()
        plist_path.parent.mkdir(parents=True, exist_ok=True)
        content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.architect.daemon</string>
    <key>ProgramArguments</key>
    <array>
        <string>{py}</string>
        <string>-m</string>
        <string>architect.cli</string>
        <string>daemon</string>
        <string>start</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
</dict>
</plist>
"""
        plist_path.write_text(content, encoding="utf-8")
        if shutil.which("launchctl"):
            subprocess.run(["launchctl", "load", str(plist_path)], check=False)
        return True, f"macOS LaunchAgent installed at {plist_path}"

    # Linux (systemd user unit)
    svc_path = get_linux_service_path()
    svc_path.parent.mkdir(parents=True, exist_ok=True)
    svc_content = f"""[Unit]
Description=The Architect Background Daemon
After=network.target

[Service]
Type=simple
ExecStart={py} -m architect.cli daemon start --foreground
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
"""
    svc_path.write_text(svc_content, encoding="utf-8")
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
        subprocess.run(["systemctl", "--user", "enable", "architect.service"], check=False)
    return True, f"Linux systemd service installed at {svc_path}"


def uninstall_service() -> tuple[bool, str]:
    """Uninstall auto-start service and remove all registered tasks/files. Idempotent."""
    removed_items: list[str] = []

    if sys.platform == "win32":
        # 1. Delete Task Scheduler entry
        res = subprocess.run(
            ["schtasks", "/delete", "/tn", TASK_NAME, "/f"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            removed_items.append("Task Scheduler task")

        # 2. Delete Startup folder file if present
        startup_file = get_startup_cmd_path()
        if startup_file.is_file():
            try:
                startup_file.unlink()
                removed_items.append(f"Startup script ({startup_file})")
            except OSError as exc:
                logger.warning(f"Could not delete {startup_file}: {exc}")

        msg = f"Uninstalled successfully: {', '.join(removed_items) if removed_items else 'no active service found'}."
        return True, msg

    if sys.platform == "darwin":
        plist_path = get_macos_plist_path()
        if plist_path.is_file():
            if shutil.which("launchctl"):
                subprocess.run(["launchctl", "unload", str(plist_path)], check=False)
            plist_path.unlink()
            return True, f"macOS LaunchAgent uninstalled ({plist_path})."
        return True, "No active macOS LaunchAgent found."

    svc_path = get_linux_service_path()
    if svc_path.is_file():
        if shutil.which("systemctl"):
            subprocess.run(["systemctl", "--user", "disable", "architect.service"], check=False)
        svc_path.unlink()
        if shutil.which("systemctl"):
            subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
        return True, f"Linux systemd service uninstalled ({svc_path})."

    return True, "No active service found."
