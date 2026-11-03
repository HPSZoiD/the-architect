from unittest.mock import patch

import pytest

from architect.core.settings import SecurityConfig
from architect.tools.apps import OpenAppTool
from architect.tools.base import PermissionDeniedError
from architect.tools.permissions import PermissionManager


@pytest.mark.asyncio
async def test_open_app_allows_and_launches_allowlisted():
    mgr = PermissionManager(security_config=SecurityConfig(allowed_apps=["notepad", "calc"]))
    tool = OpenAppTool(mgr)

    with patch("architect.tools.apps.launch_application") as mock_launch:
        res = await tool.run({"name": "Notepad.exe"})
        assert "launched successfully" in res
        mock_launch.assert_called_once_with("notepad")


@pytest.mark.asyncio
async def test_open_app_blocks_unauthorized():
    mgr = PermissionManager(security_config=SecurityConfig(allowed_apps=["notepad"]))
    tool = OpenAppTool(mgr)

    with pytest.raises(PermissionDeniedError, match="not allowlisted"):
        await tool.run({"name": "cmd"})
