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
