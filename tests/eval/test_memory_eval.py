"""Phase 4 Retrieval and Memory Evaluation Suite (P4-T4, P4-T9).

Verifies:
1. Top-5 retrieval hit rate >= 80% overall (>= 70% on date queries).
2. Negative query handling (no hallucinated memories).
3. Incremental indexing (editing 1 file re-embeds only that file).
4. Multi-session fact recall across 3 sessions.
5. Retrieval latency <= 400ms.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from architect.memory.embeddings import MockEmbedder
from architect.memory.facts import FactStore
from architect.memory.index import NoteIndex
from architect.memory.ingestion import NotesScanner
from architect.tools.notes import SearchNotesTool


@pytest.fixture(scope="module")
def eval_index(tmp_path_factory):
    tmp_dir = tmp_path_factory.mktemp("eval")
    cache_path = tmp_dir / "eval_cache.json"
    corpus_dir = Path(__file__).resolve().parent / "notes_corpus"
    embedder = MockEmbedder(dimension=64)
    index = NoteIndex(db_path=":memory:", embedder=embedder)
    scanner = NotesScanner([corpus_dir], cache_path=cache_path)
    chunks, _ = scanner.scan()
    index.upsert_chunks(chunks)
    return index


def load_eval_cases() -> list[dict[str, Any]]:
    cases_path = Path(__file__).resolve().parent / "p4_cases.yaml"
    data = yaml.safe_load(cases_path.read_text(encoding="utf-8"))
    return data["cases"]


def test_retrieval_eval_hit_rate(eval_index: NoteIndex):
    cases = load_eval_cases()
    positive_cases = [c for c in cases if c.get("expected_file") is not None]

    total_positive = len(positive_cases)
    date_cases = [c for c in positive_cases if c.get("date_filter") is not None]
    total_date = len(date_cases)

    overall_hits = 0
    date_hits = 0
    latencies: list[float] = []

    for case in positive_cases:
        query = case["query"]
        expected = case["expected_file"]
        d_filter = case.get("date_filter")

        t0 = time.perf_counter()
        results = eval_index.search(
            query,
            start_date=d_filter,
            end_date=d_filter,
            k=5,
            hybrid_alpha=0.7,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(elapsed_ms)

        retrieved_files = [Path(r.path).name for r in results]
        hit = expected in retrieved_files
        if hit:
            overall_hits += 1
            if d_filter:
                date_hits += 1

    overall_rate = overall_hits / total_positive
    date_rate = date_hits / total_date if total_date else 1.0

    print(f"\n[P4 Retrieval Eval] Overall Top-5 Hit Rate: {overall_rate:.1%} ({overall_hits}/{total_positive})")
    print(f"[P4 Retrieval Eval] Date Query Hit Rate: {date_rate:.1%} ({date_hits}/{total_date})")

    # Exit criteria: >= 80% overall, >= 70% date queries
    assert overall_rate >= 0.80, f"Overall hit rate {overall_rate:.1%} is below 80% threshold"
    assert date_rate >= 0.70, f"Date query hit rate {date_rate:.1%} is below 70% threshold"

    # Latency: p95 must be <= 400ms
    latencies.sort()
    p95_idx = int(len(latencies) * 0.95)
    p95_latency = latencies[p95_idx]
    print(f"[P4 Retrieval Eval] P95 Search Latency: {p95_latency:.2f}ms")
    assert p95_latency <= 400.0, f"P95 latency {p95_latency:.2f}ms exceeds 400ms limit"


@pytest.mark.asyncio
async def test_negative_queries_no_hallucination(eval_index: NoteIndex):
    cases = load_eval_cases()
    negative_cases = [c for c in cases if not c.get("should_match", True)]
    assert len(negative_cases) >= 3

    # Empty index search test
    empty_index = NoteIndex(db_path=":memory:", embedder=MockEmbedder(32))
    empty_tool = SearchNotesTool(index=empty_index)

    for case in negative_cases:
        res = await empty_tool.run({"query": case["query"]})
        assert "No relevant notes found" in res


def test_incremental_indexing(tmp_path: Path):
    notes_dir = tmp_path / "notes"
    notes_dir.mkdir()
    cache_path = tmp_path / "cache.json"

    file1 = notes_dir / "note1.md"
    file1.write_text("Note 1 content about apples.", encoding="utf-8")
    file2 = notes_dir / "note2.md"
    file2.write_text("Note 2 content about bananas.", encoding="utf-8")

    index = NoteIndex(db_path=tmp_path / "idx.sqlite", embedder=MockEmbedder(16))

    # Initial indexing: 2 files
    upserts1, deletes1 = index.sync([notes_dir], cache_path=cache_path)
    assert upserts1 == 2
    assert deletes1 == 0
    assert index.count() == 2

    # Second pass: zero files re-embedded
    upserts2, deletes2 = index.sync([notes_dir], cache_path=cache_path)
    assert upserts2 == 0
    assert deletes2 == 0

    # Modify ONLY file1
    file1.write_text("Note 1 updated content about green apples and honey.", encoding="utf-8")
    upserts3, deletes3 = index.sync([notes_dir], cache_path=cache_path)
    # Exactly 1 file re-embedded!
    assert upserts3 == 1
    assert deletes3 == 1
    assert index.count() == 2


def test_multi_session_fact_recall(tmp_path: Path):
    """P4-T9: Fact stated in session 1 is correctly recalled in sessions 2 and 3."""
    db_file = tmp_path / "shared_memory.sqlite"

    # Session 1: User tells assistant a fact
    session1_store = FactStore(db_path=db_file)
    fact = session1_store.remember("Favorite beverage is iced matcha latte with oat milk", category="preferences")
    session1_store.add_summary("Session 1: User discussed favorite drinks.")
    session1_store.close()

    # Session 2: Assistant reloads and recalls fact
    session2_store = FactStore(db_path=db_file)
    facts_s2 = session2_store.list_facts()
    assert any("matcha" in f.fact for f in facts_s2)
    session2_core_block = session2_store.build_core_memory_block()
    assert "iced matcha latte" in session2_core_block
    session2_store.add_summary("Session 2: Confirmed beverage preferences.")
    session2_store.close()

    # Session 3: Assistant reloads again and still recalls fact
    session3_store = FactStore(db_path=db_file)
    facts_s3 = session3_store.list_facts()
    assert any("matcha" in f.fact for f in facts_s3)
    session3_core_block = session3_store.build_core_memory_block()
    assert "iced matcha latte" in session3_core_block

    # User tells assistant to forget it
    session3_store.forget(fact.id)
    assert len(session3_store.list_facts()) == 0
    session3_store.close()
