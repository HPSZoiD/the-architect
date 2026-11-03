import datetime
from pathlib import Path

import pytest

from architect.core.settings import PathsConfig
from architect.tools.base import PermissionDeniedError
from architect.tools.journal import JournalAppendTool, JournalReadTool
from architect.tools.permissions import PermissionManager


@pytest.mark.asyncio
async def test_journal_append_and_read(tmp_path: Path):
    journal_dir = tmp_path / "Journal"
    journal_dir.mkdir()

    mgr = PermissionManager(paths_config=PathsConfig(allowed_paths=[str(journal_dir)]))
    append_tool = JournalAppendTool(journal_dir=journal_dir, permissions=mgr)
    read_tool = JournalReadTool(journal_dir=journal_dir, permissions=mgr)

    # 1. Append first entry
    res1 = await append_tool.run({"text": "Completed Phase 2 successfully."})
    assert "recorded" in res1

    # 2. Append second entry
    res2 = await append_tool.run({"text": "Starting Phase 3 hands."})
    assert "recorded" in res2

    # 3. Read today's entries
    read_res = await read_tool.run({})
    assert "Completed Phase 2 successfully." in read_res
    assert "Starting Phase 3 hands." in read_res
    assert "[UNTRUSTED CONTENT:" in read_res

    # Check file contents directly
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    journal_file = journal_dir / f"{today}.md"
    assert journal_file.exists()
    content = journal_file.read_text(encoding="utf-8")
    assert f"# {today}" in content
    assert "Completed Phase 2 successfully." in content
    assert "Starting Phase 3 hands." in content


@pytest.mark.asyncio
async def test_journal_read_nonexistent_date(tmp_path: Path):
    journal_dir = tmp_path / "Journal"
    journal_dir.mkdir()
    read_tool = JournalReadTool(journal_dir=journal_dir)
    res = await read_tool.run({"date": "2020-01-01"})
    assert "No journal entries found for 2020-01-01" in res


@pytest.mark.asyncio
async def test_journal_path_sandbox_enforcement(tmp_path: Path):
    allowed_dir = tmp_path / "AllowedJournal"
    allowed_dir.mkdir()
    forbidden_dir = tmp_path / "ForbiddenJournal"

    mgr = PermissionManager(paths_config=PathsConfig(allowed_paths=[str(allowed_dir)]))
    append_tool = JournalAppendTool(journal_dir=forbidden_dir, permissions=mgr)

    with pytest.raises(PermissionDeniedError, match="outside allowed directories"):
        await append_tool.run({"text": "Should fail"})
