# P0 Benchmarks (Phase 0)

Machine: Windows 11 (10.0.26200), AMD64. Python 3.12.14 in uv-managed `.venv`.
All numbers below must be measured on this machine; targets come from the plan.

## Targets vs measured

| Metric | Target | Measured | Verdict |
|---|---|---|---|
| STT: transcribe 5 s clip (faster-whisper, base.en) | < 1.5 s | *pending P0-T5* | pending |
| TTS: time-to-first-audio (Kokoro) | < 0.8 s | *pending P0-T6* | pending |
| Fast LLM: time-to-first-token | < 1.0 s | *pending P0-T7* | pending |
| Wake word detections | >= 8/10 utterances | *pending P0-T8* | pending |
| Wake-word false positives (5 min) | <= 2 | *pending P0-T8* | pending |

## Environment & resource usage

To be filled from spike runs:

- CPU model / cores / RAM: *pending*
- GPU present: *unknown until spike*; torch 2.15.0+cpu installed
- Idle CPU while listening (first look, P0): *pending*
- Peak RSS during STT Spike (base.en): *pending*
- Peak RSS during TTS spike: *pending*

## How to reproduce

```powershell
.venv\Scripts\python.exe scripts\spike_stt.py
.venv\Scripts\python.exe scripts\spike_tts.py
.venv\Scripts\python.exe scripts\spike_llm.py
.venv\Scripts\python.exe scripts\spike_wake_word.py
```

## Notes

- Kokoro/Torch installed CPU-only; if latency targets miss, consider CUDA build or swap modelsizes.
- `config.yaml` model names are placeholders until P0-T7 confirms against live APIs.
