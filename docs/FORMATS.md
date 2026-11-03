# File Formats and Conventions (P5-T3)

This document specifies the file structures and conventions used by The Architect for schedules, journals, and briefing data.

---

## 1. Schedule Format: `Today.md`

Location: `~/Schedule/Today.md` (or `~/Schedule/YYYY-MM-DD.md`)

The file is parsed daily by the briefing collector to generate the morning spoken briefing.

### Standard Format

```markdown
# Schedule — 2026-11-04

## Events
- 09:00 - 09:30: Morning standup with infra team
- 11:00 - 12:00: Product design review
- 14:00 - 15:30: Deep work: audio pipeline optimizations
- 17:00 - 17:30: 1-on-1 with Vikram

## Priority Tasks
- [ ] Review PR #42 for scheduler persistence
- [ ] Send invoice for consulting work
- [x] Schedule annual car maintenance

## Focus for Today
Ship Phase 5 background daemon and morning briefing generator.
```

### Parsing Rules & Robustness
1. **Headings:** Headings can use any level (`#`, `##`, `###`).
2. **Events:** Lines matching `HH:MM` or `HH:MM - HH:MM` followed by event description are parsed into calendar events.
3. **Tasks:** Checkbox items (`- [ ] task`, `- [x] done`) are parsed into pending vs completed tasks. Completed tasks are ignored in the briefing.
4. **Resilience:**
   - Missing file $\to$ Soft failure: report 0 schedule events, do not crash.
   - Empty or whitespace-only file $\to$ 0 events, do not crash.
   - Malformed markdown (e.g. unclosed tags, random binary, unexpected syntax) $\to$ Extracts whatever clean text bullets are present; ignores junk.
   - Oversized files ($>50\text{ KB}$) $\to$ Truncated to the first 100 lines to prevent context window explosion.

---

## 2. Journal Format: `YYYY-MM-DD.md`

Location: `~/Journal/YYYY-MM-DD.md`

### Standard Format

```markdown
# Daily Journal — 2026-11-03

## 09:15:22
Started work on Phase 4 memory architecture. Evaluated Letta vs SQLite.

## 14:30:10
Discussed Q4 roadmap with engineering team. Agreed on local-first priorities.

## 20:00:00
Evening reflection: All 28 retrieval evaluation cases passed with 100% top-5 hit rate.
```

Entries are appended atomically with a timestamp heading.

