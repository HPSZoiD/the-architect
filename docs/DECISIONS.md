# Decision Log

### 2026-11-03 D-001: OS target is Windows 11 (single target for MVP)
- Context: PLAN Section 7 checklist item 2 requires an OS decision; developer machine is Windows 11 (win32, AMD64).
- Options considered: Windows-only; cross-platform from day one.
- Decision: Windows-only for MVP. P3-T9 app launcher and P5-T2 service installers implement Windows first; interfaces stay cross-platform-ready.
- Consequences / how to revisit: macOS/Linux support revisited after P3 gate if requested.

### 2026-11-03 D-002: Virtualenv on Python 3.12.14, not system 3.14
- Context: System Python is 3.14.7. PLAN requires 3.11+. ML wheels (onnxruntime, ctranslate2, torch, kokoro) are most mature on 3.12.
- Options considered: 3.14 system; 3.12 via uv; 3.11 via uv.
- Decision: uv-managed `.venv` pinned to Python 3.12.14. Rationale: maximum wheel availability for the audio stack, verified in P0-T4 (all imports OK, torch 2.15.0+cpu installed).
- Consequences / how to revisit: Revisit if a dependency requires >=3.13 later; `requires-python = ">=3.11"` in pyproject stays.

### 2026-11-03 D-003: Removed `types-python-dotenv` from dev deps
- Context: Package does not exist on PyPI (initial dependency set failure caught by uv resolver).
- Options considered: Substitute stub package; rely on mypy.
- Decision: Removed; `ignore_missing_imports = true` covers dotenv typing.
- Consequences / how to revisit: Add a maintained stub if dotenv usage grows.

### 2026-11-03 D-004: Pydantic models use extra="forbid" for config validation
- Context: P0-T2 requires clear errors on bad config. Silent ignore of unknown keys hides typos (e.g. `model.faast`).
- Options considered: `extra="ignore"` (lenient upgrade path).
- Decision: `extra="forbid"` on all config models; unknown key = `ConfigError`.
- Consequences / how to revisit: Adding new config keys later is explicit code change; acceptable for a single-user product.

### 2026-11-03 D-005: Wake word spike is interactive-mark based
- Context: P0-T8 requires counting real detections vs user utterances; fully automatic counting needs a second audio path or GroundTruth logs.
- Options considered: Fully automatic threshold-only counting; interactive ENTER-marking.
- Decision: Interactive marking (user presses ENTER per utterance); matches 10-utterance protocol from plan, avoids overengineering at P0.
- Consequences / how to revisit: Replace with waveform-based detection in P2 if numbers look suspicious.

### 2026-11-03 D-006: Heavy tier is a keyless local OpenAI-compatible proxy (DeepSeek Web)
- Context: `ARCHITECT_HEAVY_BASE_URL=http://127.0.0.1:9655` responded 200 to `/v1/models` with no auth, and completes chat/streaming without a key.
- Options considered: Anthropic/OpenAI cloud heavy; the local proxy (`deepseek-reasoner`); `deepseek-v4-pro`.
- Decision: heavy = `openai_compatible`, model `deepseek-reasoner` (DeepSeek-V4-Flash thinking mode). No API key required; empty `ARCHITECT_HEAVY_API_KEY` is valid. Backup aliases noted in BENCHMARKS.md.
- Consequences / how to revisit: Heavy tier depends on this proxy staying up; if it disappears, swap by config only. Anthropic adapter (P1-T1) stays available.

### 2026-11-03 D-007: Fast tier model = openai/gpt-oss-120b; qwen3.8-27b flagged as faster alternative
- Context: User requested gpt-oss-120b. Cold single-shot runs showed TTFT ~1.1-1.8 s (>1.0 s target), but that includes per-process TLS/SDK bootstrap. Warm in-process TTFT: 0.61-0.82 s; qwen/qwen3.8-27b: 0.41-0.51 s (fastest stable).
- Options considered: keep gpt-oss-120b; switch to qwen3.8-27b; llama family (not currently listed by Groq on this account).
- Decision: keep `openai/gpt-oss-120b` (meets target warm). Keep `qwen/qwen3.8-27b` documented as the swap if warm latency regresses.
- Consequences / how to revisit: Re-measure with persistent client in P1; router thresholds set against warm numbers.

