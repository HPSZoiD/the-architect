"""Unit tests for notes ingestion, markdown chunking, and incremental scanning (P4-T1)."""

from pathlib import Path

from architect.memory.ingestion import (
    MarkdownChunker,
    NoteChunk,
    NotesScanner,
    compute_file_hash,
    extract_date_from_path,
)


def test_extract_date_from_path():
    assert extract_date_from_path(Path("2026-11-03.md")) == "2026-11-03"
    assert extract_date_from_path(Path("journal/daily-2025-01-15-meeting.txt")) == "2025-01-15"
    assert extract_date_from_path(Path("notes_no_date.md")) is None
    assert extract_date_from_path(Path("random_2024_01_01.md")) is None


def test_compute_file_hash(tmp_path: Path):
    f = tmp_path / "test.txt"
    f.write_text("hello world", encoding="utf-8")
    h1 = compute_file_hash(f)
    assert len(h1) == 64
    assert h1 == compute_file_hash(f)

    f.write_text("hello world 2", encoding="utf-8")
    h2 = compute_file_hash(f)
    assert h1 != h2


def test_note_chunk_serialization():
    chunk = NoteChunk(
        id="abc123",
        path="notes/demo.md",
        heading="Section 1",
        date="2026-11-03",
        mtime=123456789.0,
        content="Sample content here.",
        token_estimate=5,
    )
    d = chunk.to_dict()
    assert d["id"] == "abc123"
    assert d["date"] == "2026-11-03"

    restored = NoteChunk.from_dict(d)
    assert restored.id == chunk.id
    assert restored.path == chunk.path
    assert restored.heading == chunk.heading
    assert restored.content == chunk.content
    assert restored.token_estimate == chunk.token_estimate


def test_markdown_chunker_basic():
    chunker = MarkdownChunker(target_tokens=50, overlap_tokens=10)
    text = """# Title

This is the first paragraph with some details.

This is the second paragraph with more information.

## Subheading

Another paragraph under the subheading with interesting thoughts.
"""
    chunks = chunker.chunk_document(text, file_path="notes/2026-11-03-work.md", mtime=100.0)
    assert len(chunks) >= 2
    assert chunks[0].date == "2026-11-03"
    assert any(c.heading == "Subheading" for c in chunks)


def test_markdown_chunker_empty():
    chunker = MarkdownChunker()
    chunks = chunker.chunk_document("", file_path="empty.md", mtime=0.0)
    assert chunks == []
    chunks_whitespace = chunker.chunk_document("   \n\n  \t  ", file_path="blank.md", mtime=0.0)
    assert chunks_whitespace == []


def test_markdown_chunker_long_section_splitting():
    # Long text under single heading should split into multiple chunks
    chunker = MarkdownChunker(target_tokens=20, overlap_tokens=5)  # 80 chars target
    paras = [f"Paragraph {i}: " + ("x" * 60) for i in range(5)]
    text = "# Deep Dive\n\n" + "\n\n".join(paras)

    chunks = chunker.chunk_document(text, file_path="deep.md", mtime=1.0)
    assert len(chunks) > 1
    for c in chunks:
        assert c.heading == "Deep Dive"


def test_notes_scanner_lifecycle(tmp_path: Path):
    watch_dir = tmp_path / "notes"
    watch_dir.mkdir()
    cache_path = tmp_path / "cache.json"

    scanner = NotesScanner([watch_dir], cache_path=cache_path)

    # 1. Initial scan with no files
    upserts, deletes = scanner.scan()
    assert upserts == []
    assert deletes == []

    # 2. Add two notes
    note1 = watch_dir / "2026-11-01.md"
    note1.write_text("# Meeting\nDiscussed architecture.", encoding="utf-8")
    note2 = watch_dir / "ideas.txt"
    note2.write_text("Idea 1: Local AI assistant.", encoding="utf-8")

    upserts, deletes = scanner.scan()
    assert len(upserts) == 2
    assert deletes == []
    note1_chunks = [c for c in upserts if c.path == str(note1.resolve())]
    assert len(note1_chunks) == 1
    assert note1_chunks[0].date == "2026-11-01"

    # 3. Second scan without changes -> zero updates
    upserts_2, deletes_2 = scanner.scan()
    assert upserts_2 == []
    assert deletes_2 == []

    # 4. Modify one note -> returns new chunk and old chunk ID in deletes
    note1_old_id = note1_chunks[0].id
    note1.write_text("# Meeting\nDiscussed architecture and new features.", encoding="utf-8")
    upserts_3, deletes_3 = scanner.scan()
    assert len(upserts_3) == 1
    assert note1_old_id in deletes_3

    # 5. Delete a file -> returns old chunk IDs in deletes
    note2.unlink()
    upserts_4, deletes_4 = scanner.scan()
    assert upserts_4 == []
    assert len(deletes_4) == 1

    # 6. Verify cache reloaded from disk
    scanner_fresh = NotesScanner([watch_dir], cache_path=cache_path)
    upserts_5, deletes_5 = scanner_fresh.scan()
    assert upserts_5 == []
    assert deletes_5 == []

