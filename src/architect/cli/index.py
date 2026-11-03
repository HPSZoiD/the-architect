"""CLI command for note index management (P4-T2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from architect.core.settings import Settings
from architect.memory.embeddings import LocalTransformerEmbedder
from architect.memory.index import NoteIndex


def run_index(
    *,
    rebuild: bool = False,
    sync: bool = False,
    config_dir: str | None = None,
    embedder: Any | None = None,
) -> int:
    settings = Settings.load(config_dir)
    watch_dirs = [Path(p).expanduser().resolve() for p in settings.paths.allowed_paths]
    print(f"Notes directories to index: {[str(d) for d in watch_dirs]}")

    if embedder is None:
        embedder = LocalTransformerEmbedder()
    index = NoteIndex(embedder=embedder)

    if rebuild:
        print("Rebuilding notes index from scratch...")
        count = index.rebuild(watch_dirs)
        print(f"Rebuild complete. Indexed {count} chunks.")
    else:
        print("Syncing notes index incrementally...")
        upserts, deletes = index.sync(watch_dirs)
        print(f"Sync complete. {upserts} chunks upserted, {deletes} chunks removed.")

    print(f"Total chunks in index: {index.count()}")
    return 0
