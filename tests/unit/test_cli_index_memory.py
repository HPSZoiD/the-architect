"""Unit tests for CLI index and memory commands (P4-T2, P4-T6)."""

from pathlib import Path

from architect.cli.index import run_index
from architect.cli.memory import run_memory
from architect.memory.embeddings import MockEmbedder
from architect.memory.facts import FactStore


def test_cli_index_sync_and_rebuild(tmp_path: Path):
    cfg_file = tmp_path / "config.yaml"
    notes_dir = tmp_path / "notes"
    notes_dir.mkdir()
    (notes_dir / "note.md").write_text("# Hello\nWorld content.", encoding="utf-8")

    cfg_content = f"""
profile:
  name: "Architect"
  user_address: "sir"
model:
  fast:
    provider: openai_compatible
    model: "dummy"
  heavy:
    provider: openai_compatible
    model: "dummy"
paths:
  journal_dir: "{notes_dir.as_posix()}"
  allowed_paths:
    - "{notes_dir.as_posix()}"
"""
    cfg_file.write_text(cfg_content, encoding="utf-8")
    mock_emb = MockEmbedder(dimension=16)

    # Run sync with mock embedder for speed
    rc_sync = run_index(sync=True, config_dir=str(tmp_path), embedder=mock_emb)
    assert rc_sync == 0

    # Run rebuild
    rc_rebuild = run_index(rebuild=True, config_dir=str(tmp_path), embedder=mock_emb)
    assert rc_rebuild == 0


def test_cli_memory_export_and_wipe(tmp_path: Path, capsys):
    db_path = tmp_path / "mem.sqlite"
    store = FactStore(db_path=db_path)
    store.remember("User's name is Alice", category="profile")
    store.remember("User enjoys biking", category="preferences")

    export_file = tmp_path / "facts.json"

    # Export to file
    rc_export = run_memory(action="export", output_file=str(export_file), db_path=str(db_path))
    assert rc_export == 0
    assert export_file.is_file()
    assert "Alice" in export_file.read_text(encoding="utf-8")

    # Wipe with force=True
    rc_wipe = run_memory(action="wipe", force=True, db_path=str(db_path))
    assert rc_wipe == 0
    assert len(store.list_facts()) == 0

    # Export empty
    rc_export_empty = run_memory(action="export", db_path=str(db_path))
    assert rc_export_empty == 0
    captured = capsys.readouterr()
    assert "[]" in captured.out
