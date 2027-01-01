# Version history: workflow/worktree-lifecycle.md

Moved out of `workflow/worktree-lifecycle.md` (lines 161-165 at `d73f36b`) without change. Newest entry first; add new entries at the top of the list below.

---

*Version 1.3 (2027-01-01) — §3: a kernel persona (`LUPIN_PERSONA_ID` set) makes and moves no local branch and publishes with a push of `HEAD` to the remote branch, only on the user's own word, which its manager asks for and passes on (kernel port, AP7).*

*Version 1.2 (2026-10-10) — §4 and §6: pruning pass 6. Cut three refusal rows the `drain_then_remove` docstring lists (the two it does not list stay), the skipped-before-the-drain line, two disposable-file bullets the `ARTIFACT_*` constants carry, and the census finding table and exit-code line the script's docstring carries. No rule changed.*

*Version 1.1 (2026-09-29) — §3 and §7: the PreToolUse guard landed (lupin `7267f7ea1`, row `3a592920`), so the four routes around the hook are now denied before a command runs.*

*Version 1.0 (2026-09-29) — first write-up. Describes the branch guard (row `0a9b1d68`), the janitor's artifact allowlist, straggler tickets and merged-branch sweep (row `747199ef`), and the Monday census with its unledgered-branch check.*
