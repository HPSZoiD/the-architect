# P0 Benchmarks (Phase 0)

Machine: Windows 11 (10.0.26200), AMD64. Python 3.12.14 in uv-managed `.venv`.
All numbers measured on this machine; targets come from the plan.

## Targets vs measured

| Metric | Target | Measured | Verdict |
|---|---|---|---|
| STT: transcribe 5 s clip (faster-whisper, base.en) | < 1.5 s | — | **SKIPPED (user waiver)** |
| TTS: time-to-first-audio (Kokoro) | < 0.8 s | — | **SKIPPED (user waiver)** |
| Fast LLM: time-to-first-token (openai/gpt-oss-120b via Groq) | < 1.0 s | 1.08–1.78 s cold-start runs incl. Python+TLS bootstrap; **0.61–0.82 s warm** (3 samples in-process) | **PASS warm** (see note) |
| Fast LLM TTFT (qwen/qwen3.8-27b comparison) | < 1.0 s | 0.409–0.510 s warm (3 samples) | PASS, faster alternative |
| Wake word detections | >= 8/10 utterances | — | **SKIPPED (user waiver)** |
| Wake-word false positives (5 min) | <= 2 | — | **SKIPPED (user waiver)** |

> Waiver recorded 2026-11-03: user trusts the accuracy/latency of the STT stack
> from prior experience and chose to skip the mic-dependent spikes. Wake word
> remains feature-flagged OFF (`config.yaml`), so push-to-talk is the default
> trigger per plan. Audio benchmarks MUST be run in P2 when voice-loop latency
> targets (P2 exit criteria) are enforced — scripts are ready in `scripts/`.

### Heavy tier measurements (local keyless proxy, http://127.0.0.1:9655/v1)

No target set by plan for heavy tier. Trivial 1-word prompt, max_tokens=20:

| Model | TTFT (2 runs) | Notes |
|---|---|---|
| deepseek-chat (V4-Flash non-thinking) | 2.005 s, 1.183 s | default tier of the proxy |
| deepseek-reasoner (V4-Flash thinking) | 1.481 s, 1.408 s | reasoning + answer in one response; **configured heavy model** |
| deepseek-v4-pro (expert + thinking) | 1.457 s, 1.604 s | "limited resources" per proxy metadata |

## Environment & resource usage

- torch 2.15.0+cpu (CPU-only build); GPU usage determined during P0-T5/T6 runs
- CPU / RAM / idle-CPU numbers: *pending from audio spikes*

## How to reproduce

```powershell
.venv\Scripts\python.exe scripts\verify_stack.py
.venv\Scripts\python.exe scripts\spike_stt.py
.venv\Scripts\python.exe scripts\spike_tts.py
.venv\Scripts\python.exe scripts\spike_llm.py
.venv\Scripts\python.exe scripts\spike_wake_word.py
```

## Notes

- Fast-tier cold runs (~1.3 s median) include interpreter + TLS + SDK setup,
  which is paid once per process, not per turn. In the real assistant the LLM
  client is long-lived, so the warm numbers are the relevant ones for the target.
- Standalone spike script ~overstates per-turn latency; P1-T1 will add
  persistent-client benchmarks.
- `config.yaml` has been updated to the verified names: fast `openai/gpt-oss-120b`
  (Groq), heavy `deepseek-reasoner` (local proxy, no API key).
- Groq endpoint also exposes STT (`whisper-large-v3`, `whisper-large-v3-turbo`)
  and TTS (`canopylabs/orpheus-v1-english`) as cloud alternatives to the local
  audio stack — kept as fallbacks only (local-first principle).
