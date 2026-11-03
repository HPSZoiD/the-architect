"""Local hybrid vector + keyword note index with SQLite & FTS5 (P4-T2)."""

from __future__ import annotations

import contextlib
import datetime as dt
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from architect.core.logging_setup import get_logger
from architect.memory.embeddings import BaseEmbedder, MockEmbedder
from architect.memory.ingestion import NoteChunk, NotesScanner

logger = get_logger("memory.index")

_FTS_WORD_RE = re.compile(r"\w+", re.UNICODE)


def _sanitize_fts_query(query: str) -> str:
    """Extract valid word tokens and format into safe FTS5 query."""
    words = _FTS_WORD_RE.findall(query)
    if not words:
        return ""
    # Match any of the content terms (OR union with quotes)
    return " OR ".join(f'"{w}"' for w in words)


@dataclass(slots=True)
class NoteSearchResult:
    id: str
    path: str
    heading: str
    date: str | None
    mtime: float
    content: str
    score: float
    vector_score: float
    keyword_score: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "path": self.path,
            "heading": self.heading,
            "date": self.date,
            "mtime": self.mtime,
            "content": self.content,
            "score": round(self.score, 4),
            "vector_score": round(self.vector_score, 4),
            "keyword_score": round(self.keyword_score, 4),
        }


