# Branch PR and Merge Workflow

**Purpose**: Complete feature branches, create pull requests, and transition to the next development branch with proper documentation and tagging.

**When to Use**: At the end of a feature branch lifecycle when ready to:
- Create a pull request for review
- Merge changes into main
- Tag a release version
- Start a new development branch

**Entry Point**: `/plan-branch-pr-and-merge`

> **⚠️ Conversation Mode Awareness**: this workflow has multiple destructive-or-shared-state gates (PR description approval, **push approval**, merge confirmation, post-merge tag prompt). **Committing outstanding work is NOT a gate** — it's standing manager/session authority once the quality gate (green AND reviewed) is met; only push / PR / merge-to-main / tag remain user gates (Rick, 2026-06-16, D1 ruling). When `conversation_mode_active=true` (check via `get_session_info()`), each gate is a voice gate.
>
> **Mandates in conversation mode**:
> - All blocking calls MUST use `priority="high"`. Destructive operations (force-push) require **explicit voice confirmation** — never silent default.
> - Consider grouping push + merge confirmation as one `ask_multiple_choice()` to reduce voice round-trips.
> - **Brevity mandate**: speak the **PR title** aloud; full PR body, diff stats, and file list stay in the terminal reply and the `abstract` parameter. Don't read the changelog or commit list aloud.
> - Receipt-acknowledge each user prompt before further tool work.
>
> **Brevity mandate (universal)**: spoken responses are conversational prose, NOT verbatim copies of the markdown terminal reply. Strip markdown structure, file paths, line numbers; cap at ~30 seconds of speech.
>
> **Full spec**: `workflow/cosa-voice-integration.md` §Conversation Mode → "TTS Response Brevity Mandate".

---

## Overview

This workflow handles the full lifecycle of completing a feature branch:

1. **Pre-PR Verification**: Documentation surface check, branch state audit, test verification
2. **PR Creation**: Generate description, create PR via GitHub CLI
3. **Post-Merge Transition**: Sync local, keep the merged branch (never deleted), tag release, create next branch

---

## Execution Metadata

| Field | Value |
|-------|-------|
| **Protocol** | Step-by-step execution |
| **Notification frequency** | After each major step |
| **Estimated duration** | 5-15 minutes (depending on review wait time) |
| **Context clear safe** | Partially (can resume from any step) |
| **Parallel session safe** | Yes (uses v2.0 manifest) |

---

## Preliminary: Send Start Notification

**Purpose**: Immediate user awareness that branch completion workflow is executing

**Timing**: Execute as the first action of the workflow, before Step 0.25

```python
notify( "Starting branch PR and merge workflow...", notification_type="progress", priority="low" )
```

---

## Step 0.25: Session Documentation Check

**Purpose**: Verify that the current session's work has been documented and committed before creating a PR. Prevents creating PRs with undocumented or uncommitted work.

### Process

1. **Check for uncommitted changes**:
   ```bash
   git status --porcelain
   ```

2. **Check history.md for today's entry**:
   ```bash
   # Get today's date in expected format
   today=$(date +%Y.%m.%d)
   grep -c "$today" history.md
   ```

3. **Check for session manifest** (parallel session safety):
   ```bash
   ls .claude-session.md 2>/dev/null
   ```

### Display

```
══════════════════════════════════════════════════════════
Session Documentation Check
══════════════════════════════════════════════════════════
Uncommitted changes: [Yes - N files / None ✓]
History entry for today: [Yes ✓ / No ✗]
Session manifest: [Active / Not found]
══════════════════════════════════════════════════════════
```

### Blocking Conditions

**If uncommitted changes AND no history entry for today**:

```python
ask_multiple_choice(
    questions=[{
        "question": "Uncommitted work detected with no history entry for today. Document first?",
        "header": "Undocumented",
        "multiSelect": False,
        "options": [
            {"label": "Run session-end", "description": "Full session-end ritual (history, TODO, commit) - recommended"},
            {"label": "Run checkpoint", "description": "Quick commit without full session-end"},
            {"label": "Skip", "description": "Continue anyway (not recommended)"},
            {"label": "Cancel", "description": "Abort PR workflow"}
        ]
    }],
    priority="high",
    abstract="**Uncommitted files**:\n[list from git status]\n\n**Warning**: Creating a PR without documenting this session's work may result in incomplete release notes."
)
```

**If "Run session-end" selected**:
- Invoke `/plan-session-end` workflow
- After completion, restart this workflow from Step 0.25

**If "Run checkpoint" selected**:
- Invoke `/plan-session-checkpoint` workflow
- After completion, continue to Step 0.5

**If "Skip" selected**:
- Log warning: "Proceeding with undocumented work"
- Continue to Step 0.5

**If "Cancel" selected**:
- Abort workflow

**If uncommitted changes BUT history entry exists for today**:

The commit itself is **not** gated — a history entry already exists, so **commit the outstanding work autonomously** (standing authority, once green AND reviewed) and post a receipt, then proceed. Do **not** ask "may I commit?".

