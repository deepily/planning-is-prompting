# Seat Self-Report (canonical workflow)

**Purpose**: Each seat says what it is doing, in its own words, through a fixed answer form. The fleet map overlay shows those answers beside the facts from the records, labelled as self-reported.

**When to use**: Every seat that has the report tool, in any role and any repo: after every task-store write, and whenever asked.

**Key activities**: publish · answer a refresh request · carry on without the tool.

---

## 1. The rule

| When | Do |
|---|---|
| You make any task-store write: create, transition, amend, edit, reassign, correlate, a request or an un-park ask | Publish your report |
| Someone asks for your report (a refresh request arrives as a direct message) | Publish your report, then go back to your work |
| The reminder hook says your report is older than your last task-store write | Publish your report |

- Publish after the write, so the report describes the state you are now in.
- Several writes made back to back need one report, published after the last of them.
- A manager changing your row does not oblige you to publish until you learn of it. The card shows "changed by the manager since this report".
- A report is not a message to anyone. It replaces no `notify()`, no direct message to your manager and no store update.

**Why**: the overlay refreshes by asking only the seats whose report is old. A seat inside one long tool call answers late, and every request costs the seat a turn.

---

## 2. What goes in the report

Publish with `publish_fleet_report`, on the cosa-voice MCP server. `headline` and `work_state` are required.

| Field | Holds |
|---|---|
| `headline` | One plain sentence of at most 15 words: what you are doing now |
| `now` | Summary (required if you give `now`), task row id, when you started, your estimate of the minutes left, your confidence in it (`low`, `medium` or `high`) |
| `just_finished` | What you finished, with row id and time |
| `up_next` | What you will do next, with row id |
| `blocked_on` | What you are waiting for: `item`, `persona` or `user` (the task store's own `blocked_by` kinds), the id, and why |
| `depends_on` | Rows your work depends on, and why |
| `work_state` | `working` · `waiting_on_user` · `waiting_on_peer` · `blocked_on_task` · `idle` |

- Do not type your identity. The server stamps session id, persona, project and the time of the report.
- Write every row id in full (36 characters). A short id does not join to the store.
- `just_finished` and `up_next` take at most 3 entries, `blocked_on` and `depends_on` at most 5.
- The server rejects a report that breaks the form, including an unknown field.
- Write for a person who has not followed your work: name the thing, not its code.
- Give an estimate only if you have one, and say how sure you are.
- When you have no work, publish `idle`. An old report that still says `working` is worse than none.

---

## 3. Keep the report and the records in step

The server compares your report with the records and flags a mismatch on your card. Fix the record or the report, whichever is wrong.

| Flag | What to do |
|---|---|
| Blocked on finished work | The blocker is done, dropped or won't-fix: unblock the row and publish again |
| Working on a closed row | Your `now.row` is closed: name the row you are really on |
| Waiting on you, unrecorded | You report waiting on the operator but nothing records it: fire the ask, block the row on the user, or declare a hold with `awaiting: user:rick` |
| Waiting on you, unreported | A question to the operator is open and your report omits it: publish again |
| Report older than your last task-store write | Publish again |

---

## 4. Seats without the tool

A running seat has no new MCP tool until it restarts, because `/clear` does not reload the MCP server.

- Without the tool, do nothing extra. Do not send your report by another route.
- Your card shows "no report: needs a restart" over the facts alone.
- The reminder hook stays silent for a seat without the tool.
- A seat picks the tool up when it is reaped and respawned, or restarted. A self re-spin is not enough, because it is a `/clear`. Nobody is restarted for this.

**Done when**: your last report is newer than your last task-store write.

---

## Integration points

- `task-store-discipline.md` — the store writes that trigger a report
- `cross-session-communication.md` — the direct message that carries a refresh request
- `manager-context-monitoring.md` — a reap and respawn gives a seat the tool; a self re-spin does not
- The reminder hook lives in the lupin repo under `src/lupin_cli/claude_code/hooks/`
- Design: `src/rnd/2026.11.29-fleet-map-self-reported-overlay.md`

## Version history

Moved to [`docs/version-history/seat-self-report.md`](../docs/version-history/seat-self-report.md).
