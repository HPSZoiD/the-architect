import json
from pathlib import Path

import pytest

from architect.memory.facts import FactStore
from architect.tools.memory import ForgetFactTool, ListFactsTool, RememberFactTool


def test_fact_store_remember_and_list(tmp_path: Path):
    db_file = tmp_path / "memory.sqlite"
    store = FactStore(db_file)

    try:
        f1 = store.remember("User prefers Python over JavaScript", category="preference")
        f2 = store.remember("Works as a software engineer", category="identity")

        assert f1.category == "preference"
        assert f2.category == "identity"

        all_facts = store.list_facts()
        assert len(all_facts) == 2
        assert all_facts[0].fact == "User prefers Python over JavaScript"

        pref_facts = store.list_facts(category="preference")
        assert len(pref_facts) == 1
        assert pref_facts[0].fact == "User prefers Python over JavaScript"
    finally:
        store.close()


def test_fact_store_forget(tmp_path: Path):
    db_file = tmp_path / "memory.sqlite"
    store = FactStore(db_file)

    try:
        f = store.remember("Temp fact")
        assert len(store.list_facts()) == 1
        assert store.forget(f.id) is True
        assert len(store.list_facts()) == 0
        assert store.forget("nonexistent") is False
    finally:
        store.close()


def test_fact_store_persistence(tmp_path: Path):
    db_file = tmp_path / "persisted_memory.sqlite"

    s1 = FactStore(db_file)
    s1.remember("User lives in Seattle", fact_id="loc_1", category="identity")
    s1.close()

    s2 = FactStore(db_file)
    try:
        facts = s2.list_facts()
        assert len(facts) == 1
        assert facts[0].id == "loc_1"
        assert facts[0].fact == "User lives in Seattle"
    finally:
        s2.close()


def test_fact_store_summaries(tmp_path: Path):
    store = FactStore(":memory:")
    try:
        store.add_summary("Session 1: Discussed architecture plan.")
        store.add_summary("Session 2: Configured voice pipeline.")
        summaries = store.get_recent_summaries(limit=2)
        assert len(summaries) == 2
        assert "Session 1" in summaries[0].summary
        assert "Session 2" in summaries[1].summary
    finally:
        store.close()


def test_core_memory_block_budget(tmp_path: Path):
    store = FactStore(":memory:")
    try:
        for i in range(20):
            store.remember(f"Important user rule number {i:02d} detailing habits.")

        # Test bounded character cap
        block = store.build_core_memory_block(max_chars=300)
        assert "## Core Memory" in block
        assert len(block) <= 400
        assert "truncated" in block
    finally:
        store.close()


def test_export_and_wipe(tmp_path: Path):
    store = FactStore(":memory:")
    try:
        store.remember("Favorite color is blue")
        store.add_summary("Previous session notes")

        exported = store.export_json()
        data = json.loads(exported)
        assert data["version"] == 1
        assert len(data["facts"]) == 1
        assert data["facts"][0]["fact"] == "Favorite color is blue"
        assert len(data["summaries"]) == 1

        store.wipe()
        assert len(store.list_facts()) == 0
        assert len(store.get_recent_summaries()) == 0
    finally:
        store.close()


@pytest.mark.asyncio
async def test_memory_tools(tmp_path: Path):
    store = FactStore(tmp_path / "tools_memory.sqlite")
    try:
        rem_tool = RememberFactTool(store)
        list_tool = ListFactsTool(store)
        forget_tool = ForgetFactTool(store)

        # Empty initially
        empty_res = await list_tool.run({})
        assert "don't have any saved facts" in empty_res

        # Remember
        add_res = await rem_tool.run(
            {"fact": "Morning routine starts at 7 AM", "category": "routine"}
        )
        assert "Remembered:" in add_res
        assert "Morning routine" in add_res

        # List
        list_res = await list_tool.run({})
        assert "Morning routine starts at 7 AM" in list_res

        # Forget
        facts = store.list_facts()
        fid = facts[0].id
        del_res = await forget_tool.run({"id": fid})
        assert f"Forgot fact with ID '{fid}'." == del_res
        assert len(store.list_facts()) == 0
    finally:
        store.close()
