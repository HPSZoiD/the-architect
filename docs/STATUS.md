# Status — what works, what doesn't

Last updated: 2026-11-03 (Phase 4 Memory & Notes Search implemented and verified)

## Working

- Repo skeleton per plan layout (`src/architect/{core,audio,brain,tools,memory,scheduler,daemon,cli}`, `tests/`, `scripts/`, `docs/`).
- `pyproject.toml` with ruff / mypy / pytest-asyncio config; `.gitignore` covering `.env`, `*.wav`, `data/`, `.pytest_temp/`.
- Config system P0-T2: pydantic-settings-typed `Settings` loaded from `config.yaml`, secrets from `.env`; clear `ConfigError` for missing/invalid config; strict unknown-key rejection.
- Logging P0-T3: JSONL to `~/.architect/logs/YYYYMMDD.jsonl`, secret redaction (incl. bearer/api_key/sk-/gsk_), no audio logs.
- Event bus P0-T3: sync + async handlers, on/off/emit/emit_async.
- `scripts/verify_stack.py`: imports + versions of base and audio stacks verified OK on this machine (see `BENCHMARKS.md`).
- LLM spike P0-T7 **run and verified**:
  - Fast: `openai/gpt-oss-120b` on Groq. Best TTFT 0.61 s warm.
  - Heavy: local keyless proxy `http://127.0.0.1:9655/v1` exposing DeepSeek Web models (`deepseek-reasoner`).
- **Phase 1 (text brain) implemented and verified**:
  - Normalized LLM events (`text_delta`, `tool_call`, `done`, `error`).
  - Prompt system (`brain/prompts/system.md`) with persona and tool definitions.
  - Rule-based router (length + intent keywords) with logged decisions.
  - Tool registry with JSON-schema validation.
  - Conversation state with token budget trimming.
  - `architect chat` REPL with streaming.
- **Phase 2 (voice loop) implemented and verified**:
  - Custom asyncio voice pipeline (`session.py`, `io.py`, `speaker.py`).
  - PortAudio input/output with device listing (`architect voice --list-devices`).
  - Energy VAD + endpointing (700 ms silence, 200 ms pre-roll).
  - Push-to-talk (`ctrl+alt+space` global hotkey + ENTER fallback).
  - Faster-Whisper STT with CUDA 12 float16 on NVIDIA RTX 5060 Laptop GPU.
  - Kokoro TTS with sentence-level streaming and text normalization for speech.
  - Instant barge-in (<300 ms) canceling LLM/TTS streams.
  - Deterministic state machine with 50-cycle interrupt stress tests.
  - `architect voice` CLI session.
  - Latency recorder and `scripts/voice_latency_report.py`.
- **Phase 3 (Hands: Tools, Scheduler, Permissions) fully implemented**:
  - P3-T1: Permission layer and safety model (`docs/SAFETY.md`, `PermissionManager`, `AuditLogger` at `~/.architect/audit.jsonl`, path sandboxing, app allowlist, confirmation timeouts).
  - P3-T2: Prompt-injection hygiene and untrusted data boundary (`delimit_untrusted_data`).
  - P3-T3: Reminder service (`src/architect/scheduler/service.py`) backed by APScheduler + SQLite job store (`~/.architect/jobs.sqlite`). Survives process restarts and handles downtime misfire reporting.
  - P3-T4: Natural-language time parsing (`time_parse.py`) supporting relative offsets, clock times, relative days, and ISO-8601 timestamps with timezone awareness, ambiguous time detection, and past time rejection.
  - P3-T5: Reminder tools (`set_reminder`, `list_reminders`, `cancel_reminder`) in `src/architect/tools/reminders.py` with TTS-friendly formatted outputs.
  - P3-T6: Reminder delivery (`src/architect/scheduler/delivery.py`) with OS-native desktop notifications, spoken alert dispatch, and polite re-announcement.
  - P3-T7: Journal tools (`journal_append`, `journal_read`) in `src/architect/tools/journal.py` appending timestamped markdown entries to `~/Journal/YYYY-MM-DD.md`.
  - P3-T8: Sandboxed file tools (`read_file`, `write_file`, `list_dir`) in `src/architect/tools/files.py`. Atomic writes, size guards, no delete.
  - P3-T9: App launcher tool (`open_app`) in `src/architect/tools/apps.py` with strict allowlist.
  - P3-T10: Open Interpreter evaluated and skipped in favor of deterministic tools (D-020).
  - P3-T11: Phase 3 evaluation set (`tests/eval/p3_cases.yaml`, 22 cases covering reminders, journaling, sandboxed files, traversal blocks, and prompt injection).
- **Phase 4 (Memory & Notes Search) fully implemented**:
  - P4-T1: Notes ingestion and incremental scanner (`src/architect/memory/ingestion.py`) with heading/paragraph chunking and SHA-256 change detection.
  - P4-T2: `NoteIndex` (`src/architect/memory/index.py`) backed by SQLite and FTS5 with float32 vector BLOBs and NumPy cosine similarity at `~/.architect/index/notes.sqlite`. CLI `architect index --rebuild` and `--sync`.
  - P4-T3: Notes search tool (`src/architect/tools/notes.py`) with hybrid scoring (`alpha * vector + (1 - alpha) * keyword`), natural language date parsing (`parse_date_query`), untrusted content delimiting, and path sandboxing.
  - P4-T4: Retrieval evaluation suite (`tests/eval/test_memory_eval.py`) with 32 synthetic notes corpus (`tests/eval/notes_corpus/`) and 28 test cases (`tests/eval/p4_cases.yaml`). Top-5 hit rate: 100% (target >=80%), Date query hit rate: 100% (target >=70%), P95 latency: 0.71ms (target <=400ms).
  - P4-T5: Persistent SQLite fact store (`src/architect/memory/facts.py`) storing user facts and rolling conversation summaries with source tracking and timestamps. Bounded core memory block generator (<=800 tokens).
  - P4-T6: Memory hygiene tools (`remember_fact`, `forget_fact`, `list_facts`), CLI commands (`architect memory export`, `architect memory wipe`), and untrusted data quarantine.
  - P4-T7: Letta evaluation completed and documented in `docs/DECISIONS.md` (`D-022`) comparing setup complexity, latency per turn, memory recall, resource use, and lock-in, with recommendation to keep custom SQLite memory v1.
  - P4-T8: Context assembly engine (`src/architect/brain/context.py`) strictly enforcing model token budget and priority order (System -> Core Memory -> User Query -> Retrieved Notes -> History).
  - P4-T9: Memory eval suite verifying multi-session fact persistence across 3 sessions, negative queries with zero hallucinations, and incremental single-file re-embedding.

## Not working / pending

- Wake word is feature-flagged OFF until hardware check.

## Test suite

235 unit & eval tests, all passing:
- Core config, logging, event bus: 18 tests
- Brain (router, agent, conversation, prompts, providers, context assembly, prompt injection): 76 tests
- Audio (io, vad, ptt, stt, tts, wake, textnorm, speaker, state, session, latency): 77 tests
- Tools & Permissions (sandbox, audit, journal, files, apps, permissions, notes search): 25 tests
- Scheduler (time parsing, reminder service, persistence across restarts): 15 tests
- Memory (ingestion, index, embeddings, facts, context assembly, CLI): 20 tests
- Phase 4 Retrieval & Memory Eval: 4 tests (covering 32 corpus notes, 28 evaluation cases, multi-session recall, negative query handling, incremental indexing)

`ruff check`, `ruff format --check`, and `mypy` 100% clean across all 53 source files.
