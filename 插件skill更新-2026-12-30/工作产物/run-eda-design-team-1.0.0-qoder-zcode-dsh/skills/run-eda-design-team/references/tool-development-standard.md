# Tool Development Standard

## Mandatory Rules

1. Do not execute design or generation side effects at import time.
2. Do not hardcode machine paths, project UUIDs, circuit values, or release dates.
3. Separate check mode from build mode; build mode refuses overwrite by default.
4. Confine source paths to authorized roots.
5. Write through unique temporary files and atomic replacement.
6. Validate ZIP member count, expanded size, compression ratio, duplicates, paths, and symlinks.
7. Whitelist external identifiers such as SQLite table names.
8. Print concise LLM-friendly summaries; write detailed logs to files.
9. Test success, invalid input, hash mismatch, path escape, and overwrite refusal.
10. Regenerate evidence after tool version changes; never reuse stale summaries.

## Tool Contract Fields

`name`, `version`, `purpose`, `inputs`, `outputs`, `readOnlyDefault`, `mutations`, `allowedRoots`, `hashBindings`, `atomicWritePolicy`, `exitCodes`, `tests`, `limitations`.

## Classification

- Core: generic, tested, safe default.
- Optional: explicit opt-in, domain-specific, or dependency-heavy.
- Reference-only: high-risk, project-coupled, or maintenance-specific; do not execute by default.
