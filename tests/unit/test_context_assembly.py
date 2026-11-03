"""Unit tests for context assembly engine (P4-T8)."""

from architect.brain.context import ContextAssembler
from architect.brain.conversation import estimate_tokens
from architect.memory.embeddings import MockEmbedder
from architect.memory.facts import FactStore
from architect.memory.index import NoteIndex
from architect.memory.ingestion import NoteChunk


def test_context_assembler_basic():
    assembler = ContextAssembler(
        base_system_prompt="You are a helpful assistant.",
        max_total_tokens=1000,
    )
    messages, breakdown = assembler.assemble(
        user_query="Hello!",
        history=[],
    )
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[0]["content"] == "You are a helpful assistant."
    assert messages[1]["role"] == "user"
    assert messages[1]["content"] == "Hello!"
    assert breakdown.total_tokens <= 1000
    assert "base_system_prompt" in breakdown.reasons


def test_context_assembler_core_memory_bound():
    store = FactStore(db_path=":memory:")
    # Add 50 facts to test bound
    for i in range(50):
        store.remember(f"Important user preference #{i}: likes item {i} very much.")

    assembler = ContextAssembler(
        base_system_prompt="System prompt.",
        fact_store=store,
        core_memory_max_tokens=200,  # Strict cap of 200 tokens
        max_total_tokens=2000,
    )

    messages, breakdown = assembler.assemble(
        user_query="What do you know about me?",
        history=[],
    )

    system_content = messages[0]["content"]
    assert "Core Memory (Facts about the user)" in system_content
    assert breakdown.core_memory_tokens <= 200
    assert "core_memory_block" in breakdown.reasons


def test_context_assembler_notes_retrieval():
    embedder = MockEmbedder(dimension=32)
    index = NoteIndex(db_path=":memory:", embedder=embedder)
    chunk = NoteChunk(
        id="c1",
        path="journal/2026-11-03.md",
        heading="Roadmap",
        date="2026-11-03",
        mtime=100.0,
        content="Q4 deliverables: ship audio assistant on Windows.",
        token_estimate=10,
    )
    index.upsert_chunks([chunk])

    assembler = ContextAssembler(
        base_system_prompt="System prompt.",
        note_index=index,
        max_total_tokens=2000,
    )

    # Memory query that triggers note search
    messages, breakdown = assembler.assemble(
        user_query="What was in my journal about the roadmap?",
        history=[],
    )

    system_content = messages[0]["content"]
    assert "Relevant Notes from Second Brain" in system_content
    assert "Q4 deliverables" in system_content
    assert breakdown.notes_tokens > 0
    assert "retrieved_notes" in breakdown.reasons


def test_context_assembler_history_budget_trimming():
    assembler = ContextAssembler(
        base_system_prompt="Short prompt.",
        max_total_tokens=150,  # Small total budget
    )

    # 10 long turns in history
    history = []
    for i in range(10):
        history.append({"role": "user", "content": f"Turn {i}: " + ("word " * 15)})
        history.append({"role": "assistant", "content": f"Reply {i}: " + ("response " * 15)})

    messages, breakdown = assembler.assemble(
        user_query="Current user question",
        history=history,
    )

    # Total tokens must strictly stay within budget
    assert breakdown.total_tokens <= 150
    # Must preserve system and current user query
    assert messages[0]["role"] == "system"
    assert messages[-1]["role"] == "user"
    assert messages[-1]["content"] == "Current user question"
    # Oldest turns were dropped, recent kept
    assert len(messages) < len(history) + 2
    if len(messages) > 2:
        # The kept history turns are the most recent ones
        assert "Turn 9" in messages[-2]["content"] or "Reply 9" in messages[-2]["content"]


def test_estimate_tokens():
    assert estimate_tokens("hello world") >= 1
    assert estimate_tokens("a" * 400) == 100

