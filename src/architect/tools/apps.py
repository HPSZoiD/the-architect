"""Application launcher tool with strict allowlist enforcement (P3-T9)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Any, ClassVar

from architect.tools.base import RiskLevel, Tool, ToolExecutionError
from architect.tools.permissions import PermissionManager


def launch_application(app_name: str) -> None:
    """Launch an application safely on the host platform."""
    if sys.platform == "win32":
        # Check standard common Windows app aliases
        aliases = {
            "calculator": "calc.exe",
            "calc": "calc.exe",
            "notepad": "notepad.exe",
            "explorer": "explorer.exe",
        }
        cmd = aliases.get(app_name.lower(), app_name)
        # Use os.startfile or subprocess.Popen
        try:
            if hasattr(os, "startfile"):
                os.startfile(cmd)
            else:
                subprocess.Popen([cmd], shell=False)
        except Exception as exc:
            # Fallback to subprocess via start
            try:
                subprocess.Popen(["cmd", "/c", "start", "", cmd], shell=False)
            except Exception as inner_exc:
                raise ToolExecutionError(f"Failed to launch '{app_name}': {inner_exc}") from exc
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-a", app_name])
    else:
        # Linux
        exe = shutil.which(app_name) or app_name
        subprocess.Popen([exe])


class OpenAppTool(Tool):
    name: ClassVar[str] = "open_app"
    description: ClassVar[str] = (
        "Launch an approved application on your computer (e.g. 'notepad', 'calculator', 'explorer'). "
        "Requires confirmation."
    )
    parameters: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "Name of the application to open.",
            },
        },
        "required": ["name"],
    }
    risk_level: ClassVar[RiskLevel] = RiskLevel.CONFIRM

    def __init__(self, permissions: PermissionManager) -> None:
        self.permissions = permissions

    async def run(self, args: dict[str, Any]) -> str:
        raw_name = str(args.get("name", "")).strip()
        if not raw_name:
            raise ToolExecutionError("Application name cannot be empty.")

        # Validates against allowlist (raises PermissionDeniedError if unauthorized)
        approved_app = self.permissions.validate_app(raw_name)

        try:
            launch_application(approved_app)
        except Exception as exc:
            raise ToolExecutionError(f"Could not open application '{raw_name}': {exc}") from exc

        return f"Application '{approved_app}' launched successfully."
