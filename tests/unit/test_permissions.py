import asyncio
import json
from pathlib import Path
from typing import Any, ClassVar

import pytest

from architect.core.settings import PathsConfig, SecurityConfig
from architect.tools.base import (
    ConfirmationDeniedError,
    ConfirmationTimeoutError,
    DangerousToolDisabledError,
    PermissionDeniedError,
    RiskLevel,
    Tool,
)
from architect.tools.permissions import AuditLogger, PermissionManager
from architect.tools.registry import ToolRegistry


class DummySafeTool(Tool):
    name: ClassVar[str] = "dummy_safe"
    description: ClassVar[str] = "safe tool"
    risk_level: ClassVar[RiskLevel] = RiskLevel.SAFE

    async def run(self, args: dict[str, Any]) -> str:
        return "safe_ok"


class DummyConfirmTool(Tool):
    name: ClassVar[str] = "dummy_confirm"
    description: ClassVar[str] = "confirm tool"
    risk_level: ClassVar[RiskLevel] = RiskLevel.CONFIRM

    async def run(self, args: dict[str, Any]) -> str:
        return "confirm_ok"


class DummyDangerousTool(Tool):
    name: ClassVar[str] = "dummy_dangerous"
    description: ClassVar[str] = "dangerous tool"
    risk_level: ClassVar[RiskLevel] = RiskLevel.DANGEROUS

    async def run(self, args: dict[str, Any]) -> str:
        return "dangerous_ok"


# ---------------- Path Sandbox Tests ----------------


def test_path_sandbox_allows_canonical_paths(tmp_path: Path):
    allowed_dir = tmp_path / "sandbox"
    allowed_dir.mkdir()
    file_inside = allowed_dir / "notes" / "today.md"

    mgr = PermissionManager(
        paths_config=PathsConfig(allowed_paths=[str(allowed_dir)]),
        security_config=SecurityConfig(),
    )

    resolved = mgr.validate_path(file_inside)
    assert resolved == file_inside.resolve()
    assert mgr.validate_path(allowed_dir) == allowed_dir.resolve()


def test_path_sandbox_blocks_parent_traversal(tmp_path: Path):
    allowed_dir = tmp_path / "sandbox"
    allowed_dir.mkdir()
    traversal_path = allowed_dir / ".." / "secret.txt"

    mgr = PermissionManager(
        paths_config=PathsConfig(allowed_paths=[str(allowed_dir)]),
        security_config=SecurityConfig(),
    )

    with pytest.raises(PermissionDeniedError, match="outside allowed directories"):
        mgr.validate_path(traversal_path)


def test_path_sandbox_blocks_system_paths(tmp_path: Path):
    allowed_dir = tmp_path / "sandbox"
    allowed_dir.mkdir()

    mgr = PermissionManager(
        paths_config=PathsConfig(allowed_paths=[str(allowed_dir)]),
        security_config=SecurityConfig(),
    )

    for bad in ["/etc/passwd", "C:\\Windows\\System32\\calc.exe", "../../outside"]:
        with pytest.raises(PermissionDeniedError):
            mgr.validate_path(bad)