class NoteIndex:
    """Persistent hybrid vector and keyword index for note chunks."""

    def __init__(
        self,
        db_path: str | Path = "~/.architect/index/notes.sqlite",
        *,
        embedder: BaseEmbedder | None = None,
    ) -> None:
        self.db_path_raw = str(db_path)
        self.is_memory = self.db_path_raw == ":memory:"
        self.db_path = (
            Path(":memory:") if self.is_memory else Path(self.db_path_raw).expanduser().resolve()
        )
        self._memory_conn: sqlite3.Connection | None = None
        self.embedder = embedder or MockEmbedder()
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        if self.is_memory:
            if self._memory_conn is None:
                self._memory_conn = sqlite3.connect(":memory:")
                self._memory_conn.row_factory = sqlite3.Row
            return self._memory_conn

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        conn = self._get_connection()
        try:
            with conn:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS note_chunks (
                        id TEXT PRIMARY KEY,
                        path TEXT NOT NULL,
                        heading TEXT NOT NULL,
                        date TEXT,
                        mtime REAL NOT NULL,
                        content TEXT NOT NULL,
                        token_estimate INTEGER NOT NULL,
                        embedding BLOB NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_note_chunks_date
                    ON note_chunks(date);
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_note_chunks_path
                    ON note_chunks(path);
                    """
                )
                # Virtual table for keyword BM25 search
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS note_chunks_fts USING fts5(
                        id UNINDEXED,
                        path UNINDEXED,
                        heading,
                        content
                    );
                    """
                )
        finally:
            if not self.is_memory:
                conn.close()

    def count(self) -> int:
        conn = self._get_connection()
        try:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM note_chunks;").fetchone()
            return int(row["cnt"]) if row else 0
        finally:
            if not self.is_memory:
                conn.close()

    def clear(self) -> None:
        conn = self._get_connection()
        try:
            with conn:
                conn.execute("DELETE FROM note_chunks;")
                conn.execute("DELETE FROM note_chunks_fts;")
        finally:
            if not self.is_memory:
                conn.close()

    def upsert_chunks(self, chunks: list[NoteChunk]) -> int:
        if not chunks:
            return 0

        # Create combined representation for embedding: heading + content
        texts_to_embed = [
            f"{c.heading}\n{c.content}".strip() if c.heading else c.content for c in chunks
        ]
        embeddings = self.embedder.embed_texts(texts_to_embed)

        conn = self._get_connection()
        try:
            with conn:
                for chunk, emb in zip(chunks, embeddings, strict=True):
                    emb_bytes = emb.astype(np.float32).tobytes()
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO note_chunks (
                            id, path, heading, date, mtime, content, token_estimate, embedding
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            chunk.id,
                            chunk.path,
                            chunk.heading,
                            chunk.date,
                            chunk.mtime,
                            chunk.content,
                            chunk.token_estimate,
                            emb_bytes,
                        ),
                    )
                    # Update FTS
                    conn.execute("DELETE FROM note_chunks_fts WHERE id = ?;", (chunk.id,))
                    conn.execute(
                        """
                        INSERT INTO note_chunks_fts (id, path, heading, content)
                        VALUES (?, ?, ?, ?);
                        """,
                        (chunk.id, chunk.path, chunk.heading, chunk.content),
                    )
            return len(chunks)
        finally:
            if not self.is_memory:
                conn.close()

    def delete_chunks(self, chunk_ids: list[str]) -> int:
        if not chunk_ids:
            return 0
        conn = self._get_connection()
        try:
            with conn:
                placeholders = ",".join("?" for _ in chunk_ids)
                conn.execute(
                    f"DELETE FROM note_chunks WHERE id IN ({placeholders});",
                    chunk_ids,
                )
                conn.execute(
                    f"DELETE FROM note_chunks_fts WHERE id IN ({placeholders});",
                    chunk_ids,
                )
            return len(chunk_ids)
        finally:
            if not self.is_memory:
                conn.close()

    def search(
        self,
        query: str,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        k: int = 5,
        hybrid_alpha: float = 0.7,
    ) -> list[NoteSearchResult]:
        """Hybrid vector + keyword search over note chunks with optional date filtering."""
        clean_query = query.strip()
        if not clean_query:
            return []

        conn = self._get_connection()
        try:
            # 1. Fetch candidate chunks (apply date filter if provided)
            where_clauses: list[str] = []
            params: list[Any] = []

            if start_date:
                where_clauses.append("(date IS NOT NULL AND date >= ?)")
                params.append(start_date)
            if end_date:
                where_clauses.append("(date IS NOT NULL AND date <= ?)")
                params.append(end_date)

            sql = "SELECT id, path, heading, date, mtime, content, embedding FROM note_chunks"
            if where_clauses:
                sql += " WHERE " + " AND ".join(where_clauses)

            rows = conn.execute(sql, params).fetchall()
            if not rows:
                # If date filter returned nothing, check if mtime falls in date range
                if start_date or end_date:
                    rows = self._filter_by_mtime(conn, start_date, end_date)
                if not rows:
                    return []

            chunk_ids = [r["id"] for r in rows]
            id_to_row = {r["id"]: r for r in rows}

            # 2. Vector scoring
            vector_scores: dict[str, float] = {}
            if hybrid_alpha > 0.0:
                query_vec = self.embedder.embed_query(clean_query).astype(np.float32)
                query_norm = np.linalg.norm(query_vec)

                raw_embs = [
                    np.frombuffer(r["embedding"], dtype=np.float32) for r in rows
                ]
                emb_matrix = np.vstack(raw_embs)
                norms = np.linalg.norm(emb_matrix, axis=1)
                norms = np.where(norms == 0, 1e-9, norms)
                denom = norms * (query_norm if query_norm > 0 else 1e-9)
                dots = np.dot(emb_matrix, query_vec)
                cos_sims = dots / denom

                # Normalize cosine similarity [-1, 1] to [0, 1]
                for cid, sim in zip(chunk_ids, cos_sims, strict=True):
                    normalized_sim = float(max(0.0, (sim + 1.0) / 2.0))
                    vector_scores[cid] = normalized_sim
            else:
                for cid in chunk_ids:
                    vector_scores[cid] = 0.0

            # 3. Keyword (BM25) scoring via SQLite FTS5
            keyword_scores: dict[str, float] = {cid: 0.0 for cid in chunk_ids}
            if hybrid_alpha < 1.0:
                fts_query = _sanitize_fts_query(clean_query)
                if fts_query:
                    fts_sql = """
                        SELECT id, rank FROM note_chunks_fts
                        WHERE note_chunks_fts MATCH ?
                    """
                    fts_rows = conn.execute(fts_sql, (fts_query,)).fetchall()
                    if fts_rows:
                        # FTS5 rank is negative (lower = better match)
                        ranks = [float(r["rank"]) for r in fts_rows if r["id"] in id_to_row]
                        if ranks:
                            min_r = min(ranks)
                            max_r = max(ranks)
                            span = max_r - min_r
                            for r in fts_rows:
                                cid = r["id"]
                                if cid in id_to_row:
                                    rk = float(r["rank"])
                                    if span > 1e-6:
                                        # invert so best match gets 1.0, worst gets 0.1
                                        score = 0.1 + 0.9 * ((max_r - rk) / span)
                                    else:
                                        score = 1.0
                                    keyword_scores[cid] = float(score)

            # 4. Combine scores
            results: list[NoteSearchResult] = []
            for cid in chunk_ids:
                v_score = vector_scores.get(cid, 0.0)
                k_score = keyword_scores.get(cid, 0.0)
                comb_score = (hybrid_alpha * v_score) + ((1.0 - hybrid_alpha) * k_score)

                r = id_to_row[cid]
                results.append(
                    NoteSearchResult(
                        id=cid,
                        path=r["path"],
                        heading=r["heading"],
                        date=r["date"],
                        mtime=r["mtime"],
                        content=r["content"],
                        score=comb_score,
                        vector_score=v_score,
                        keyword_score=k_score,
                    )
                )

            # Sort descending by combined score
            results.sort(key=lambda x: x.score, reverse=True)
            return results[:k]
        finally:
            if not self.is_memory:
                conn.close()

    def _filter_by_mtime(
        self, conn: sqlite3.Connection, start_date: str | None, end_date: str | None
    ) -> list[sqlite3.Row]:
        """Fallback date filter checking modification timestamp."""
        all_rows = conn.execute(
            "SELECT id, path, heading, date, mtime, content, embedding FROM note_chunks;"
        ).fetchall()
        matched: list[sqlite3.Row] = []
        for r in all_rows:
            mtime_dt = dt.datetime.fromtimestamp(r["mtime"], tz=dt.UTC)
            mtime_str = mtime_dt.strftime("%Y-%m-%d")
            if start_date and mtime_str < start_date:
                continue
            if end_date and mtime_str > end_date:
                continue
            matched.append(r)
        return matched

    def sync(
        self,
        watch_dirs: Sequence[str | Path],
        *,
        cache_path: str | Path | None = None,
    ) -> tuple[int, int]:
        """Incremental sync: re-embeds only new or modified files.

        Returns (upserted_count, deleted_count).
        """
        if cache_path is None:
            if self.is_memory:
                cache_path = Path(".scanner_cache.json")
            else:
                cache_path = self.db_path.parent / "file_hashes.json"

        scanner = NotesScanner(list(watch_dirs), cache_path=cache_path)
        upserts, deletes = scanner.scan()

        del_count = 0
        if deletes:
            del_count = self.delete_chunks(deletes)

        upsert_count = 0
        if upserts:
            upsert_count = self.upsert_chunks(upserts)

        logger.info(f"NoteIndex sync complete: {upsert_count} upserted, {del_count} deleted.")
        return upsert_count, del_count

    def rebuild(
        self,
        watch_dirs: Sequence[str | Path],
        *,
        cache_path: str | Path | None = None,
    ) -> int:
        """Full rebuild: clears index and cache, re-indexes all files."""
        self.clear()
        if cache_path is None and not self.is_memory:
            cache_path = self.db_path.parent / "file_hashes.json"
        if cache_path and Path(cache_path).is_file():
            with contextlib.suppress(OSError):
                Path(cache_path).unlink()

        scanner = NotesScanner(list(watch_dirs), cache_path=cache_path or ".rebuild_cache.json")
        upserts, _ = scanner.scan()
        return self.upsert_chunks(upserts)