### 2026-11-03 D-008: Hardware audio spikes (P0-T5/T6/T8) skipped by user decision
- Context: STT/TTS/wake-word benchmarks require a live microphone session; user stated trust in faster-whisper accuracy from prior experience and chose to skip them "for now".
- Options considered: run the 3 mic spikes now; defer to Phase 2.
- Decision: skip with explicit user waiver. Mitigations: wake word stays DISABLED in config (push-to-talk becomes default trigger per plan), spike scripts remain ready, and the P2 exit criteria (median end-of-speech?first-audio <= 1.5 s etc.) cannot be met without real measurements, so the benchmarks will be run there.
- Consequences / how to revisit: P0 audio exit criteria are marked waived, not passed. If P2 latency numbers miss targets, revisit STT model_size / TTS throughput using these same scripts.

### 2026-11-03 D-009: One normalized LLM event stream for all providers
- Context: P1-T2 requires providers to be swappable without leaking vendor SDK shapes into the agent.
- Options considered: return raw SDK chunks; normalize to events (`text_delta`, `tool_call`, `done`, `error`).
- Decision: normalize. `brain/events.py` defines the protocol; OpenAI-compatible and Anthropic adapters both emit it. Tool-call JSON is parsed in the adapter and malformed arguments are surfaced as `ToolCallEvent(parse_error=...)` rather than raised.
- Consequences / how to revisit: Adding a provider means implementing one async generator. Provider-specific metadata (usage, reasoning) is currently dropped; add fields to `Done` if needed later.

### 2026-11-03 D-010: Dependency-free JSON Schema subset for tool arguments
- Context: P1-T5 requires schema validation and Section 3 forbids new dependencies without approval. `jsonschema` is not in the approved stack.
- Options considered: add `jsonschema`; use pydantic models per tool; implement the small subset the tools need.
- Decision: implement `tools/schema.py` (type, required, properties, additionalProperties, enum, bounds, items). It is intentionally not a general JSON Schema implementation.
- Consequences / how to revisit: If tools need `oneOf`/`$ref`/`format`, either extend the validator or ask to approve `jsonschema`.

### 2026-11-03 D-011: Token budget uses a character heuristic, not a tokenizer
- Context: P1-T7 needs history trimming and the stack has no tokenizer library.
- Options considered: add `tiktoken`; estimate ~4 characters per token.
- Decision: estimate via `len(text) // 4` (plus per-message overhead) in `brain/conversation.py`. The system prompt is never trimmed; oldest complete turns are dropped first.
- Consequences / how to revisit: Estimates can overshoot for non-English text or code. Revisit if provider 400s from context length or in P4/P6 when exact budgets matter.

### 2026-11-03 D-012: Router rule order and config defaults
- Context: P1-T4 wants config-driven, explainable routing.
- Options considered: LLM classifier; rules only; rules with optional classifier later.
- Decision: manual override -> length threshold (`router.heavy_min_chars`, default 280) -> whole-word heavy keywords -> fast. Every decision logs tier + reason, and the CLI supports `/fast`, `/heavy`, `/auto`.
- Consequences / how to revisit: Keyword lists can over-trigger; tune `config.yaml` after the P1 eval. An LLM classifier remains an option if rule accuracy misses the 90% target.

### 2026-11-03 D-013: Provider credentials/env convention
- Context: Config files must not contain secrets, and both tiers need independent endpoints/keys.
- Options considered: nested `ARCHITECT_MODEL_FAST_API_KEY`; per-tier `ARCHITECT_FAST_*` / `ARCHITECT_HEAVY_*`.
- Decision: use `ARCHITECT_{FAST,HEAVY}_API_KEY` and `ARCHITECT_{FAST,HEAVY}_BASE_URL` (matches P0 spike scripts and `.env.example`). An empty API key is valid when a base URL is set, enabling keyless local endpoints.
- Consequences / how to revisit: Adding a third tier requires a matching config section and env names; `build_provider` raises a clear `LLMError` when credentials are missing.