```python
# Stage selectively (Step 3.5 verified list — NEVER git add . / -A), commit, then:
commit_hash = "<git rev-parse --short HEAD>"
notify(
    message="Committed outstanding work before PR: <one-line subject>",
    notification_type="task",
    priority="low",
    abstract="**Commit** `<hash>` — <subject>\n**Files**: [list]\n**Stat**: N files, +X/-Y"
)
```

**Edge case** — if the uncommitted changes look unexpected or unrelated to this session's work (not on the Step 3.5 list), do not auto-commit: surface them and let the user direct (commit / stash / abort).

**If no uncommitted changes**:
- Display: "All changes committed ✓"
- Continue to Step 0.5


**Verification**:
- [ ] Uncommitted changes checked
- [ ] History.md checked for today's entry
- [ ] User prompted if issues found
- [ ] Issues resolved (committed/checkpointed) or user chose to skip

---

## Step 0.5: Documentation Surface Check

**Purpose**: Ensure README.md reflects all major changes, features, and completed work from this branch BEFORE creating the PR. Users should see "What's New" when they visit the repo.

### Process

1. **Read README.md**: Check for "What's New" or "Recent Changes" section

2. **Parse history.md**: Extract major features and accomplishments from sessions since branch creation

3. **Parse TODO.md**: Find recently completed items (marked [x]) that represent new features

4. **Parse bug-fix-queue.md** (if exists): Find completed bugs worth mentioning

5. **Compare**: What's in these docs vs what's mentioned in README?

### Display

```
══════════════════════════════════════════════════════════
Documentation Surface Check
══════════════════════════════════════════════════════════
README "What's New" section: [Yes/No] (last updated: [version])

Scanning source documents for this branch...

From history.md (Sessions N-M):
  ✗ [Feature 1] - NOT in README
  ✗ [Feature 2] - NOT in README
  ✓ [Feature 3] - mentioned

From TODO.md (recent completions):
  ✓ [Item 1] - mentioned
  ✗ [Item 2] - NOT prominently featured

From bug-fix-queue.md:
  [file found/not found]

Summary: [N] major features missing from README
══════════════════════════════════════════════════════════
```

### Blocking Prompt (if features missing)

```python
ask_multiple_choice(
    questions=[{
        "question": f"README is missing {n} major features from this branch. Fix before PR?",
        "header": "README Gap",
        "multiSelect": False,
        "options": [
            {"label": "Update README now", "description": "Generate and apply 'What's New' section (recommended)"},
            {"label": "Show details", "description": "List all missing features before deciding"},
            {"label": "Skip anyway", "description": "Continue without updating (not recommended)"}
        ]
    }],
    priority="high",
    abstract="**Missing from README**:\n- [Feature 1]\n- [Feature 2]\n...\n\n**Recommendation**: Update README before creating PR so users see what's new."
)
```

### If "Update README now" Selected

1. **Generate "What's New" section content** based on missing features:

```markdown
## What's New in v[VERSION]

### Major Features
- **[Feature Name]** (`/command-name`) - Brief description
- **[Feature Name]** - Brief description

### Infrastructure
- **[Infrastructure change]** - Brief description

### Quality of Life
- [Small improvement 1]
- [Small improvement 2]
```

2. **Show preview to user for approval**

3. **Edit README.md** to add/update "What's New" section at top

4. **Commit the README update**:
   ```bash
   git add README.md && git commit -m "Update What's New section for v[VERSION]"
   ```

5. **Continue to Step 1**

### If "Show details" Selected

Display full list of missing features with source and description, then re-prompt.

### If "Skip anyway" Selected

Log decision, send notification, continue to Step 1.


**Verification**:
- [ ] README.md checked for "What's New" section
- [ ] history.md parsed for major features
- [ ] TODO.md parsed for completed items
- [ ] bug-fix-queue.md parsed (if exists)
- [ ] User decision recorded
- [ ] README updated (if selected)

---

## Step 1: Branch State Audit

**Purpose**: Verify branch is ready for PR.

### Process

1. **Get current branch name**:
   ```bash
   git branch --show-current
   ```

2. **Verify not on main/master**:
   ```bash
   git branch --show-current | grep -v "^main$\|^master$"
   ```

3. **Check for uncommitted changes** (same probe as Step 0.25)

4. **Count commits ahead of base**:
   ```bash
   git log main..HEAD --oneline | wc -l
   ```

5. **Get diff statistics**:
   ```bash
   git diff --stat main..HEAD
   ```

6. **Check if branch is pushed**:
   ```bash
   git rev-parse --abbrev-ref @{upstream} 2>/dev/null
   ```

### Display

```
══════════════════════════════════════════════════════════
Branch State Audit
══════════════════════════════════════════════════════════
Branch: [branch-name]
Base: main
Commits ahead: [N]
Files changed: [N]
Lines: +[additions] / -[deletions]
Uncommitted changes: [None ✓ / Yes ✗]
Remote tracking: [Yes/No] (origin/[branch-name])
══════════════════════════════════════════════════════════
```

