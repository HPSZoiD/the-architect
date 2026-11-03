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
