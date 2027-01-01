---
name: plan-memento
description: Save or reload the session's state around a context clear or re-spin. Use when told to prepare for re-spin, to make a memento, or to rehydrate from one.
---

# Memento

- Project prefix: `{{SHORT_PROJECT_PREFIX}}`
- Project root: `{{WORKING_DIRECTORY}}`

Read `WORKFLOW.md`, beside this file, in full, then do every step it gives, in order. Where this page and it differ, it governs.

Modes: `write` (default), `load`, `check`. Never write or edit a memento file by hand: `memento_io.py`, as the workflow runs it, does every write.