### Blocking Conditions

**If uncommitted changes exist**:

Committing is standing authority (not a gate). If the changes are this session's own work (on the Step 3.5 verified list), **commit them autonomously** (green AND reviewed) and post a receipt, then continue the audit. Only prompt the user when the changes are **ambiguous** — unexpected/unrelated files, or a genuine commit-vs-stash judgment the user owns:

```python
# Ambiguous-changes branch only:
ask_multiple_choice(
    questions=[{
        "question": "Unexpected uncommitted changes detected. How to proceed?",
        "header": "Changes",
        "multiSelect": False,
        "options": [
            {"label": "Commit them", "description": "These are mine — stage (selectively) and commit"},
            {"label": "Stash", "description": "Stash changes and continue"},
            {"label": "Cancel", "description": "Abort PR workflow"}
        ]
    }],
    priority="high",
    abstract="**Uncommitted files**:\n[list from git status]\n\n**Note**: shown because the changes are not on this session's Step 3.5 touched-files list."
)
```

**If on main/master**:
```python
notify(
    message="Cannot create PR from main/master branch. Please switch to a feature branch.",
    notification_type="alert",
    priority="urgent"
)
```
FAIL and exit.


**Verification**:
- [ ] Branch name retrieved
- [ ] Confirmed not on main/master
- [ ] Uncommitted changes handled (if any)
- [ ] Commit count and diff stats captured
- [ ] Remote tracking status known

---

## Step 1.5: Test Suite Verification

**Purpose**: Ensure all tests pass before creating PR (or validate documentation for doc-only repos).

### Step 1.5a: Detect Test Infrastructure

**First, check if test directories exist:**

```bash
# Check for standard pytest directories
ls src/tests/smoke/ 2>/dev/null
ls src/tests/unit/ 2>/dev/null
ls tests/ 2>/dev/null
```

**Also check for test configuration:**

```bash
# Check for pytest config
ls pyproject.toml pytest.ini setup.cfg 2>/dev/null | head -1
```

### If NO Test Infrastructure Found

**Display detection result:**

```
══════════════════════════════════════════════════════════
Test Suite Verification
══════════════════════════════════════════════════════════
Test directories: Not found
  ✗ src/tests/smoke/ - does not exist
  ✗ src/tests/unit/ - does not exist
  ✗ tests/ - does not exist
Pytest config: Not found

Repository type: Documentation-only (no executable code)
══════════════════════════════════════════════════════════
```

**Prompt user for how to proceed:**

```python
ask_multiple_choice(
    questions=[{
        "question": "No test suite found. How to proceed?",
        "header": "Tests",
        "multiSelect": False,
        "options": [
            {"label": "Skip tests", "description": "Continue without test verification (recommended for doc-only repos)"},
            {"label": "Run doc validation", "description": "Validate markdown structure and cross-references"},
            {"label": "Cancel", "description": "Abort - I'll set up tests first"}
        ]
    }],
    priority="high",  # MANDATORY for blocking tools
    abstract="**Searched locations**:\n- src/tests/smoke/\n- src/tests/unit/\n- tests/\n\n**Recommendation**: For documentation-only repos, skip tests or run doc validation."
)
```

**If "Skip tests" selected:**
- Log decision: "Tests skipped (no test infrastructure)"
- Continue to Step 2

**If "Run doc validation" selected:**
- Execute documentation validation (see below)
- Continue to Step 2 if validation passes

**If "Cancel" selected:**
- Abort workflow

### Documentation Validation (for doc-only repos)

When user selects "Run doc validation", perform these checks:

1. **Verify all workflow files exist:**
   ```bash
   ls workflow/*.md | wc -l
   ```

2. **Check for broken internal links** (markdown cross-references):
   ```bash
   # Find references like "→ workflow/file.md" and verify files exist
   grep -roh "→ workflow/[a-z-]*.md" . | sort -u | while read ref; do
     file=$(echo "$ref" | sed 's/.*→ //')
     [ -f "$file" ] || echo "BROKEN: $ref"
   done
   ```

