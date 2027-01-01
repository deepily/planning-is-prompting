# Version history: workflow/session-end.md

Moved out of `workflow/session-end.md` (lines 1873-1882 at `d73f36b`) without change. Newest entry first; add new entries at the top of the list below.

---

## Version History
**v+** (2027.01.01, kernel port AP7) - Step 8.3: a kernel persona publishes an unreachable commit instead of running the command the report prints.

**v+** (2026.12.11, María, row `19be0bae`, asked for by Rick) - Step 1.5 no longer tells a session to add every new item to TODO.md. Owed work goes to the store, and a Pending line that already has a row is deleted. It now matches `todo-management.md`.

**v+** (2026.11.15, María, Rick approved 15 Nov 00:11 via Cheech; Maya's merge-gate wording audit, lupin `be31e7db1`, row 16) - The quality gate's "green" is defined in the intro and the commit step: green means the unit tier and census guards for the files changed.
**v+** (2026.10.14, Extra 1, row `8188ff76`) - The wrong-entry example keeps its fault in lowercase notes, not capitals, so a copy reads 0 caps findings.

**v+** (2026.10.14, Maya, entry policy re-loop, parent row `8b32de78`) - The cap table writes `RESUME HERE` in backticks (reviewer finding F5).

**v+** (2026.10.14, Maya, entry policy, parent row `8b32de78`) - Names `workflow/entry-writing-rules.md` as the wording rules for every line staged in history.md and TODO.md: the brevity gate, Step 1 requirements and Step 1.5.


- **2026.10.10 (Sam, wider pruning job 2, item B7, beyond the 131 lines Rick approved)**: Step 0.5's "When" line no longer says "After creating TODO list (Step 0)": this file has no Step 0. It now reads "Before updating history (Step 1)". The "Add 'Archive history.md' to TODO list" lines at 296 and 307 are unchanged; they mean TODO.md.
- **2026.10.09 (Sam)**: **Step 4.3's commit template no longer rides the commit line (defect 9, row `1498e58f`, Pocholo's probe of the guard)**: `git commit -m "$(cat <<'EOF' ... EOF)"` ended in an unclosed quote once the guard cut the command at the first newline, so every commit following this document was allowed unreviewed. It is now `git commit -F <message-file> -- <paths>` with the message written first, plus the rules the guard needs (paths exactly as in Touched Files, a manifest section for the review to happen at all).
- **2026.10.09 (Sam)**: **Pruning pilot cuts (row `681745a9`, Rick: "All of it, 122 lines")**: removed the Claude Code attribution footer from the commit-message guidance and the commit template, and the Git Safety Protocol block (15 lines). Trials showed no change in behavior without them.
- **2026.09.23 (María)**: **Step 1.7 Memento Sweep added**, on Rick's keypress rulings on row `5b29a807`: keep each live seat's newest memento in the repo where it runs, summarize only the last two days into today's history entry, then move the rest to the trash with `workflow/scripts/memento_sweep.py` (`gio trash`, never `rm`). First run cleared 1,010 files across three repos and kept 12.
- **2026.06.16 (María)**: **Commit gate removed (D1 guided-walkthrough ruling).** Committing to the working branch is now standing manager/session authority once the quality gate (green AND reviewed) is met — the user is no longer the commit gate (Rick: "I do not want to be the gate for commits and merges"). Step 4 restructured: 4.3 *Commit Autonomously* (no approval menu; self-held green+reviewed precondition) → 4.4 *Post the Commit Receipt* (FYI: hash + one-line summary + files; manifest status→committed) → 4.5 *PUSH Decision* (the one retained user gate; `ask_yes_no`, executed by the session on the user's word, fires only inside the end-ritual; never proactively surfaced mid-session) → 4.6 *Error Handling*. Conversation-mode gate list, the §0 example, and the backup-step condition updated to match. (~120 lines rewritten).
- **2026.01.31 (Session 55)**: **Major upgrade to v2.0 multi-session manifest format**. Step 3.5 now parses current session's section from multi-section manifest, detects conflicts with other active sessions, prompts user for conflict resolution. Step 4.4 updates session status to `committed` with commit hash instead of deleting manifest (preserves tracking for other active sessions). Added conflict detection UI with ask_multiple_choice(). (~180 lines rewritten).
- **2026.01.29 (Session 53)**: Added parallel session safety with `.claude-session.md` manifest (v1.0). Step 3.5 reads manifest file, verifies files against git status, handles missing/empty manifest. Step 4.4 uses selective staging and deletes manifest after successful commit. NEVER use `git add .` or `git add -A`. (~150 lines added, ~30 modified)
- **2026.01.XX**: Prior iterations (no version tracking before this date)
