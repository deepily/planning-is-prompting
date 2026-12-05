# Code-Health and Reuse Onboarding

**Purpose**: bring one more repository under the code-health and reuse system, so that a new function or class is searched for before it is written, the plan records what the search found, and a merge without that record is refused.

**When to use**: a repository is about to get builders who should reuse code instead of rewriting it. Two cases, one procedure:

- **A new repository**, with little or no code yet.
- **An established repository** with a long commit history. It needs a start commit for the gates and, usually, a docstring burn-down first.

**Key activities**: register the repository and its settings · build its index · teach its builders to search first · switch on the reuse gate and the documentation gate · schedule the daily duplicate check.

**Built from**: lupin-mobile, the second repository onboarded (Lupin commits `34c4c0ade`, `7488550ac`, `a1349a811`, `c4b38a1c8`, and the onboarder `src/lupin_mcp/code_health_onboard.py`); and the Lupin kernel (`unified-headless-wrapper`), the third, planned in Lupin's `io/tmp/2026.12.05-uhw-reuse-onboarding-plan.md` under Lupin row `b6f06600`. Steps the kernel run has not yet confirmed are marked **(kernel run pending)**.

---

## Words used here

| Word | Means |
|---|---|
| Lupin checkout | `[LUPIN_ROOT]`, the Lupin main checkout that hosts the tooling. Every Lupin path below is relative to it |
| Target repo | `[PROJECT]`, the repository being onboarded. Its registered name must equal its checkout's directory name |
| Index | Lupin's table of every function and class in a repository, each with a one-line purpose and an embedding vector |
| Purpose line | That one-line description, written by a model when the index is built |
| Reuse search | The tools `check_exists`, `fetch_similar` and `record_search`. Each answer carries a receipt id |
| Outcome line | A `REUSE-OUTCOME` line in a plan or review saying whether a new definition was reused, extended or written new, citing a receipt. Format: `workflow/plan-review.md` §4 |
| Reuse gate | Lupin's `src/lupin_mcp/reuse_merge_gate.py`. It refuses a change whose new definitions lack outcome lines with valid receipts |
| Documentation gate | Lupin's docstring and markdown linter (`src/cosa/repo/doc_lint/`), run as the `doclint` gate. The rules are Lupin's `src/docs/docstring-standard.md` |
| Start commit | The commit after which the gates count new definitions. Set with `reuse merge gate since` |
| Daily duplicate check | Lupin's `src/lupin_mcp/duplicate_check_daily.py`. It judges new definitions against the index and files likely duplicates for triage |

---

## Which path

```mermaid
flowchart TD
    A["Repo to onboard"] --> B{"Already has code<br/>written without searching?"}
    B -->|"no: new repo"| N["New path:<br/>skip step 7,<br/>leave the start commit blank"]
    B -->|"yes: established repo"| E["Established path:<br/>run step 7,<br/>pick a start commit in step 9"]
    N --> S["Steps 1 to 10 in order"]
    E --> S
```

| Step | New repo | Established repo |
|---|---|---|
| 7. Docstring burn-down | Skip. Nothing to burn down | Run it. The documentation gate blocks only after it reaches zero |
| 9. Start commit | Leave `reuse merge gate since` blank: the gate checks everything since the merge base | Set it, or the gate counts the whole history as new (lupin-mobile: 164 missing outcome lines, commit `34c4c0ade`) |
| Everything else | Same | Same |

---

## Step 0: Name the people and the host

Decide, and write into the onboarding's store row:

