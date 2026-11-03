# Status — what works, what doesn\'t

Last updated: 2026-11-03 (Phase 3 Hands implemented and verified)

## Working

- Repo skeleton per plan layout (src/architect/{core,audio,brain,tools,memory,scheduler,daemon,cli}, tests/, scripts/, docs/).
- pyproject.toml with ruff / mypy / pytest-asyncio config; .gitignore covering .env, *.wav, data/, .pytest_temp/.
- Config system P0-T2: pydantic-settings-typed Settings loaded from config.yaml, secrets from .env; clear ConfigError for missing/invalid config; strict unknown-key rejection.
- Logging P0-T3: JSONL to ~/.architect/logs/YYYYMMDD.jsonl, secret redaction (incl. bearer/api_key/sk-/gsk_), no audio logs.
- Event bus P0-T3: sync + async handlers, on/off/emit/emit_async.
- scripts/verify_stack.py: imports + versions of base and audio stacks verified OK on this machine (see BENCHMARKS.md).
- LLM spike P0-T7 **run and verified**:
  - Fast: openai/gpt-oss-120b on Groq. Best TTFT 0.61 s warm.
  - Heavy: local keyless proxy http://127.0.0.1:9655/v1 exposing DeepSeek Web models (deepseek-reasoner).
- **Phase 1 (text brain) implemented and verified**:
  - Normalized LLM events (	ext_delta, 	ool_call, done, error).
  - Prompt system (rain/prompts/system.md) with persona and tool definitions.
  - Rule-based router (length + intent keywords) with logged decisions.
  - Tool registry with JSON-schema validation.
  - Conversation state with token budget trimming.
  - rchitect chat REPL with streaming.
- **Phase 2 (voice loop) implemented and verified**:
  - Custom asyncio voice pipeline (session.py, io.py, speaker.py).
  - PortAudio input/output with device listing (rchitect voice --list-devices).
  - Energy VAD + endpointing (700 ms silence, 200 ms pre-roll).
  - Push-to-talk (ctrl+alt+space global hotkey + ENTER fallback).
  - Faster-Whisper STT with CUDA 12 float16 on NVIDIA RTX 5060 Laptop GPU.
  - Kokoro TTS with sentence-level streaming and text normalization for speech.
  - Instant barge-in (<300 ms) canceling LLM/TTS streams.
  - Deterministic state machine with 50-cycle interrupt stress tests.
  - rchitect voice CLI session.
  - Latency recorder and scripts/voice_latency_report.py.
- **Phase 3 (Hands: Tools, Scheduler, Permissions) fully implemented**:
  - P3-T1: Permission layer and safety model. docs/SAFETY.md published; PermissionManager and AuditLogger in src/architect/tools/permissions.py; path sandbox with canonicalization (Path.resolve()) preventing traversal attacks; app allowlist; risk levels (safe, confirm, dangerous); fail-closed confirmation with 15s timeout; audit logging to ~/.architect/audit.jsonl; full integration into ToolRegistry.
  - P3-T2: Prompt-injection hygiene and untrusted data boundary (delimit_untrusted_data). Turns ingesting external notes/files block subsequent dangerous tools and force confirmation.
  - P3-T3: Reminder service (src/architect/scheduler/service.py) backed by APScheduler + SQLite job store (~/.architect/jobs.sqlite). Survives process restarts and handles downtime misfire reporting.
  - P3-T4: Natural-language time parsing (	ime_parse.py) supporting relative offsets, clock times, relative days, and ISO-8601 timestamps with timezone awareness, ambiguous time detection, and past time rejection.
  - P3-T5: Reminder tools (set_reminder, list_reminders, cancel_reminder) in src/architect/tools/reminders.py with TTS-friendly formatted outputs.
  - P3-T6: Reminder delivery (src/architect/scheduler/delivery.py) with OS-native desktop notifications, spoken alert dispatch, and polite re-announcement.
  - P3-T7: Journal tools (journal_append, journal_read) in src/architect/tools/journal.py appending timestamped markdown entries to ~/Journal/YYYY-MM-DD.md.
  - P3-T8: Sandboxed file tools (
ead_file, write_file, list_dir) in src/architect/tools/files.py. Atomic writes, size guards, no delete.
  - P3-T9: App launcher tool (open_app) in src/architect/tools/apps.py with strict allowlist.
  - P3-T10: Open Interpreter evaluated and skipped in favor of deterministic tools (D-020).
  - P3-T11: Phase 3 evaluation set (	ests/eval/p3_cases.yaml, 22 cases covering reminders, journaling, sandboxed files, traversal blocks, and prompt injection).

- **Phase 4 (Memory & Notes Search)**:
  - P4-T5 & P4-T6: Persistent SQLite fact store (\src/architect/memory/facts.py\) storing user facts and rolling conversation summaries with source tracking and timestamps. Bounded core memory block generator (<=800 tokens). Memory hygiene commands (JSON export, permanent wipe). Memory tools (emember_fact\, \orget_fact\, \list_facts\) integrated into registry. 7 unit tests added.

## Not working / pending

- Wake word is feature-flagged OFF until hardware check.
- Notes vector index (P4-T1..T4) and context assembly (P4-T8) in progress.

## Test suite

212 unit tests, all passing:
- Core config, logging, event bus: 18 tests
- Brain (router, agent, conversation, prompts, providers, prompt injection): 71 tests
- Audio (io, vad, ptt, stt, tts, wake, textnorm, speaker, state, session, latency): 77 tests
- Tools & Permissions (sandbox, audit, journal, files, apps, permissions): 24 tests
- Scheduler (time parsing, reminder service, persistence across restarts): 15 tests

uff check, 
uff format --check, and mypy clean across all 85 source files.