3. **Validate markdown syntax** (basic check):
   ```bash
   # Check for unclosed code blocks
   grep -l '```' workflow/*.md | while read f; do
     count=$(grep -c '```' "$f")
     [ $((count % 2)) -eq 0 ] || echo "WARN: Unclosed code block in $f"
   done
   ```

**Display validation results:**

```
══════════════════════════════════════════════════════════
Documentation Validation
══════════════════════════════════════════════════════════
Workflow files: 15 found ✓
Cross-references: All valid ✓
Markdown syntax: No issues ✓
══════════════════════════════════════════════════════════
```

### If Test Infrastructure EXISTS

**Run the test suite as normal:**

1. **Run smoke tests** (required - must pass 100%):
   ```bash
   pytest src/tests/smoke/ -v --tb=short
   ```

2. **Run unit tests** (required - must pass 100%):
   ```bash
   pytest src/tests/unit/ -v --tb=short
   ```

3. **Run integration tests** (optional - may require server/external services):
   ```bash
   pytest src/tests/integration/ -v --tb=short
   ```

### Display (when tests exist)

```
══════════════════════════════════════════════════════════
Test Suite Verification
══════════════════════════════════════════════════════════
Smoke Tests:       [N]/[N] passed ✓ (required)
Unit Tests:        [N]/[N] passed ✓ (required)
Integration Tests: [Skipped/Passed/Failed] (optional)
══════════════════════════════════════════════════════════
```

### Blocking Conditions (when tests exist)

**If smoke or unit tests fail**:

```python
ask_multiple_choice(
    questions=[{
        "question": "Tests have failures. Cannot proceed until fixed.",
        "header": "Tests",
        "multiSelect": False,
        "options": [
            {"label": "View failures", "description": "Show me the failing tests"},
            {"label": "Run tests again", "description": "Re-run after fixing"},
            {"label": "Cancel", "description": "Abort PR workflow"}
        ]
    }],
    priority="urgent",
    abstract="**Smoke tests**: [N]/[N]\n**Unit tests**: [N]/[N]\n\nBoth smoke and unit tests must pass 100% before PR."
)
```

**If all required tests pass**:

```python
ask_yes_no(
    question="Smoke and unit tests passed. Run integration tests?",
    default="no",
    timeout_seconds=60,
    priority="high",  # MANDATORY for blocking tools
    abstract="**Smoke tests**: [N]/[N] ✓\n**Unit tests**: [N]/[N] ✓\n\nIntegration tests are optional and may require external services."
)
```

**Response handling** (ternary): `yes` → run integration tests; `no` → continue to PR creation without integration tests; `neither` → re-frame (typical: "which integration suite — db-only, full stack, smoke-integration?"). Re-prompt with `ask_multiple_choice()` over the available suites. Do NOT default to skip. See `workflow/cosa-voice-integration.md` → "Handling Neither".


**Verification**:
- [ ] Test infrastructure detection completed
- [ ] If no tests: user chose skip/doc-validation/cancel
- [ ] If doc validation: all checks passed
- [ ] If tests exist: smoke and unit tests passed
- [ ] Integration tests offered (if applicable)

---

## Step 2: Outstanding Work Review

**Purpose**: Ensure no forgotten work before PR.

### Process

1. **Read TODO.md** for pending items

2. **Check history.md header** for "RESUME HERE" indicators (the marker is written in backticks; see `workflow/entry-writing-rules.md`)

3. **Look for open implementation docs** in src/rnd/

### Display

```
══════════════════════════════════════════════════════════
Outstanding Work Check
══════════════════════════════════════════════════════════
TODO.md pending items: [N]
Active implementation docs: [N]
History status: [Ready ✓ / Resume needed ✗]
══════════════════════════════════════════════════════════
```

### Blocking Prompt (if TODOs exist)

```python
ask_multiple_choice(
    questions=[{
        "question": f"Found {n} pending TODO items. How to proceed?",
        "header": "TODOs",
        "multiSelect": False,
        "options": [
            {"label": "Continue anyway", "description": "TODOs can be handled on main after merge"},
            {"label": "Review TODOs", "description": "Show me the list before deciding"},
            {"label": "Cancel", "description": "I'll clean up TODOs first"}
        ]
    }],
    priority="high",  # MANDATORY for blocking tools
    abstract="**Pending items**:\n- [ ] Item 1\n- [ ] Item 2\n..."
)
```


**Verification**:
- [ ] TODO.md checked
- [ ] history.md status verified
- [ ] Implementation docs checked
- [ ] User decision recorded (if TODOs exist)

---

## Step 3: PR Description Generation

**Purpose**: Auto-generate comprehensive PR description.

### Data Sources

1. **Git log**: Extract commit messages for features list
   ```bash
   git log main..HEAD --oneline
   ```

2. **history.md**: Parse session entries for accomplishments

3. **git diff --stat**: Get change statistics (same probe as Step 1)

4. **Branch name**: Extract version/purpose from naming convention

### PR Template

**The PR description becomes the squash commit message** (once the repo's squash setting reads `PR_BODY`, Step 5.5), so keep it short and readable: a summary and a few bullets, not a full changelog.

```markdown
## Summary
[Auto-generated from branch name and history.md status]

## Features/Changes
[Generated from git log and history.md session entries]

- **[Feature 1]**: Brief description
- **[Feature 2]**: Brief description
- **[Bug Fix]**: Brief description

## Statistics
- **Commits**: [count]
- **Files Changed**: [count]
- **Lines**: +[additions] / -[deletions]
- **Sessions**: [range from history.md]

## Test Plan
- [ ] Smoke tests pass
- [ ] Unit tests pass
- [ ] [Project-specific items]

