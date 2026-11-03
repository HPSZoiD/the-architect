# Status — what works, what doesn\'t

Last updated: 2026-11-03 (Phase 2 voice loop implemented and unit-verified)

## Working

- Repo skeleton per plan layout (src/architect/{core,audio,brain,tools,memory,scheduler,daemon,cli}, tests/, scripts/, docs/).
- pyproject.toml with ruff / mypy / pytest-asyncio config; .gitignore covering .env, *.wav, data/, .pytest_temp/.
- Config system P0-T2: pydantic-settings-typed Settings loaded from config.yaml, secrets from .env; clear ConfigError for missing/invalid config; strict unknown-key rejection. 6 unit tests.
- Logging P0-T3: JSONL to ~/.architect/logs/YYYYMMDD.jsonl, secret redaction (incl. bearer/api_key/sk-/gsk_), no audio logs. 5 unit tests.
- Event bus P0-T3: sync + async handlers, on/off/emit/emit_async. 7 unit tests.
- scripts/verify_stack.py: imports + versions of base and audio stacks verified OK on this machine (see BENCHMARKS.md).
- LLM spike P0-T7 **run and verified**:
  - Fast: openai/gpt-oss-120b on Groq. Best TTFT 0.61 s warm (measured via gpt-oss reasoning-aware code; cold processes ~1.3 s).
  - Heavy: local keyless proxy http://127.0.0.1:9655/v1 exposing DeepSeek Web models. Model deepseek-reasoner TTFT ~1.41-1.48 s, streaming works. deepseek-v4-pro alternative measured.
- Spike scripts written for STT / TTS / wake word (manual, need mic).
- **Phase 1 (text brain) implemented and verified locally**:
  - P1-T1/T2: LLMProvider interface, OpenAI-compatible + Anthropic adapters,
    retries with backoff, timeouts, typed LLMError, and one normalized event
    stream (	ext_delta, 	ool_call, done, error).
  - P1-T3: file-based prompt system (rain/prompts/system.md) injecting profile,
    current datetime, and tool list.
  - P1-T4: rule-based router (length + whole-word intent keywords) with
    config-driven thresholds, logged reasons, and /fast//heavy overrides.
  - P1-T5: Tool base class, registry with JSON-schema validation, and get_time
    + echo tools.
  - P1-T6: agent loop (max 5 steps, malformed-call handling, tool-error feedback,
    final no-tool summarization call).
  - P1-T7: in-memory conversation state with turn-level token-budget trimming.
  - P1-T8: rchitect chat REPL with streaming, /fast, /heavy, /auto,
    /reset, /quit, --verbose.
  - P1-T9: 	ests/eval/p1_cases.yaml (30 cases) + scripts/eval_p1.py runner
    (--live for real tool-use checks).
- **Phase 2 (voice loop) implemented and unit-verified**:
  - P2-T1: Custom asyncio pipeline in rchitect.audio.session (D-015).
  - P2-T2: Audio I/O layer (io.py), device selection, rchitect voice --list-devices verified on Windows 11 PortAudio.
  - P2-T3: Energy VAD and utterance recorder (ad.py) with configurable silence timeout, pre-roll, and sub-300 ms utterance rejection.
  - P2-T4: Push-to-talk (ptt.py) with Windows RegisterHotKey global hotkey (default ctrl+alt+space) and stdin ENTER fallback.
  - P2-T5: STT integration (stt.py) with Faster-Whisper and empty/hallucination filter list.
  - P2-T6: TTS integration (	ts.py, 	extnorm.py, speaker.py) with Kokoro, speech text normalization, and sentence-level streaming.
  - P2-T7: Wake word integration (wake.py) with OpenWakeWord and acknowledgement chime (feature-flagged).
  - P2-T8: Barge-in interruption handler canceling in-flight agent tasks and stopping audio playback, with higher VAD threshold during speech.
  - P2-T9: Explicit state machine (state.py) covering IDLE -> LISTENING -> TRANSCRIBING -> THINKING -> SPEAKING -> IDLE with INTERRUPTED handling; 50 rapid interrupt cycles stress-tested without deadlocks.
  - P2-T10: Voice CLI command (rchitect voice) wiring the full loop with voice mode system prompt addendum (oice_addendum.md).
  - P2-T11: Latency instrumentation (latency.py) recording per-turn timings to oice_latency.jsonl and summary reporting via scripts/voice_latency_report.py.

- **Phase 3 (Hands: Tools, Scheduler, Permissions)**:
  - P3-T1: Permission layer and safety model fully implemented. docs/SAFETY.md published; PermissionManager and AuditLogger in src/architect/tools/permissions.py; path sandbox with canonicalization (Path.resolve()) preventing traversal attacks; app allowlist; risk levels (safe, confirm, dangerous); fail-closed confirmation with 15s timeout; audit logging to udit.jsonl; full integration into ToolRegistry. 13 unit tests added.

## Not working / pending

- Hardware spikes P0-T5, T6, T8: **skipped by user waiver** (2026-11-03, D-008). Wake word is feature-flagged OFF until hardware check.
- Phase 2 Stop Gate 2 exit criteria requiring live mic session:
  - 20-turn live scripted session for latency (target p50 <= 1.5 s).
  - STT accuracy check (>=90% intent accuracy).
  - Live barge-in stopping audio <= 300 ms in 9/10 trials.
  - Acoustic self-trigger check (assistant hearing itself) over 10 consecutive spoken replies.
  - Idle CPU usage measurement (<15% of one core).

## Test suite

176 unit tests, all passing:
- Core config, logging, event bus: 18 tests
- Brain (router, agent, conversation, tools, LLM providers): 68 tests
- Audio (io, vad, ptt, stt, tts, wake, textnorm, speaker, state, session, latency): 77 tests

uff check, 
uff format --check, and mypy clean across all 68 source files.
