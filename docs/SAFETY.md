# Safety & Permission Model — The Architect (Phase 3 P3-T1)

This document is the authoritative specification of the permission layer, path sandboxing, confirmation protocol, and audit logging for The Architect.

---

## 1. Core Principles

1. **Default Deny:** Unless an operation is explicitly permitted, it is rejected. Unknown tools, non-allowlisted paths, and non-allowlisted apps are blocked immediately.
2. **Separation of Intent and Execution:** The LLM decides *intent*; deterministic, permission-checked Python code performs *action*. No tool may execute arbitrary shell commands or delete files in this phase.
3. **Everything Audited:** Every tool invocation (name, arguments, risk level, approver, status/result, duration) is appended as a JSON line to `~/.architect/audit.jsonl`.
4. **Fail-Closed Confirmation:** Any action requiring user approval that times out (default 15 seconds) or receives an unrecognized answer defaults to **DENY**.
5. **Untrusted Data Hygiene:** Content read from notes, files, or external sources enters the prompt strictly delimited. Turns ingesting untrusted content cannot invoke `dangerous` tools, and `confirm` tools must always ask.

---

## 2. Tool Risk Levels

Every tool defines a static `risk_level`:

| Level | Behavior | Examples |
|---|---|---|
| `safe` | Auto-runs without prompting the user. Pure queries, read-only status, echo, time. | `get_time`, `echo`, `list_reminders`, `journal_read` |
| `confirm` | Requires explicit user confirmation ("yes" / hotkey / Enter). Actions that mutate state, schedule jobs, or write files. | `write_file`, `journal_append`, `set_reminder`, `cancel_reminder`, `open_app` |
| `dangerous` | **Disabled by default.** Requires `security.dangerous_tools_enabled: true` in `config.yaml` **AND** explicit user confirmation. Ingestion of untrusted content automatically blocks dangerous tools. | Arbitrary shell/code execution (disabled in MVP) |

---

## 3. Path Sandbox

File tools (`read_file`, `write_file`, `list_dir`) may only access directories configured in `paths.allowed_paths`:

```yaml
paths:
  journal_dir: "~/Journal"
  allowed_paths:
    - "~/Journal"
    - "~/Documents/SecondBrain"
    - "~/Schedule"
```

### Path Resolution Rules
1. Every target path is expanded (`~`) and fully resolved (`Path.resolve()`) to eliminate symlinks, junctions, and `..` traversal sequences before evaluation.
2. The resolved target must be a subpath of at least one resolved allowlisted directory (`target.is_relative_to(allowed_root)`).
3. System directories, parent escapes (`../../etc/passwd` or `..\..\Windows`), and symlink escapes outside the allowed roots are blocked with a `PermissionDeniedError`.

---

## 4. Application Launch Allowlist

Only applications explicitly named in `security.allowed_apps` can be opened by the app launcher tool:

```yaml
security:
  allowed_apps:
    - notepad
    - calculator
    - code
    - chrome
```

Any application not matching this list (case-insensitively) is rejected.

---

## 5. Confirmation Protocol

When a tool requires confirmation:
- The system requests approval from the user (prompt in `chat`, spoken question in `voice`).
- A **15-second timeout** is started.
- Acceptable confirmations (case-insensitive): `"yes"`, `"y"`, `"proceed"`, `"confirm"`, `"ok"`, `"sure"`, `"do it"`.
- Denials or any other input: `"no"`, `"n"`, `"cancel"`, `"stop"`, timeout, or empty input.
- **On timeout or denial:** Execution is aborted, an audit entry with `approval: "denied"` is logged, and a polite denial message is returned to the agent.

---

## 6. Audit Log Format

All tool invocations are logged as single-line JSON objects to `~/.architect/audit.jsonl`:

```json
{
  "timestamp": "2026-11-03T22:56:00.123456+00:00",
  "tool": "write_file",
  "args": {"path": "D:/Journal/note.md"},
  "risk_level": "confirm",
  "approval": "user",
  "status": "success",
  "duration_ms": 12.4
}
```

Fields:
- `timestamp`: ISO-8601 timestamp.
- `tool`: Name of the tool.
- `args`: Arguments passed to the tool.
- `risk_level`: `safe` | `confirm` | `dangerous`.
- `approval`: `auto` | `user` | `denied` | `disabled`.
- `status`: `success` | `error` | `denied`.
- `error`: Error message if denied or failed.
- `duration_ms`: Execution time in milliseconds.