- **Triage owner** and **accountable manager**: the personas who own and chase the rows the duplicate check files.
- **The host** that runs the tooling: the Lupin dev server, or another Lupin host. The kernel runs on a test VM, because its builder lives there (Rick's ruling 1, row `b6f06600`).
- **Who pays for model calls**: the purpose lines and the duplicate-check judge call a model. The kernel uses AGY first (ruling 2).
- **Which gates**: `doclint`, `reuse`, or both. The kernel and lupin-mobile both use both.

**Done when**: the row names the owner, the manager, the host, the model account and the gates.

## Step 1: Probe the host, read only

Skip on the Lupin dev server, where lupin-mobile proved each item. On any other host, answer each question below with the command output, reading only. The kernel's probe answered all of them in four minutes (Lupin `io/tmp/2026.12.05-uhw-reuse-a1-vm-probe.md`).

| # | Question | How to answer it | What the kernel probe found |
|---|---|---|---|
| 1 | Is there a fleet data root, and does the target repo have data folders in it? | List it; look for `<repo>/reuse-review/` and `<repo>/code-health/` | Root present; `reuse-review` present; no `code-health` folder yet |
| 2 | Does the host's Lupin answer the embeddings endpoint? | `GET /api/embeddings/info` on port 7999 **with** the API key. Without the key it answers 401, which proves nothing | 200, 768 dimensions, `ready` |
| 3 | Can the reuse tools read a Jev key? | Find where the key is exported, then check the reuse tools' own environment, not only your shell's | The key was only in `~/.bashrc`, not in the reuse tools' server settings: a gap to close in step 3 |
| 4 | Does the builder's Claude Code session see the reuse tools? | Its MCP server list; its call log under `<repo>/reuse-review/call-log/` | Yes; every past call answered `NOT_LUPIN_TREE`, meaning only the index is missing |
| 5 | Is the model account for purpose lines and the judge signed in, and with what quota? | The account's own status and usage commands | AGY signed in, quota shown; the account name is not shown |
| 6 | Is the host crontab usable? | `crontab -l`, and is `cron` running | Yes; it already runs Lupin's vector refresh |
| 7 | Does the checkout's directory name equal the registered name, and which servers mount it? | `ls` the checkout; the INI's `external repo <name> path`; the containers' mounts | Names match; the port 7999 server mounts it, port 8000 does not |
| 8 | Do the reuse tools run on the host or in a container? | The MCP server's launch line | On the host, so the call log is a host path |
| 9 | Which account does the host's own `claude` bill? | `~/.claude/settings.json` environment names only | Per-token cloud billing: route model calls elsewhere if the owner wants that |
| 10 | How large is the docstring backlog? (established repo) | Step 7's measurement, on the builder's own checkout at a named commit | 1,135 findings and 67 missing docstrings, growing with each commit |

Read key files by name and list variable names only; never print a secret.

**Done when**: a dated probe report holds the command output for each question, and each "no" has a step that fixes it.

## Step 2: Register the repo and write its settings

Run the onboarder from the Lupin checkout, dry run first:

```bash
python -m lupin_mcp.code_health_onboard [PROJECT] --owner <persona> --manager <persona> \
    --jev-token-limit <tokens> --ceiling <calls> --set "merge gates=doclint,reuse" --dry-run
```

Read the dry run's plan, then run it without `--dry-run`. In order, it writes the INI and splainer keys, copies lupin-mobile's three job-registry rows, adds the compose mounts, makes the host data folders, seeds the Jev ledger and installs the git hooks (the onboarder's module docstring lists all seven). It installs no cron lines.

Settings worth setting by `--set`, learned on lupin-mobile:

| Key `external repo [PROJECT] …` | Set it when | lupin-mobile value |
|---|---|---|
| `index languages` | Detection guesses wrong. Allowed: `py`, `ts`, `dart` | `py,dart` |
| `index source dirs` / `index test dirs` | Code lives outside the usual folders | `lib,tool,src/scripts` / blank |
| `index exclude` | Folder names to skip | build and platform folders |
| `index exclude files` | Files to skip by path pattern. Test modules beside scripts otherwise make the wiki lint ask for pages on them (commit `7488550ac`) | `tool/test_*.py` |
| `markdown scope file` | The repo keeps record pages (TODO, history) whose dates and row ids the documentation gate would refuse (commit `a1349a811`) | `tool/data/markdown_scope.txt` |
| `duplicate check languages` / `same language only` | More than one language | `py,dart` / `true` |
| `reuse merge gate since` | Leave blank here; step 9 sets it | set in step 9 |

**Done when**: the onboarder exits 0 and its final check passes. On exit 1 nothing was written; on exit 2 its output names the step that failed.

## Step 3: Give the servers the data, then recreate them

On the dev server the onboarder already added the mounts. The recreates are a person's commands, which the onboarder prints at the end. Recreate port 8000 only when `python -m cosa.rest.venue_idle --port 8000` exits 0.

On another host the onboarder's compose edit does not apply: it edits only the dev host's `docker-compose.yml`. Add the target repo's `code-health` and `reuse-review` data folders and `LUPIN_REUSE_REVIEW_EXTRA_ROOTS` to that host's compose files by hand, and schedule the recreate with whoever tests against that host. If step 1 found the Jev key only in a shell profile, put it in the reuse tools' own server environment now; otherwise searches after step 6 can answer `KEY_UNREADABLE`. **(kernel run pending: plan step A3)**

**Done when**: the recreated servers show the data folders and the variable.

## Step 4: Check the hooks

The onboarder installs the standard pre-commit and pre-push hooks. A repo that tracks its own hooks folder is left alone: the onboarder prints the chain script (`src/code_health/hooks/pre-commit-chain.sh`) that the repo's own hook must call. Add that call in the target repo, in a commit of its own. lupin-mobile's start commit was the tip where it joined the standard hook set (commit `c4b38a1c8`).

**Done when**: a test commit in the target repo runs the chain, and its output shows the documentation check ran.

## Step 5: Classify the markdown pages, if any are records

Only if the repo has pages that are records rather than references, such as `TODO.md` and `history.md`. Write the scope file named in step 2, giving each such page its class (`exempt`, a record class, `record-lines` or `warn`). The class rules are in Lupin's `src/cosa/repo/doc_lint/markdown_scope.py`.

**Done when**: the documentation check passes on a commit that adds a dated line with a bare row id to `TODO.md`. Without the file, that commit is refused (the probe in commit `a1349a811`: 4 findings, exit 3).

## Step 6: Build the index

Run the vector-refresh job for the repo once by hand, using the command its registry row names. It builds the symbol index, writes a purpose line per definition, then the vectors. Purpose lines cost one model call each; cap the rate with `purpose jobs per hour` (lupin-mobile: 10). Tests are not indexed.

**Done when**: both controls hold.

- `check_exists` on a need that a known definition meets returns that definition (positive control).
- `check_exists` on a nonsense need does not (negative control).

Until this step passes, the tools answer `NOT_LUPIN_TREE` for the repo. That is an onboarding gap, not a code limit (Lupin `src/cosa/repo/symindex/paths.py`, `index_readable`). **(kernel run pending: plan step A5)**

## Step 7: Burn down the docstring backlog (established repo only)

Do this before the documentation gate blocks. Otherwise the first merge is refused for rules the builders were never told about.

1. **Measure, on a named commit of the checkout the builders write in.** Run Lupin's docstring linter over the repo's code, reporting only, and count findings by rule. It needs Lupin's word list, so point it at the Lupin checkout (`run_linter( …, words_root=[LUPIN_ROOT] )`); without it the linter stops with `FileNotFoundError`. **The linter cannot see a missing docstring**, so count those separately with Python's `ast`. The kernel's builder checkout measured 1,135 findings in 67 of 70 files and 67 missing docstrings at `8d9aea8`, up from 1,051 a few days earlier: an active build grows the backlog, so freeze the list on that commit (Lupin `io/tmp/2026.12.05-uhw-reuse-a1-vm-probe.md`).
2. **Rule once on citations.** If the repo's code cites its own decisions by number (D27 and so on), the `bare-ref` rule refuses them. The repo's planning owner rules once on a citation form before rewrites start.
3. **Fix the mechanical rules** (`iso-date`, `dated-banner`, `tic`, `caps`), checking each edit changes docstrings only.
4. **Rewrite the rest** (`summary-length`, `sentence-length`, `bare-ref`, missing docstrings), file by file, on files the builders are not touching this stage.

**Done when**: the linter reports zero findings over the gated code at a named commit. That commit is the natural start commit for step 9. **(kernel run pending: plan steps B1 to B4)**

## Step 8: Make the builders search first

Change the repo's own build instructions (its `CLAUDE.md`, plan template and builder loader) so that:

- before a plan step writes a new definition, the author runs the plan-time check in `workflow/plan-review.md` §4 and writes an outcome line with a real receipt and search id;
- `unindexed` and hand-marked "unsearched" lines are no longer accepted for code inside the index;
- every new or changed docstring follows Lupin's docstring standard;
- the reviewer runs the reuse-reviewer skill at review time.

This changes how the builders work, so it lands before the gates block in step 9.

**Done when**: the next plan written in the repo carries outcome lines whose receipts the reuse gate accepts. **(kernel run pending: plan step A7)**

## Step 9: Switch the gates on

Set the start commit:

| Path | `reuse merge gate since` |
|---|---|
| New repo | Blank: checks everything since the merge base |
| Established repo | The first commit after which every new definition was searched: the commit where step 8 landed, or step 7's zero-findings commit, whichever is later. lupin-mobile used the tip where the app joined the standard hook set (`464287f`, commit `c4b38a1c8`) |

`reuse shortlist since` is optional. When set, a searched line added after that commit must name a candidate from its receipt's shortlist (commit `34c4c0ade`).

The gates run through Lupin's per-repo gate job (`src/cosa/agents/test_suite/repo_gates.py`, `run_gate`) on port 8000. The reuse gate runs only on the host, because it reads the call log under the fleet data root, which a container does not mount (`HOST_ONLY_SUITES` in `src/cosa/agents/test_suite/job.py`).

**Done when**: for each gate, one known-bad change range is refused and one good range passes. **(kernel run pending: plan step C1)**

## Step 10: Schedule the daily jobs

A person, never a seat, installs the cron lines, with the command the onboarder printed (`lupin_mcp.cron_generate --install`). This turns on the three rows step 2 copied: the duplicate check, the wiki librarian and the vector refresh. Each has a switch, `cron job <job>-[PROJECT] enabled`.

**Done when**: the first duplicate-check run files rows, or files none and says why. Its rows land on the host's own task store, owned by step 0's triage owner. **(kernel run pending: plan step C2)**

---

## The plan-time reuse check outside Lupin

This answers the three questions in planning-is-prompting row `a38bc952`, from what is true on Lupin `a7ec9de23` (5 Dec 2026).

| Question | Answer now | Receipt |
|---|---|---|
| Do the reuse tools answer for other repositories? | **Yes**, for any repository that is registered and has a built index. Lupin itself is always readable | Lupin `src/cosa/repo/symindex/paths.py`, `index_readable`; every `NOT_LUPIN_TREE` site calls it, e.g. `src/lupin_mcp/reuse_search.py` |
| Is a repository-neutral outcome checker needed? | **No new one.** The reuse gate already runs per repository: it reads the target repo's own call log, finds receipts logged in sibling registered repos, and is run for any repo by `repo_gates.run_reuse` | Lupin `src/lupin_mcp/reuse_merge_gate.py`, `sibling_data_dirs`; commit `34c4c0ade` |
| What does the requirement mean where neither exists? | A repo that is not onboarded keeps the no-tool fallback in `workflow/plan-review.md` §4: grep, read what grep finds, and write `unindexed` in both id slots for its reviewer to challenge. Onboarding with this module is how a repo leaves the fallback | `workflow/plan-review.md` §4; `src/rnd/2026.10.01-cascade-reuse-check-via-code-index.md` §8.4 |

---

## What each step leaves behind

| Step | Result you can point at |
|---|---|
| 0 | Store row naming owner, manager, host, model account, gates |
| 1 | Dated probe report |
| 2 | Onboarder exit 0 and its final check |
| 3 | Recreated servers showing the data folders |
| 4 | A test commit whose output shows the chain ran |
| 5 | A record-page commit the documentation check passes |
| 6 | Positive and negative `check_exists` controls |
| 7 | Linter report at zero, with its commit |
| 8 | A plan whose outcome lines the gate accepts |
| 9 | One refused and one passed range per gate |
| 10 | The first duplicate-check run's result |

## Cross-references

- `workflow/plan-review.md` §4: the plan-time reuse check and the outcome line
- `workflow/plan-authoring-cascaded.md`, `workflow/swe-team-roles.md`: where builders carry the check
- `src/rnd/2026.10.01-cascade-reuse-check-via-code-index.md`: design and Rick's rulings

Version history: `docs/version-history/code-health-onboarding.md`