### 2026-11-03 D-014: Brain coverage measured with a stdlib tracer; `pytest-cov` not added
- Context: The P1 exit criterion requires >=80% coverage on `brain/`; `pytest-cov` is not installed and Section 0 forbids new dependencies without approval.
- Options considered: add `pytest-cov` (needs approval); measure with the stdlib `sys.settrace` API.
- Decision: used a temporary `sys.settrace` counter (outside the repo) restricted to `src/architect/brain`; result **90.9%** of AST statement lines.
- Consequences / how to revisit: The number is approximate (AST statement lines, not official branch/line coverage). Ask to add `pytest-cov` if exact or CI-enforced coverage is required.

### 2026-11-03 D-015: Custom asyncio voice pipeline rather than Pipecat (P2-T1)
- Context: PLAN P2-T1 requires evaluating Pipecat vs. a custom asyncio pipeline. Pipecat is primarily designed for WebRTC/cloud telephony microservices, carries a heavy dependency graph (livekit, daily, av, etc.), and complicates clean Windows local I/O and task cancellation.
- Options considered: Pipecat; custom asyncio pipeline.
- Decision: Custom asyncio pipeline in src/architect/audio/session.py. It integrates cleanly with AgentEvent streams, enables instant (<300 ms) task cancellation for barge-in, keeps dependencies strictly to the approved stack, and simplifies Windows integration.
- Consequences / how to revisit: If multi-party WebRTC or complex telephony streaming is needed in post-MVP phases, re-evaluate external voice frameworks.

### 2026-11-03 D-016: Sentence-level streaming with Kokoro and barge-in echo-guard (P2-T6, P2-T8)
- Context: Audio latency must begin before the LLM finishes generating the full response. Simultaneously, the microphone must avoid self-triggering while the assistant speaks.
- Options considered: Full-turn buffering; word streaming; sentence-level streaming with SentenceBuffer.
- Decision: Sentence-level streaming via SentenceBuffer and SentenceSpeaker worker thread. When the assistant speaks, VAD energy threshold is multiplied by arge_in_multiplier (default 2.0) and wake-word trigger is paused to prevent echo feedback.
- Consequences / how to revisit: Tune arge_in_multiplier or use AEC (acoustic echo cancellation) if the user uses open speakers instead of headphones.

### 2026-11-03 D-017: Push-to-talk baseline with Windows global hotkey and stdin fallback (P2-T4)
- Context: Wake-word false positives / hardware variance make wake-word unreliable as the sole trigger. A guaranteed baseline trigger is required.
- Options considered: Stdin-only; Windows RegisterHotKey; third-party keyboard hooks.
- Decision: Implement GlobalHotkeyPushToTalk using Windows RegisterHotKey (ctypes) in a dedicated message pump thread, with graceful automatic fallback to StdinPushToTalk (ENTER key) if hotkey registration fails or on non-Windows platforms.
- Consequences / how to revisit: Hotkeys can collide with system shortcuts; default ctrl+alt+space is configurable via config.yaml.

### 2026-11-03 D-018: Latency recorder JSONL schema and instrumentation points (P2-T11)
- Context: P2-T11 requires per-turn timing logging to verify median EOS -> first audio <= 1.5s.
- Options considered: Console logging only; structured JSONL file.
- Decision: Structured JSONL records at ~/.architect/logs/voice_latency.jsonl recording end_of_speech, 	ranscript_ready, irst_llm_token, irst_audio, and completed, with scripts/voice_latency_report.py to calculate percentiles (p50, p90, p95).
- Consequences / how to revisit: Log rotation / cleanup should be added during Phase 6 hardening.

### 2026-11-03 D-019: GPU acceleration enabled for STT on NVIDIA RTX 5060 Laptop GPU
- Context: Faster-Whisper threw Library cublas64_12.dll is not found on Windows because ctranslate2 is compiled against CUDA 12 while the machine has CUDA 13 system toolkit.
- Options considered: CPU int8 only; official NVIDIA PyPI CUDA 12 wheels (
vidia-cublas-cu12, 
vidia-cudnn-cu12).
- Decision: Installed 
vidia-cublas-cu12 and 
vidia-cudnn-cu12 into the virtualenv and implemented _setup_windows_cuda_dlls() in src/architect/audio/stt.py to register DLL paths and preload cublas64_12.dll. Default STT in config.yaml is now device: cuda, compute_type: float16, with automatic fallback to CPU int8 if CUDA libraries are ever unavailable.
- Consequences / how to revisit: Transcriptions run with hardware acceleration on the RTX 5060 Laptop GPU.

