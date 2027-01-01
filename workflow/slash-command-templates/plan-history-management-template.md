---
name: plan-history-management
description: Check the history file's size and archive old entries. Use when the history file is near its token limit, or before adding a large entry.
---

# History management

- Project prefix: `{{SHORT_PROJECT_PREFIX}}`
- Project root: `{{WORKING_DIRECTORY}}`
- History file: `{{HISTORY_FILE}}`

Read `WORKFLOW.md`, beside this file, in full, then do every step it gives, in order. Where this page and it differ, it governs.

Modes: `check` (default), `archive`, `analyze`, `dry-run`. Given a drafted entry that is not yet written, count it before applying the thresholds.