---
🤖 Generated with [Claude Code](https://claude.ai/code)
```

### User Interaction

```python
ask_multiple_choice(
    questions=[{
        "question": "PR description generated. How to proceed?",
        "header": "Description",
        "multiSelect": False,
        "options": [
            {"label": "Use as-is", "description": "Create PR with generated description"},
            {"label": "Edit first", "description": "Let me modify the description"},
            {"label": "Preview", "description": "Show me the full description"}
        ]
    }],
    priority="high",  # MANDATORY for blocking tools
    abstract="**Title**: [generated title]\n**Summary**: [first 100 chars]...\n**Changes**: [N] items listed"
)
```

**If "Edit first"**: Use `converse()` to get user modifications.

**If "Preview"**: Display full description, then re-prompt.


**Verification**:
- [ ] Git log parsed
- [ ] history.md parsed
- [ ] Statistics calculated
- [ ] PR description generated
- [ ] User approval obtained

---

## Step 4: Create Pull Request

**Purpose**: Create PR using GitHub CLI.

### Command

```bash
gh pr create \
  --title "[title]" \
  --body "$(cat <<'EOF'
[generated body]
EOF
)" \
  --base main
```

### Error Handling

**Branch not pushed**:
- Offer to push first (see Step 5)
- Then retry PR creation

**PR already exists**:
```python
notify(
    message="PR already exists for this branch",
    notification_type="alert",
    priority="medium",
    abstract="**Existing PR**: [URL]\n\nYou can update it or continue with the existing one."
)
```
Display existing PR URL and skip to Step 6.

**No remote configured**:
```python
notify(
    message="No remote repository configured. Cannot create PR.",
    notification_type="alert",
    priority="urgent"
)
```
FAIL with instructions.

### Success Output

```
══════════════════════════════════════════════════════════
Pull Request Created
══════════════════════════════════════════════════════════
PR #[N]: [Title]
URL: [GitHub URL]
Status: Open
Base: main ← [branch-name]
══════════════════════════════════════════════════════════
```


**Verification**:
- [ ] PR creation attempted
- [ ] PR created successfully (or existing PR found)
- [ ] PR URL captured

---

## Step 5: Push Branch (If Needed)

**Purpose**: Ensure branch is pushed to remote before PR creation.

### Check

Same probe as Step 1 (`git rev-parse --abbrev-ref @{upstream}`).

### If Not Pushed

```bash
git push -u origin [branch-name]
```

### Display

```
══════════════════════════════════════════════════════════
Branch Push Status
══════════════════════════════════════════════════════════
Branch: [branch-name]
Remote: origin
Status: [Pushed ✓ / Not pushed]
Action: [Pushed now / Already tracked]
══════════════════════════════════════════════════════════
```


**Verification**:
- [ ] Remote tracking checked
- [ ] Branch pushed (if needed)

---

## Step 5.5: Check the Squash Commit Setting

**Purpose**: Make a squash merge use the PR title and description as its commit message. GitHub's default pastes in every commit message from the branch, which can produce a commit message of a thousand lines.

### Check (read-only)

```bash
gh api repos/[OWNER]/[REPO] --jq '.squash_merge_commit_title, .squash_merge_commit_message'
```

- **Reads `PR_TITLE` then `PR_BODY`**: nothing to do; continue to Step 6.
- **Anything else** (for example `COMMIT_OR_PR_TITLE` / `COMMIT_MESSAGES`): the session does **not** change it. It is a shared GitHub setting, so print this one line for the operator to run, then continue:

```bash
gh api -X PATCH repos/[OWNER]/[REPO] -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=PR_BODY
```

If the operator has not run it before the merge, a squash merge from the GitHub page will still paste the branch commit messages; mention that in the Step 6 display.

**Verification**:
- [ ] Both settings read
- [ ] Operator given the PATCH line if either was wrong (never run by the session)

---

## Step 6: Wait for PR Merge

**Purpose**: Wait for user to merge the PR in GitHub (review, approve, merge).

### Display

```
══════════════════════════════════════════════════════════
Waiting for PR Merge
══════════════════════════════════════════════════════════
PR #[N]: [URL]

Please:
1. Review the PR in GitHub
2. Approve and merge when ready
3. Come back here when done

