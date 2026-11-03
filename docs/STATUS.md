# Status — what works, what doesn't

Last updated: 2026-11-03 (Phase 0)

## Working

- Repo skeleton per plan layout (src/architect/{core,audio,brain,tools,memory,scheduler,daemon,cli}, tests/, scripts/, docs/).
- `pyproject.toml` with ruff / mypy / pytest-asyncio config; `.gitignore` covering `.env`, `*.wav`, `data/`.
- Config system P0-T2: `pydantic-settings`-typed `Settings` loaded from `config.yaml`, secrets from `.env`; clear `ConfigError` for missing/invalid config; strict unknown-key rejection. 6 unit tests.
- Logging P0-T3: JSONL to `~/.architect/logs/YYYYMMDD.jsonl`, secret redaction (incl. bearer/api_key/sk-/gsk_), no audio logs. 5 unit tests.
- Event bus P0-T3: sync + async handlers, `on/off/emit/emit_async`. 7 unit tests.
- `scripts/verify_stack.py`: imports + versions of base and audio stacks verified OK on this machine (see `BENCHMARKS.md`).
- Spike scripts written for STT / TTS / LLM / wake word (manual, need mic + `.env` keys).

## Not working / pending

- Hardware spikes P0-T5, T6, T8: require microphone + speakers; not yet run by the agent.
- LLM spike P0-T7: requires API keys in `.env` (user will add them); not yet run.
- `BENCHMARKS.md` targets: only template targets recorded until spikes run.
- Nothing from Phase 1+ exists.

## Test suite

23 unit tests, all passing; `ruff check`, `ruff format`, `mypy` clean.
