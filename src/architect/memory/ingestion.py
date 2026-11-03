"""Notes ingestion, markdown chunking, and incremental file scanning (P4-T1)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from architect.core.logging_setup import get_logger

DATE_IN_FILENAME_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)


@dataclass(slots=True)
class NoteChunk:
    id: str
    path: str
    heading: str
    date: str | None
    mtime: float
    content: str
    token_estimate: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "path": self.path,
            "heading": self.heading,
            "date": self.date,
            "mtime": self.mtime,
            "content": self.content,
            "token_estimate": self.token_estimate,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NoteChunk:
        return cls(
            id=data["id"],
            path=data["path"],
            heading=data["heading"],
            date=data["date"],
            mtime=data["mtime"],
            content=data["content"],
            token_estimate=data["token_estimate"],
        )


def compute_file_hash(path: Path) -> str:
    """Compute SHA-256 hash of a file's content."""
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def extract_date_from_path(path: Path) -> str | None:
    """Extract YYYY-MM-DD from file name if present."""
    match = DATE_IN_FILENAME_RE.search(path.name)
    if match:
        return match.group(1)
    return None


class MarkdownChunker:
    """Splits markdown and text documents into coherent chunks with overlap."""

    def __init__(
        self,
        *,
        target_tokens: int = 400,
        overlap_tokens: int = 50,
    ) -> None:
        self.target_chars = target_tokens * 4  # ~1600 characters
        self.overlap_chars = overlap_tokens * 4  # ~200 characters

    def chunk_document(self, text: str, *, file_path: str, mtime: float) -> list[NoteChunk]:
        clean_text = text.strip()
        if not clean_text:
            return []

        date_val = extract_date_from_path(Path(file_path))

        # Split text into sections by top-level headings
        sections = self._split_by_headings(clean_text)
        chunks: list[NoteChunk] = []

        for heading, section_text in sections:
            paragraphs = [p.strip() for p in section_text.split("\n\n") if p.strip()]
            current_chunk_parts: list[str] = []
            current_len = 0

            for para in paragraphs:
                para_len = len(para)
                if current_len + para_len > self.target_chars and current_chunk_parts:
                    chunk_text = "\n\n".join(current_chunk_parts)
                    chunks.append(
                        self._create_chunk(
                            chunk_text=chunk_text,
                            heading=heading,
                            file_path=file_path,
                            date_val=date_val,
                            mtime=mtime,
                            index=len(chunks),
                        )
                    )
                    # Keep overlap from the end of the current chunk
                    overlap_seed = current_chunk_parts[-1] if len(current_chunk_parts[-1]) <= self.overlap_chars else ""
                    current_chunk_parts = [overlap_seed, para] if overlap_seed else [para]
                    current_len = sum(len(p) for p in current_chunk_parts) + 2 * len(current_chunk_parts)
                else:
                    current_chunk_parts.append(para)
                    current_len += para_len + 2

            if current_chunk_parts:
                chunk_text = "\n\n".join(current_chunk_parts)
                chunks.append(
                    self._create_chunk(
                        chunk_text=chunk_text,
                        heading=heading,
                        file_path=file_path,
                        date_val=date_val,
                        mtime=mtime,
                        index=len(chunks),
                    )
                )

        return chunks

    def _split_by_headings(self, text: str) -> list[tuple[str, str]]:
        lines = text.splitlines()
        sections: list[tuple[str, list[str]]] = []
        current_heading = ""
        current_lines: list[str] = []

        for line in lines:
            h_match = HEADING_RE.match(line)
            if h_match:
                if current_lines:
                    sections.append((current_heading, current_lines))
                    current_lines = []
                current_heading = h_match.group(2).strip()
                current_lines.append(line)
            else:
                current_lines.append(line)

        if current_lines:
            sections.append((current_heading, current_lines))

        return [(h, "\n".join(ls)) for h, ls in sections]

    def _create_chunk(
        self,
        *,
        chunk_text: str,
        heading: str,
        file_path: str,
        date_val: str | None,
        mtime: float,
        index: int,
    ) -> NoteChunk:
        raw_id = f"{file_path}:{heading}:{index}:{chunk_text[:50]}"
        chunk_id = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:16]
        return NoteChunk(
            id=chunk_id,
            path=file_path,
            heading=heading,
            date=date_val,
            mtime=mtime,
            content=chunk_text,
            token_estimate=max(1, len(chunk_text) // 4),
        )


class NotesScanner:
    """Scans directories incrementally, detecting new, modified, or deleted files."""

    def __init__(
        self,
        watch_dirs: list[str | Path],
        *,
        cache_path: str | Path = "~/.architect/index/file_hashes.json",
        chunker: MarkdownChunker | None = None,
    ) -> None:
        self.watch_dirs = [Path(d).expanduser().resolve() for d in watch_dirs]
        self.cache_path = Path(cache_path).expanduser().resolve()
        self.chunker = chunker or MarkdownChunker()
        self._logger = get_logger("memory.scanner")
        self._hashes: dict[str, dict[str, Any]] = self._load_cache()

    def _load_cache(self) -> dict[str, dict[str, Any]]:
        if self.cache_path.is_file():
            try:
                return json.loads(self.cache_path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save_cache(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self._hashes, indent=2), encoding="utf-8")

    def scan(self) -> tuple[list[NoteChunk], list[str]]:
        """Scan watched directories.

        Returns:
            (new_or_updated_chunks, deleted_chunk_ids)
        """
        active_files: set[str] = set()
        chunks_to_upsert: list[NoteChunk] = []
        deleted_chunk_ids: list[str] = []

        for watch_dir in self.watch_dirs:
            if not watch_dir.is_dir():
                continue
            for ext in ("*.md", "*.markdown", "*.txt"):
                for file_path in watch_dir.rglob(ext):
                    if not file_path.is_file():
                        continue
                    p_str = str(file_path.resolve())
                    active_files.add(p_str)

                    mtime = file_path.stat().st_mtime
                    curr_hash = compute_file_hash(file_path)

                    cached = self._hashes.get(p_str)
                    if cached and cached.get("sha256") == curr_hash:
                        # File content is completely unchanged; skip re-chunking
                        continue

                    # If modified, collect old chunk IDs for removal
                    if cached:
                        deleted_chunk_ids.extend(cached.get("chunk_ids", []))

                    try:
                        text = file_path.read_text(encoding="utf-8", errors="replace")
                        file_chunks = self.chunker.chunk_document(text, file_path=p_str, mtime=mtime)
                        chunks_to_upsert.extend(file_chunks)
                        self._hashes[p_str] = {
                            "sha256": curr_hash,
                            "mtime": mtime,
                            "chunk_ids": [c.id for c in file_chunks],
                        }
                    except Exception as exc:
                        self._logger.warning(f"Could not read/chunk file '{file_path}': {exc}")

        # Check for deleted files
        known_files = list(self._hashes.keys())
        for old_file in known_files:
            if old_file not in active_files:
                cached_data = self._hashes.pop(old_file)
                deleted_chunk_ids.extend(cached_data.get("chunk_ids", []))

        self._save_cache()
        return chunks_to_upsert, deleted_chunk_ids