[Waiting for your signal...]
══════════════════════════════════════════════════════════
```

### Blocking Prompt

```python
ask_yes_no(
    question="Has the PR been merged in GitHub?",
    default="no",
    timeout_seconds=600,  # 10 min - user may take time reviewing
    priority="high",  # MANDATORY for blocking tools
    abstract="**PR**: #[N]\n**URL**: [URL]\n\nConfirm when merge is complete."
)
```

- **If YES** (`response.startswith("yes")`, may include `[comment: ...]`): Continue to Step 7, then run Step 9 in the same sitting (see Step 9's timing rule)
- **If NO** (`response.startswith("no")`): Re-prompt or offer to cancel
- **If NEITHER** (`response.startswith("neither")`): **CRITICAL — do NOT proceed to Step 7.** Merge-confirmation is a load-bearing gate. Typical re-frames: "merged with squash vs merge commit?", "merged into main vs another branch?", "still waiting on CI". Read the `[comment: ...]` qualifier, re-prompt with the narrower question, and only continue once a definite yes is received. See `workflow/cosa-voice-integration.md` → "Handling Neither".


**Verification**:
- [ ] User prompted about merge status
- [ ] Merge confirmed

---

## Step 7: Post-Merge Sync

**Purpose**: Sync local repo with merged main.

### Process

1. **Switch to main**:
   ```bash
   git checkout main
   ```

2. **Pull merged changes**:
   ```bash
   git pull origin main
   ```

3. **Verify merge**:
   ```bash
   git log -1 --oneline
   ```

### Display

```
══════════════════════════════════════════════════════════
Post-Merge Sync
══════════════════════════════════════════════════════════
Switched to: main
Pulled: [N] commit(s)
Latest: [hash] [message]
══════════════════════════════════════════════════════════
```


**Verification**:
- [ ] Switched to main
- [ ] Pulled latest changes
- [ ] Merge commit verified

---

## Step 8: Keep the Merged Branch

**Purpose**: Leave the merged branch in place, locally and on the remote, as the historical record of the change.

**The rule (Rick, 2026-11-29)**: "I don't delete branches because I want a historical snapshot. I want to be able to go back and review changes. So no, I do not delete them. Do not ask ever."

- Never delete the merged branch, local or remote, and never ask whether to.
- A merged branch is not cleanup work. Leaving it is the correct end state of this step.

### If the remote copy is already gone

GitHub's "automatically delete head branches" setting removes the remote branch at merge. If `git ls-remote --heads origin [branch-name]` prints nothing, push the local branch back with `git push origin [branch-name]`, and report that the repo has auto-delete switched on, so the user can turn it off.

### Display

```
══════════════════════════════════════════════════════════
Merged Branch Kept
══════════════════════════════════════════════════════════
Local branch: [branch-name] kept
Remote branch: [kept / restored after auto-delete]
══════════════════════════════════════════════════════════
```


**Verification**:
- [ ] Local merged branch still exists
- [ ] Remote merged branch still exists (restored if GitHub auto-deleted it)
- [ ] No deletion question was asked

---

## Step 8.5: Retire the Old Line (after a squash merge)

**Purpose**: After a squash merge, remove the local branches that forked from the merged branch. The merged branch itself is never removed (Step 8, Rick 2026-11-29). Skip this step when the PR was merged with a merge commit.

**Why this step exists**: a squash merge puts the work on `main` as one new commit. The merged branch and everything forked from it are then no longer ancestors of `main`, so `git branch -d` refuses them and every ancestry check reads them as unmerged, forever. Measured 2026-10-02: after one squash merge in lupin, four leftover branches read 2,540 to 2,600 commits ahead while carrying 0 to 3 commits of their own. planning-is-prompting held five merged `wip` branches going back a year, because nothing in this workflow removed them.

**Names used below**: `[old]` is the branch the PR merged. `[base]` is `main` after Step 7.

### Process

1. **Confirm the merged branch landed, by content**:
   ```bash
   git diff --quiet [old] [base] && echo "same tree"
   ```
   "same tree" means `[old]` holds nothing `[base]` lacks. If it does not print, stop: commits reached `[old]` after the PR merged. Report them and ask.

2. **List the branches forked from the old line**:
   ```bash
   git for-each-ref --format='%(refname:short)' --no-merged [base] refs/heads/
   ```
   Drop from the list any branch checked out in a worktree (`git worktree list`); a live seat owns it.

3. **Check each one for work of its own**:
   ```bash
   git cherry [base] [branch] [old]
   ```
   This lists only the commits `[branch]` added beyond `[old]`. A `-` line is already on `[base]` by patch; a `+` line is not.

4. **Act on the result**:

   | Result | Action |
   |---|---|
   | No lines, or only `-` lines | Delete: `git branch -D [branch]` |
   | Any `+` line | Archive, never delete: `git update-ref refs/archive/$(date -u +%F)/[branch] [branch]`, confirm the two shas match, then `git branch -D [branch]`. Open one task-store row for the branch's accountable manager naming the archived ref |

   `[old]` itself is never in this table: it is kept, locally and on the remote (Step 8).

### Rules

- **`-D` is correct here and only here.** `-d` checks ancestry, which a squash merge breaks by design. The content checks in steps 1 and 3 are what make the delete safe; never run `-D` without the check on the line above it.
- **Archived refs live 14 days** (Rick, 2026-10-02). They are outside `refs/heads`, so `git branch` does not show them and the branch guard does not judge them. `workflow/scripts/worktree_hygiene_report.py` counts them and reports any past retention.
- **Restore an archived branch** with `git update-ref refs/heads/[branch] [sha]`.
- **The merged branch is never removed.** Only the branches forked from it are; the merged `wip` branch stays as the record of the change, even though ancestry checks will read it as unmerged after a squash merge.

### Display

```
══════════════════════════════════════════════════════════
Old Line Retired
══════════════════════════════════════════════════════════
Merged branch: [old] — kept (never deleted)
Forked branches: [N] found
  Deleted (no work of their own): [list]
  Archived (work not on [base]): [list] → refs/archive/[day]/
  Skipped (checked out in a worktree): [list]
