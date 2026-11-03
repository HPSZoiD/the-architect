from pathlib import Path

import pytest

from architect.core.settings import PathsConfig
from architect.tools.base import PermissionDeniedError, ToolExecutionError
from architect.tools.files import ListDirTool, ReadFileTool, WriteFileTool
from architect.tools.permissions import PermissionManager


@pytest.mark.asyncio
async def test_file_tools_read_and_write(tmp_path: Path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()

    mgr = PermissionManager(paths_config=PathsConfig(allowed_paths=[str(sandbox)]))
    write_tool = WriteFileTool(mgr)
    read_tool = ReadFileTool(mgr)

    target_file = sandbox / "notes" / "todo.txt"

    # 1. Write file
    write_res = await write_tool.run({"path": str(target_file), "content": "1. Deploy\n2. Verify"})
    assert "Successfully wrote" in write_res
    assert target_file.is_file()

    # 2. Read file
    read_res = await read_tool.run({"path": str(target_file)})
    assert "1. Deploy" in read_res
    assert "2. Verify" in read_res
    assert "[UNTRUSTED CONTENT:" in read_res


@pytest.mark.asyncio
async def test_file_tools_path_traversal_blocked(tmp_path: Path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()

    outside_file = tmp_path / "outside.txt"
    outside_file.write_text("classified")

    mgr = PermissionManager(paths_config=PathsConfig(allowed_paths=[str(sandbox)]))
    read_tool = ReadFileTool(mgr)
    write_tool = WriteFileTool(mgr)
    list_tool = ListDirTool(mgr)

    bad_path = str(sandbox / ".." / "outside.txt")

    with pytest.raises(PermissionDeniedError):
        await read_tool.run({"path": bad_path})

    with pytest.raises(PermissionDeniedError):
        await write_tool.run({"path": bad_path, "content": "hacked"})

    with pytest.raises(PermissionDeniedError):
        await list_tool.run({"path": str(tmp_path)})


@pytest.mark.asyncio
async def test_list_dir_tool(tmp_path: Path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    (sandbox / "file1.txt").write_text("hello")
    (sandbox / "subfolder").mkdir()

    mgr = PermissionManager(paths_config=PathsConfig(allowed_paths=[str(sandbox)]))
    list_tool = ListDirTool(mgr)

    res = await list_tool.run({"path": str(sandbox)})
    assert "file1.txt" in res
    assert "subfolder" in res
    assert "[UNTRUSTED CONTENT:" in res


@pytest.mark.asyncio
async def test_read_nonexistent_file_raises(tmp_path: Path):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()

    mgr = PermissionManager(paths_config=PathsConfig(allowed_paths=[str(sandbox)]))
    read_tool = ReadFileTool(mgr)

    with pytest.raises(ToolExecutionError, match="File not found"):
        await read_tool.run({"path": str(sandbox / "missing.txt")})
