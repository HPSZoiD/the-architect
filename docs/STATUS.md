# Status — what works, what doesn't

Last updated: 2026-11-03 (Phase 0)

## Working

- Repo skeleton per plan layout (src/architect/{core,audio,brain,tools,memory,scheduler,daemon,cli}, tests/, scripts/, docs/).
- `pyproject.toml` with ruff / mypy / pytest-asyncio config; `.gitignore` covering `.env`, `*.wav`, `data/`.
- Config system P0-T2: `pydantic-settings`-typed `Settings` loaded from `config.yaml`, secrets from `.env`; clear `ConfigError` for missing/invalid config; strict unknown-key rejection. 6 unit tests.
- Logging P0-T3: JSONL to `~/.architect/logs/YYYYMMDD.jsonl`, secret redaction (incl. bearer/api_key/sk-/gsk_), no audio logs. 5 unit tests.
- Event bus P0-T3: sync + async handlers, `on/off/emit/emit_async`. 7 unit tests.
- `scripts/verify_stack.py`: imports + versions of base and audio stacks verified OK on this machine (see `BENCHMARKS.md`).
- LLM spike P0-T7 **run and verified**:
  - Fast: `openai/gpt-oss-120b` on Groq. Best TTFT 0.61 s warm (measured via gpt-oss reasoning-aware code; cold processes ~1.3 s).
  - Heavy: local keyless proxy `http://127.0.0.1:9655/v1` exposing DeepSeek Web models. Model `deepseek-reasoner` TTFT ~1.41-1.48 s, streaming works. `deepseek-v4-pro` alternative measured.
- Spike scripts written for STT / TTS / wake word (manual, need mic).

## Not working / pending

- Hardware spikes P0-T5, T6, T8: **skipped by user waiver** (2026-11-03, D-008).
  Scripts remain in `scripts/`; benchmarks must be re-run for Phase 2 voice latency
  targets. Wake word is feature-flagged OFF until then.
- Nothing from Phase 1+ exists.

## Test suite

23 unit tests, all passing; `ruff check`, `ruff format`, `mypy` clean.