══════════════════════════════════════════════════════════
```

**Verification**:
- [ ] Step 1 printed "same tree" before any forked branch was retired, and `[old]` is kept
- [ ] Every deleted branch showed no `+` line
- [ ] Every archived ref's sha matches the branch it replaced
- [ ] One store row exists per archived branch
- [ ] `git for-each-ref --no-merged [base] refs/heads/` lists only branches checked out in a worktree

---

## Step 9: Version Tag and Release Package

**Purpose**: Offer a version tag **and** a GitHub release (a release page whose notes come from the README; GitHub attaches source `.zip` and `.tar.gz` downloads automatically). This step runs on **every** run and is offered, never silently skipped.

### Timing: Right After the Merge, in Order

**Tag and release a version right after its PR to main merges, in merge order, never the next day.** Rick's ruling, 30 Nov 2026, 11:20 EST, relayed by Mr. Radio: v0.2.4 merged on 29 Nov and still had no tag the next morning.

- Run this step straight after Step 7, before Steps 8 to 11. The session does not end, re-spin or move to other work while a merged version has no tag.
- Run the **Missing Releases Check** below **first**. If an earlier version merge has no tag, tag that one before this one, so tags appear in the order their merges landed.
- The confirmation ask below is still the gate. Fire it as soon as the merge is confirmed; do not save it for later or put it in a status message. If the user is offline, block the row on them with a chase time instead of moving on (see `workflow/task-store-discipline.md`).
- A PR merged outside this workflow (in the GitHub UI, or by another session) is caught by the same check the next time any session runs this workflow on that repo.

### Extract Version from Branch Name

Parse branch name for version pattern:
- `wip-v0.1.1-2025.10.28-description` → `v0.1.1`
- `feature/v2.0.0-new-feature` → `v2.0.0`

If the branch name carries no version, ask for the tag with `converse()` rather than skipping.

### Build the Notes

```bash
MERGE_SHA=$(git rev-parse HEAD)          # the merge commit on main, after Step 7
python3 [PIP_ROOT]/workflow/scripts/release_notes.py \
    --readme README.md --version [version] \
    --repo-url https://github.com/[OWNER]/[REPO] > [scratchpad]/release-notes.md
```

The script prints the README section headed `## What's New in [version]` (a suffix such as `(released 2026-09-30)` is fine), rewrites relative links to `blob/[version]/` URLs, and exits non-zero when the section is missing. If it fails, say so in the ask and offer tag only; do not invent notes.

### Confirmation

```python
ask_yes_no(
    question="Create tag and release for [version]?",
    default="no",
    timeout_seconds=600,
    priority="high",  # MANDATORY for blocking tools
    abstract="**Tag + release**: [version] on [merge sha]\n(from branch [branch-name])\n\n**Notes preview**:\n[first 20 lines of release-notes.md]"
)
```

### If Yes (`response.startswith("yes")`, may include `[comment: ...]`)

```bash
gh release create [version] --target "$MERGE_SHA" --title "[version]" --notes-file [scratchpad]/release-notes.md
```

This creates the tag on the remote too, so no separate `git tag` or push is needed.

### If the Command Is Refused

A Claude Code session in auto mode can have `gh release create` refused (classifier reason "Create Public Surface"). Do not retry it or look for a way around. Write the exact commands into a script in the session scratchpad, ask the user by direct `ask_yes_no()` to run it in their own terminal, then confirm with `gh release list` that the release exists.

### If No (`response.startswith("no")`)

Offer tag only with a second `ask_yes_no()`; on yes:

```bash
git tag [version] "$MERGE_SHA"
git push origin [version]
```

### If Neither (`response.startswith("neither")`)

**CRITICAL — do NOT tag or release.** Tagging is irreversible on remote (`git push origin --delete tag <name>` works but git tag hygiene is fragile). Typical re-frames: "the extracted version is wrong", "this is a pre-release/RC", "tag locally but don't push", "use a different versioning scheme". Read the `[comment: ...]` qualifier, then re-prompt — usually `converse()` asking the user to type the exact tag string, or `ask_multiple_choice()` over the variant types. See `workflow/cosa-voice-integration.md` → "Handling Neither".

### Missing Releases Check

List version merges on main against published releases, and offer to backfill any version that has none:

```bash
git log main --grep '→ main' --format='%h %s'
gh release list --limit 100
```

For each version merge with no release, offer the same tag + release ask above, with `--target` set to that merge commit and notes built for that version.

### Older `gh` Builds

`gh` 2.4 and similar fail `gh pr edit` and `gh pr merge` on a retired GraphQL field. The REST API works instead:

