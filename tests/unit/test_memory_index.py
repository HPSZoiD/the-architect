"""Unit tests for NoteIndex (P4-T2) and SearchNotesTool (P4-T3)."""

from pathlib import Path

import pytest

from architect.memory.embeddings import MockEmbedder
from architect.memory.index import NoteIndex, _sanitize_fts_query
from architect.memory.ingestion import NoteChunk
from architect.tools.notes import SearchNotesTool, parse_date_query


def test_sanitize_fts_query():
    assert _sanitize_fts_query("hello world") == '"hello" OR "world"'
    assert _sanitize_fts_query("what did I do on 2026-11-03?") == '"what" OR "did" OR "I" OR "do" OR "on" OR "2026" OR "11" OR "03"'
    assert _sanitize_fts_query("!@#$%^&*()") == ""


def test_note_index_lifecycle():
    embedder = MockEmbedder(dimension=32)
    index = NoteIndex(db_path=":memory:", embedder=embedder)

    assert index.count() == 0

    chunk1 = NoteChunk(
        id="c1",
        path="journal/2026-11-01.md",
        heading="Architecture",
        date="2026-11-01",
        mtime=1000.0,
        content="Decided to use SQLite with FTS5 and vector similarity.",
        token_estimate=12,
    )
    chunk2 = NoteChunk(
        id="c2",
        path="journal/2026-11-02.md",
        heading="Audio Pipeline",
        date="2026-11-02",
        mtime=2000.0,
        content="Tuned Kokoro TTS and Whisper STT for low latency.",
        token_estimate=10,
    )

    upserted = index.upsert_chunks([chunk1, chunk2])
    assert upserted == 2
    assert index.count() == 2

    # Vector / hybrid search
    results = index.search("SQLite vector similarity", k=5)
    assert len(results) > 0
    assert results[0].id == "c1"
    assert results[0].score > 0

    # Keyword match priority with alpha=0.0 (pure keyword)
    kw_results = index.search("Kokoro", k=5, hybrid_alpha=0.0)
    assert len(kw_results) > 0
    assert kw_results[0].id == "c2"

    # Date filtering
    date_results = index.search("pipeline", start_date="2026-11-01", end_date="2026-11-01")
    assert len(date_results) == 1
    assert date_results[0].id == "c1"

    # Deletion
    deleted = index.delete_chunks(["c1"])
    assert deleted == 1
    assert index.count() == 1

    index.clear()
    assert index.count() == 0


def test_note_index_sync_and_rebuild(tmp_path: Path):
    notes_dir = tmp_path / "notes"
    notes_dir.mkdir()
    index_db = tmp_path / "index.sqlite"
    cache_path = tmp_path / "cache.json"

    (notes_dir / "noteA.md").write_text("# Meeting\nDiscussed Q4 roadmap and goals.", encoding="utf-8")
    (notes_dir / "noteB.txt").write_text("Shopping list: milk, coffee.", encoding="utf-8")

    embedder = MockEmbedder(dimension=16)
    index = NoteIndex(db_path=index_db, embedder=embedder)

    # 1. Sync
    upserts, deletes = index.sync([notes_dir], cache_path=cache_path)
    assert upserts == 2
    assert deletes == 0
    assert index.count() == 2

    # 2. Sync again without changes
    upserts2, deletes2 = index.sync([notes_dir], cache_path=cache_path)
    assert upserts2 == 0
    assert deletes2 == 0

    # 3. Modify noteA
    (notes_dir / "noteA.md").write_text("# Meeting\nDiscussed Q4 roadmap, hiring, and budget.", encoding="utf-8")
    upserts3, deletes3 = index.sync([notes_dir], cache_path=cache_path)
    assert upserts3 == 1
    assert deletes3 == 1

    # 4. Rebuild
    count = index.rebuild([notes_dir], cache_path=cache_path)
    assert count == 2
    assert index.count() == 2


def test_parse_date_query():
    import datetime as dt

    fake_now = dt.date(2026, 11, 3)  # Tuesday

    # Exact date
    assert parse_date_query("2026-11-03", now=fake_now) == ("2026-11-03", "2026-11-03")
    # Today
    assert parse_date_query("today", now=fake_now) == ("2026-11-03", "2026-11-03")
    # Yesterday
    assert parse_date_query("yesterday", now=fake_now) == ("2026-11-02", "2026-11-02")
    # Last week
    start, end = parse_date_query("last week", now=fake_now)
    assert start == "2026-10-27"
    assert end == "2026-11-03"
    # Last Tuesday (on Tuesday, means 7 days ago)
    assert parse_date_query("last tuesday", now=fake_now) == ("2026-10-27", "2026-10-27")
    # Last Monday (yesterday)
    assert parse_date_query("last monday", now=fake_now) == ("2026-11-02", "2026-11-02")
    # Date range
    assert parse_date_query("2026-11-01 to 2026-11-05", now=fake_now) == ("2026-11-01", "2026-11-05")
    # Invalid / empty
    assert parse_date_query("", now=fake_now) == (None, None)
    assert parse_date_query("gibberish", now=fake_now) == (None, None)


@pytest.mark.asyncio
async def test_search_notes_tool():
    embedder = MockEmbedder(dimension=32)
    index = NoteIndex(db_path=":memory:", embedder=embedder)

    chunk = NoteChunk(
        id="chunk_secret",
        path="journal/2026-11-03.md",
        heading="Secret Project",
        date="2026-11-03",
        mtime=100.0,
        content="Project Apollo launch sequence initiated.",
        token_estimate=6,
    )
    index.upsert_chunks([chunk])

    tool = SearchNotesTool(index=index)

    # Search with match
    result = await tool.run({"query": "Apollo launch"})
    assert "BEGIN UNTRUSTED DATA" in result
    assert "Project Apollo launch sequence initiated" in result
    assert "journal/2026-11-03.md" in result

    # Search with no match
    match_result = await tool.run({"query": "completely unrelated terms xylophone"})
    assert "BEGIN UNTRUSTED DATA" in match_result

    # Test completely empty index
    empty_index = NoteIndex(db_path=":memory:", embedder=embedder)
    empty_tool = SearchNotesTool(index=empty_index)
    res_no_match = await empty_tool.run({"query": "anything"})
    assert "No relevant notes found for query: 'anything'." in res_no_match

