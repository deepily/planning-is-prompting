# Version history: workflow/branch-pr-and-merge.md

Moved out of `workflow/branch-pr-and-merge.md` (lines 1186-1206 at `d73f36b`) without change. Newest entry first; add new entries at the top of the list below.

---

## Version History
**v1.10** (2027.01.01, kernel port AP7) - **A kernel persona makes no branch.** Step 10 points it to `worktree-lifecycle.md` §3; the steps for Claude Code seats and people are unchanged.

**v1.9** (2026.12.08, Sam, store row `bff9ae82`) - **Three leftover lines now say the merged branch is kept.** The Step 8.5 checklist item, the Step 11 notify abstract and the Step 11 final display still said it was deleted, against Step 8 (v1.7). `workflow/scripts/test_merged_branch_is_kept.py` fails if that wording returns.

**v1.8** (2026.11.30, María, Rick's ruling relayed by Mr. Radio, 11:20 EST) - **Tag and release right after the merge, in order, never the next day.** Step 9 gains a timing rule. It runs straight after Step 7, and the session does not end or move on while a merged version has no tag. The missing-releases check runs first, so older untagged merges are tagged before newer ones. The confirmation ask stays the gate. Step 6 points to the rule, and Step 9's checklist gains two lines. Prompted by v0.2.4, which merged on 29 Nov 20:55 UTC and was still untagged the next morning.

**v1.7** (2026.11.29, María, Rick's direct ruling by voice) - **Merged branches are never deleted, and nobody asks.** Step 8 is now "Keep the Merged Branch": no deletion question, no local or remote delete, and a remote copy removed by GitHub's auto-delete is pushed back. Step 8.5 no longer deletes the merged `wip` branch after a squash merge; it still retires branches forked from it, under Rick's ruling of 2026-10-02. Rick: "I don't delete branches because I want a historical snapshot. I want to be able to go back and review changes. So no, I do not delete them. Do not ask ever."

**v1.6** (2026.11.06, Clayton, store row `a29f9ccb`) - **Squash commit takes the PR title and description.** New Step 5.5 reads `squash_merge_commit_title` / `squash_merge_commit_message` and, if they are not `PR_TITLE` / `PR_BODY`, prints the one-line PATCH for the operator (the session never runs it). The REST squash line in "Older gh Builds" passes `commit_title` and `commit_message`. Step 3 says the PR description becomes the commit message, so keep it short. Motivated by an 82 KB squash message on a 50-line PR.

**v1.5** (2026.11.04, Maya, store row `27046141`) - **Step 9 is now "Version Tag and Release Package".** It runs on every run and is offered, never skipped: one `ask_yes_no` offers tag + GitHub release with a notes preview, `gh release create --target <merge sha> --notes-file` on yes, tag only on no. Notes come from the README via the new `workflow/scripts/release_notes.py`. Adds a missing-releases check and a note that `gh` 2.4 needs REST calls for `pr edit` and `pr merge`. Rick's ruling, 2026-11-04. A refused `gh release create` (auto mode) or branch creation (branch lock) now has a fallback: scratchpad script, user runs it, verify.

**v+** (2026.10.14, Maya, entry policy, parent row `8b32de78`) - The marker check notes the marker is written in backticks and names `workflow/entry-writing-rules.md`.


**v1.4** (2026.10.09, Sam) - **Pruning pilot, shortlist rows 1-3 (store row `681745a9`).** Step 0 (the optional step checklist) and the 27 `TaskUpdate` lines and boxes that belonged to it are removed; the v1.3 entry below is the record of why they were optional. Three probes that Steps 1, 3 and 5 repeated now point at their first occurrence, and Step 11's final display points at Step 10.

**v1.3** (2026.10.02, María) - **Step 0's checklist is optional.** A step checklist is scratch, not owed work (Rick, row `efa0a4cf`); the "MUST create task tracking list" mandate is removed.

**v1.2** (2026.10.02, María) - **Step 8.5 added: retire the old line after a squash merge.** A squash merge breaks ancestry, so the merged `wip` branch and every branch forked from it read as unmerged forever and nothing removed them. The new step checks each by content (`git diff --quiet`, `git cherry`), deletes what holds no work of its own, and archives the rest to `refs/archive/<day>/` with a store row and 14-day retention. Part of the worktree and branch cleanup, lupin row `aec2319f`.

**v1.1** (2026.06.16, María) - **Commit gate removed (D1 guided-walkthrough ruling).** Committing outstanding work is now standing manager/session authority once green AND reviewed — only push / PR / merge-to-main / tag remain user gates. The two "commit before PR" blocking gates now **commit autonomously + post a receipt** (prompting the user only when the changes are ambiguous/unexpected — not on the session's Step 3.5 touched-files list). Conversation-mode gate list updated to match. Test gates, PR-description approval, push, merge confirmation, and tag prompt are unchanged.

**v1.0** (2026.02.04) - Initial workflow
- 12-step branch completion process
- Documentation surface check (README validation against history.md, TODO.md, bug-fix-queue.md)
- Branch state audit with uncommitted changes handling
- Test suite verification (smoke + unit required, integration optional)
- PR description auto-generation from git log and history.md
- GitHub CLI integration for PR creation
- Post-merge sync and branch cleanup
- Release tagging with version extraction from branch name
- Next development branch creation with version increment
- Full notification integration via cosa-voice MCP tools