def test_path_sandbox_blocks_symlink_escape(tmp_path: Path):
    allowed_dir = tmp_path / "sandbox"
    allowed_dir.mkdir()
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    target_file = outside_dir / "secret.txt"
    target_file.write_text("secret")

    link_inside = allowed_dir / "escape_link"
    try:
        link_inside.symlink_to(outside_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks not permitted on this machine without admin/dev mode")

    mgr = PermissionManager(
        paths_config=PathsConfig(allowed_paths=[str(allowed_dir)]),
        security_config=SecurityConfig(),
    )

    with pytest.raises(PermissionDeniedError, match="outside allowed directories"):
        mgr.validate_path(link_inside / "secret.txt")


# ---------------- App Allowlist Tests ----------------


def test_app_allowlist_permits_configured_apps():
    mgr = PermissionManager(
        security_config=SecurityConfig(allowed_apps=["notepad", "calc", "code"])
    )
    assert mgr.validate_app("notepad") == "notepad"
    assert mgr.validate_app("Notepad.exe") == "notepad"
    assert mgr.validate_app("CALC") == "calc"


def test_app_allowlist_blocks_unauthorized_apps():
    mgr = PermissionManager(security_config=SecurityConfig(allowed_apps=["notepad"]))

    with pytest.raises(PermissionDeniedError, match="not allowlisted"):
        mgr.validate_app("cmd")

    with pytest.raises(PermissionDeniedError, match="not allowlisted"):
        mgr.validate_app("powershell.exe")


# ---------------- Risk Authorization Tests ----------------


@pytest.mark.asyncio
async def test_safe_tool_authorizes_automatically():
    mgr = PermissionManager()
    approval = await mgr.authorize(DummySafeTool(), {})
    assert approval == "auto"


@pytest.mark.asyncio
async def test_confirm_tool_with_user_approval():
    mgr = PermissionManager()

    async def approve(tool, args, prompt):
        return True

    approval = await mgr.authorize(DummyConfirmTool(), {}, confirm_fn=approve)
    assert approval == "user"


@pytest.mark.asyncio
async def test_confirm_tool_denied_by_user():
    mgr = PermissionManager()

    async def deny(tool, args, prompt):
        return False

    with pytest.raises(ConfirmationDeniedError, match="denied"):
        await mgr.authorize(DummyConfirmTool(), {}, confirm_fn=deny)


@pytest.mark.asyncio
async def test_confirm_tool_timeout_defaults_to_deny():
    mgr = PermissionManager(security_config=SecurityConfig(confirm_timeout_s=0.01))

    async def hang(tool, args, prompt):
        await asyncio.sleep(0.5)
        return True

    with pytest.raises(ConfirmationTimeoutError, match="timed out"):
        await mgr.authorize(DummyConfirmTool(), {}, confirm_fn=hang)


@pytest.mark.asyncio
async def test_dangerous_tool_disabled_by_default():
    mgr = PermissionManager(security_config=SecurityConfig(dangerous_tools_enabled=False))

    with pytest.raises(DangerousToolDisabledError, match="disabled"):
        await mgr.authorize(DummyDangerousTool(), {})


@pytest.mark.asyncio
async def test_dangerous_tool_blocked_in_untrusted_context():
    mgr = PermissionManager(security_config=SecurityConfig(dangerous_tools_enabled=True))

    with pytest.raises(PermissionDeniedError, match="untrusted data"):
        await mgr.authorize(DummyDangerousTool(), {}, untrusted_context=True)


# ---------------- Audit Logger Tests ----------------


def test_audit_logger_records_entries(tmp_path: Path):
    audit_file = tmp_path / "audit.jsonl"
    logger = AuditLogger(audit_file)

    logger.log(
        tool="test_tool",
        args={"key": "val"},
        risk_level="safe",
        approval="auto",
        status="success",
        duration_ms=15.5,
        result="some_output",
    )

    logger.log(
        tool="blocked_tool",
        args={"path": "/etc/shadow"},
        risk_level="confirm",
        approval="denied",
        status="denied",
        error="Permission denied",
    )

    lines = audit_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2

    rec1 = json.loads(lines[0])
    assert rec1["tool"] == "test_tool"
    assert rec1["status"] == "success"
    assert rec1["duration_ms"] == 15.5

    rec2 = json.loads(lines[1])
    assert rec2["tool"] == "blocked_tool"
    assert rec2["status"] == "denied"
    assert rec2["error"] == "Permission denied"


# ---------------- ToolRegistry Integration Tests ----------------


@pytest.mark.asyncio
async def test_registry_enforces_permissions_and_writes_audit(tmp_path: Path):
    audit_file = tmp_path / "audit.jsonl"
    audit = AuditLogger(audit_file)
    mgr = PermissionManager(
        security_config=SecurityConfig(audit_log=str(audit_file)),
        audit_logger=audit,
    )

    registry = ToolRegistry(
        [DummySafeTool(), DummyConfirmTool(), DummyDangerousTool()],
        permissions=mgr,
    )

    # 1. Safe tool executes
    res = await registry.execute("dummy_safe", {})
    assert res == "safe_ok"

    # 2. Confirm tool approved
    async def ok_fn(t, a, p):
        return True

    res2 = await registry.execute("dummy_confirm", {}, confirm_fn=ok_fn)
    assert res2 == "confirm_ok"

    # 3. Confirm tool denied
    async def no_fn(t, a, p):
        return False

    with pytest.raises(ConfirmationDeniedError):
        await registry.execute("dummy_confirm", {}, confirm_fn=no_fn)

    # 4. Dangerous tool blocked
    with pytest.raises(DangerousToolDisabledError):
        await registry.execute("dummy_dangerous", {})

    lines = audit_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 4
    records = [json.loads(line) for line in lines]
    assert records[0]["status"] == "success"
    assert records[1]["status"] == "success"
    assert records[2]["status"] == "denied"
    assert records[3]["status"] == "denied"