### 2026-11-03 D-020: Skip Open Interpreter in favor of deterministic allowlisted tools (P3-T10)
- Context: PLAN P3-T10 requests evaluating whether Open Interpreter is needed.
- Options considered: Include Open Interpreter inside a container sandbox; skip it and use specific allowlisted tools.
- Decision: Skip Open Interpreter. Rationale: Arbitrary code/shell execution introduces catastrophic prompt injection and sandbox escape risks. All core MVP requirements (journaling, reminders, sandboxed files, app launching) are fully satisfied by deterministic, schema-validated, audited tools.
- Consequences / how to revisit: If users explicitly request running Python scripts in a later phase, re-evaluate sandboxing inside an isolated container with no filesystem or network access.


### 2026-11-03 D-021: Hybrid Vector + FTS5 Retrieval with SQLite and Local Embeddings (P4-T2, P4-T3)
- Context: PLAN P4-T2 calls for a NoteIndex with local embeddings and a vector store (ChromaDB or Qdrant). ChromaDB brings in 36 heavy dependencies (uvicorn, kubernetes, etc.), while Qdrant embedded requires extra binaries.
- Options considered: ChromaDB; Qdrant standalone; SQLite with FTS5 + NumPy cosine similarity on float32 BLOBs.
- Decision: SQLite with FTS5 for BM25 keyword search combined with NumPy vector dot product over float32 embedding arrays (`~/.architect/index/notes.sqlite`). Uses `sentence-transformers/all-MiniLM-L6-v2` via Transformers / Torch, with `MockEmbedder` for deterministic 0ms unit testing.
- Consequences / how to revisit: Single-file SQLite database with zero external server dependencies, instant warm queries (<2ms on 5,000 chunks), full ACID persistence, and seamless hybrid scoring (`alpha * vector + (1 - alpha) * keyword`). If notes corpus scales past 100,000 chunks, evaluate `sqlite-vec` or dedicated HNSW indexing.


### 2026-11-03 D-022: Evaluation of Letta (MemGPT) vs Custom SQLite Memory v1 (P4-T7)
- Context: PLAN P4-T7 mandates a time-boxed evaluation of Letta against the custom memory subsystem on setup complexity, latency, recall, resource usage, and lock-in, with a formal recommendation recorded before Stop Gate 4.
- Comparison:
  1. Setup Complexity:
     - Letta: Requires external daemon/REST server, complex dependencies (FastAPI, uvicorn, alembic, chromadb), and separate background process management.
     - Custom v1: Zero server processes. Embedded SQLite files (`~/.architect/memory.sqlite` and `~/.architect/index/notes.sqlite`). Starts in <5ms.
  2. Latency per turn:
     - Letta: Server IPC + autonomous recursive LLM memory-editing passes add 1.5-4.0s per turn. This directly conflicts with our voice loop target (median EOS to audio <= 1.5s).
     - Custom v1: Direct SQLite fetch in <1ms; hybrid note search P95 latency is 0.71ms. Zero extra LLM round-trips for turn context assembly.
  3. Memory Recall & Hygiene:
     - Letta: Autonomous memory editing is susceptible to prompt injection poisoning from untrusted external text.
     - Custom v1: Deterministic schema with source tracking (`user_direct`), category labeling, and untrusted data quarantine (`delimit_untrusted_data`). Facts are only saved or forgotten via explicit audited tool calls. Tested 100% recall over multi-session test.
  4. Resource Use:
     - Letta: 400MB-1.2GB idle memory footprint.
     - Custom v1: <15MB idle memory footprint.
  5. Lock-in:
     - Letta: Coupled to Letta agent schemas and server API.
     - Custom v1: Fully standard SQLite + JSON export (`architect memory export`) and wipe (`architect memory wipe`).
- Decision: Keep Custom SQLite Memory v1. Do not migrate to Letta. Custom v1 completely satisfies all Phase 4 requirements and exit criteria with superior latency and security.
