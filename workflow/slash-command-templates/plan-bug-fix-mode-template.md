---
name: plan-bug-fix-mode
description: Run an iterative bug-fixing session with one commit per bug. Use when asked for bug fix mode; takes `start` (default), `continue`, `wrap` or `close`.
---

# Bug fix mode

- Project prefix: `{{SHORT_PROJECT_PREFIX}}`
- Project root: `{{WORKING_DIRECTORY}}`
- History file: `{{HISTORY_FILE}}`
- TODO file: `{{TODO_FILE}}`

Read `WORKFLOW.md`, beside this file, in full, then do every step it gives, in order. Where this page and it differ, it governs.

Run the mode named, or `start`. The queue is `bug-fix-queue.md` in the project root. Stage only the files you touched for the bug.
