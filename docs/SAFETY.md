# Safety & Permission Model (drafted now, fully implemented in Phase 3 P3-T1)

This document is the authoritative description of the permission layer. Phase 0
records the principles; P3-T1 implements and extends it. Gate 3 requires human
approval of this model.

## Principles

1. **Default deny.** A tool without an explicit risk level cannot run.
2. **Least privilege.** File tools are sandboxed to `paths.allowed_paths`;
   app launch restricted to `allowlist`; no delete operations in MVP.
3. **Everything audited.** Every tool call (name, args, result, approver)
   appends a line to `~/.architect/audit.jsonl`.
4. **Untrusted content is quarantined.** File/note/web text enters the model
   as delimited data; tool calls originating in such turns cannot be
   `dangerous` (P3-T2).

## Risk levels

| Level | Behavior |
|---|---|
| `safe` | Runs immediately, auto-logged |
| `confirm` | Requires typed/spoken "yes"; 15 s timeout defaults to deny |
| `dangerous` | Disabled unless a config flag enables it AND confirmation given |

## Planned implementation notes (P3)

- Path sandbox: resolve symlinks and `..` before checking against allowed paths.
- Non-allowlisted apps are blocked with a clear error, never guessed.
- Confirmation flow identical in text and voice modes.
