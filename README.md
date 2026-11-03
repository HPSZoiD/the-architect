# The Architect

A local-first, voice-driven execution assistant. See `docs/PLAN.md` for the
development plan, `docs/STATUS.md` for what currently works, and
`docs/DECISIONS.md` for design decisions.

## Quickstart

```powershell
# 1. Create the environment (Python 3.11+; repo uses .venv via uv)
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -e ".[dev,audio]"

# 2. Configure
copy .env.example .env    # then fill in your API keys
#   edit config.yaml for models/devices/paths

# 3. Verify the stack
.venv\Scripts\python.exe scripts\verify_stack.py

# 4. Run the checks
.venv\Scripts\python.exe -m pytest
.venv\Scripts\ruff.exe check src tests scripts
```

## Text assistant (Phase 1)

```powershell
.venv\Scripts\architect.exe chat
.venv\Scripts\architect.exe chat --verbose   # show routing + tool calls
```

Slash commands: `/fast`, `/heavy`, `/auto`, `/reset`, `/quit`, `/help`.

Run the routing/tool eval:

```powershell
.venv\Scripts\python.exe scripts\eval_p1.py          # routing only (offline)
.venv\Scripts\python.exe scripts\eval_p1.py --live   # also exercise tools
```

Routing lives in `config.yaml` under `router:`; agent limits under `agent:`.

## Hardware spike scripts (P0, manual)

| Script | What it measures |
|---|---|
| `scripts/spike_stt.py` | 5 s mic recording → Faster-Whisper transcript + timing (target < 1.5 s) |
| `scripts/spike_tts.py` | Kokoro synthesis + playback, time-to-first-audio (target < 0.8 s) |
| `scripts/spike_llm.py` | Fast/heavy LLM time-to-first-token (fast target < 1.0 s) |
| `scripts/spike_wake_word.py` | OpenWakeWord detections / false positives over 5 min |

## Configuration

- `config.yaml` — non-secret settings (models, devices, paths, flags).
- `.env` — secrets only. Never committed.
- Missing or malformed config produces a clear `ConfigError` at startup.

## Development

- `pre-commit install` once per clone; hooks run ruff and hygiene checks.
- Tests: `tests/unit` (CI), `tests/integration`, `tests/manual` (hardware).
- Logs: JSONL to `~/.architect/logs/` with secret redaction.
