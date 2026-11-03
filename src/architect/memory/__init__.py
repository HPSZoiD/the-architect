"""Memory subsystem for facts, summaries, ingestion, and notes search."""

from architect.memory.embeddings import BaseEmbedder, LocalTransformerEmbedder, MockEmbedder
from architect.memory.facts import Fact, FactStore, Summary
from architect.memory.index import NoteIndex, NoteSearchResult
from architect.memory.ingestion import MarkdownChunker, NoteChunk, NotesScanner

__all__ = [
    "BaseEmbedder",
    "Fact",
    "FactStore",
    "LocalTransformerEmbedder",
    "MarkdownChunker",
    "MockEmbedder",
    "NoteChunk",
    "NoteIndex",
    "NoteSearchResult",
    "NotesScanner",
    "Summary",
]