```bash
gh api -X PATCH repos/[OWNER]/[REPO]/pulls/[N] -F body=@[file]       # edit a PR body
gh api -X PUT   repos/[OWNER]/[REPO]/pulls/[N]/merge -f merge_method=merge   # merge commit
gh api -X PUT   repos/[OWNER]/[REPO]/pulls/[N]/merge -f merge_method=squash \
  -f commit_title="[PR title] (#[N])" -F commit_message=@[PR-body-file]       # squash
```

A scripted squash passes `commit_title` and `commit_message` explicitly, so it cannot fall back to the repo's default of pasting every branch commit message (see Step 5.5).

### Display

```
══════════════════════════════════════════════════════════
Version Tag and Release Package
══════════════════════════════════════════════════════════
Tag: [version]
Commit: [hash] (on main)
Release: [release URL, or "tag only" / "declined"]
══════════════════════════════════════════════════════════
```


**Verification**:
- [ ] Run right after Step 7, in the same sitting as the merge
- [ ] Missing releases check run first; older untagged merges tagged before this one
- [ ] Version extracted from branch name
- [ ] Offer shown with notes preview (never skipped)
- [ ] Tag and release created (if confirmed), or tag only (if offered and confirmed)

---

## Step 10: Create Next Development Branch

**Purpose**: Create and checkout a new branch for continued development.

### Branch Name Generation

Parse old branch name for pattern and generate suggestion:

**Pattern**: `wip-v{version}-{date}-{description}`

**Example**:
- Old: `wip-v0.1.1-2025.10.28-post-release-cleanup`
- New: `wip-v0.1.2-2026.02.04-continued-development`

**Version Increment Logic**:
- Patch version (0.1.1 → 0.1.2) for continued work
- Minor version (0.1.x → 0.2.0) if user requests
- Major version (0.x.x → 1.0.0) if user requests

### User Prompt

```python
ask_multiple_choice(
    questions=[{
        "question": "Create new development branch?",
        "header": "New Branch",
        "multiSelect": False,
        "options": [
            {"label": "Use suggested", "description": f"wip-v[next-version]-[today]-continued-development"},
            {"label": "Custom name", "description": "I'll provide a different name"},
            {"label": "Stay on main", "description": "Don't create a new branch yet"}
        ]
    }],
    timeout_seconds=600,  # 10 min - user may need time to consider branch naming
    priority="high",  # MANDATORY for blocking tools
    abstract="**Old branch**: [old-branch-name]\n**Suggested**: [new-branch-name]"
)
```

### If Creating Branch

**A kernel persona** (`worktree-lifecycle.md` §3, *A kernel persona makes no branch*) does not run the two lines below. It publishes to `[new-branch-name]` as that section says, and stays detached.

```bash
git checkout -b [new-branch-name]
git push -u origin [new-branch-name]
```

**If the command is refused**: the branch lock (`branch_guard.py`) or auto mode can refuse branch creation in a Claude Code session. Do not work around it. Write the exact commands into a script in the session scratchpad, ask the user by direct `ask_yes_no()` to run it in their own terminal, then confirm with `git branch --list [new-branch-name]`.

### Display

```
══════════════════════════════════════════════════════════
New Development Branch
══════════════════════════════════════════════════════════
Branch: [new-branch-name]
Tracking: origin/[new-branch-name]
Ready for: Next session of development
══════════════════════════════════════════════════════════
```


**Verification**:
- [ ] New branch name generated
- [ ] User decision obtained
- [ ] Branch created and pushed (if selected)

---

## Step 11: Completion Notification

**Purpose**: Final notification with complete summary.

```python
notify(
    message="Branch wrap-up complete! Ready for next development cycle.",
    notification_type="task",
    priority="medium",
    abstract="**PR**: #[N] merged to main\n**Tag**: [version] created\n**Old branch**: Kept\n**New branch**: [new-branch-name]\n\nReady to continue development!"
)
```

### Final Display

```
══════════════════════════════════════════════════════════
Branch Wrap-Up Complete
══════════════════════════════════════════════════════════

Summary:
✓ PR #[N] created and merged
✓ Tag [version] pushed
✓ Old branch kept (local + remote)
✓ New branch created: [new-branch-name]

Current state: branch, tracking and readiness as shown in Step 10.

══════════════════════════════════════════════════════════
```


**Verification**:
- [ ] Final notification sent
- [ ] All steps complete
- [ ] User informed of final state

---

## Integration with Other Workflows

### session-end.md

Add optional step after commit (Step 4.6):

```
Step 4.6 (Optional): Branch Completion

If this is the final session on a feature branch, offer:
- "Continue on this branch" (default)
- "Wrap up branch (create PR)" → invokes /plan-branch-pr-and-merge
```

### session-start.md

At session start, detect if on main and prompt:
- "Create new feature branch?"
- "Continue on existing branch?"

---

## Project-Specific Context

**Project**: [Project Name]
**Prefix**: [SHORT_PROJECT_PREFIX]
**Base Branch**: main (or master)
**Branch Naming Pattern**: `wip-v{version}-{date}-{description}`

---

## Version History

Full history: `docs/version-history/branch-pr-and-merge.md`.
