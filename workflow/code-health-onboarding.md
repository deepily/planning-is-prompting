# Code-Health and Reuse Onboarding

**Purpose**: bring one more repository under the code-health and reuse system, so that a new function or class is searched for before it is written, the plan records what the search found, and a merge without that record is refused.

**When to use**: a repository is about to get builders who should reuse code instead of rewriting it. Two cases, one procedure:

- **A new repository**, with little or no code yet.
- **An established repository** with a long commit history. It needs a start commit for the gates and, usually, a docstring burn-down first.

**Key activities**: register the repository and its settings · build its index · teach its builders to search first · switch on the reuse gate and the documentation gate · schedule the daily duplicate check.

**Built from**: lupin-mobile, the second repository onboarded (Lupin commits `34c4c0ade`, `7488550ac`, `a1349a811`, `c4b38a1c8`, and the onboarder `src/lupin_mcp/code_health_onboard.py`); and the Lupin kernel (`unified-headless-wrapper`), the third, planned in Lupin's `io/tmp/2026.12.05-uhw-reuse-onboarding-plan.md` under Lupin row `b6f06600`. The kernel builder clone (`unified-headless-wrapper-builder`, on a test VM) finished onboarding on 12 Dec 2026. A fourth repository, the trust-gate builder clone (`unified-headless-wrapper-trust-gate-builder`, Lupin row `f61c8ead`), was onboarded on 14 Dec.

**Reading the "Kernel:" and "Trust-gate:" lines**: each cites a commit, a store row or a file. **Unverified** means no record was found when the lines were written (14 Dec 2026), and says what would confirm it. `BUILD.md` means the kernel repo's `src/uhw_kernel/BUILD.md`. The Lupin `io/tmp/` reports cited here are not in git, and the 5 Dec kernel reports were no longer on the dev host on 14 Dec. "The five answers" means Lupin `io/tmp/2026.12.17-onboarding-guide-five-answers.md`, a check of this guide's open points on 17 Dec.

Lupin keeps its own short how-to for the onboarder, `src/docs/code-health-onboarding.md`, including a mounts table for a second host.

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
- **Who pays for model calls**: the purpose lines and the duplicate-check judge call a model. The kernel uses AGY first (ruling 2). **Confirm whose account a transport bills before choosing it**: the same transport can bill different people on different hosts. Worked example: on the Lupin dev host, do not pick `model transport = agy`, because AGY there bills Rick's personal account (his ruling of 5 Dec 2026).
- **Which gates**: `doclint`, `reuse`, or both. The kernel and lupin-mobile both use both.

**A second clone of an onboarded repository** also needs a decision: its own registration, or a shared one. The trust-gate clone got its own, because it has its own package and checkout, so its index and spend ledger stay separate. Its blank settings copied the kernel clone's values (Rick's rulings, 14 Dec, row `f61c8ead`).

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

Run the onboarder from Lupin's **main checkout**, never a worktree or a fresh clone: the key files are not there, so the voice check fails.

**Decide `reuse merge gate since` before you list the `reuse` gate.** With `reuse` listed and no start commit, the first gate run reports existing code as new (644 lines in the rehearsal, 7 Dec 2026).

| Case | `<gates>` below |
|---|---|
| New repo | `doclint,reuse`, start commit blank |
| Established repo, start commit already decided | `doclint,reuse`, and add `--set "reuse merge gate since=<sha>"` |
| Established repo, not yet decided | `doclint`. Add `reuse` in step 9, with the start commit |

Run it with a Python that imports `requests`. On the test VM, Lupin's `.venv` and the system Python both failed the import, and `~/.venv-lupin-mcp/bin/python` worked (row `f61c8ead`).

Dry run first:

```bash
python -m lupin_mcp.code_health_onboard [PROJECT] --owner <persona> --manager <persona> \
    --jev-token-limit <tokens> --ceiling <calls> --set "merge gates=<gates>" --dry-run
```

Read the dry run's plan and **every `note:` line it prints**, then run it without `--dry-run`. The notes say what the index will read, and warn about module names that start with `src.`, a wiki with no capability page and a reuse gate with no start commit. In order, it writes the INI and splainer keys, copies lupin-mobile's three job-registry rows, adds the compose mounts, makes the host data folders, seeds the Jev ledger and installs the git hooks (the onboarder's module docstring lists all seven). It installs no cron lines.

Settings worth setting by `--set`, learned on lupin-mobile:

| Key `external repo [PROJECT] …` | Set it when | lupin-mobile value |
|---|---|---|
| `index languages` | Detection guesses wrong. Allowed: `py`, `ts`, `dart` | `py,dart` |
| `index source dirs` / `index test dirs` | Code lives outside the usual folders | `lib,tool,src/scripts` / blank |
| `index exclude` | Folder names to skip | build and platform folders |
| `index exclude files` | Files to skip by path pattern. Test modules beside scripts otherwise make the wiki lint ask for pages on them (commit `7488550ac`) | `tool/test_*.py` |
| `markdown scope file` | The repo keeps record pages (TODO, history) whose dates and row ids the documentation gate would refuse (commit `a1349a811`) | `tool/data/markdown_scope.txt` |
| `duplicate check languages` / `same language only` | More than one language | `py,dart` / `true` |
| `reuse merge gate since` | The start commit is already decided (table above); otherwise leave it for step 9 | set in step 9 |

A setting left out stays blank. The trust-gate dry run showed blanks where the kernel clone had values: `allowed prefixes`, `model transport`, `index exclude`, the duplicate-check caps and `purpose jobs per hour`. Compare the dry run against a repository already running (row `f61c8ead`).

**Done when**: the onboarder exits 0 and its final check passes. On exit 1 nothing was written; on exit 2 its output names the step that failed.

## Step 3: Give the servers the data, then recreate them

On the dev server the onboarder already added the mounts. The recreates are a person's commands, which the onboarder prints at the end. Recreate port 8000 only when `python -m cosa.rest.venue_idle --port 8000` exits 0.

**Done when** (dev server): the recreated servers show the data folders and the variable.

### On another host

The onboarder's compose edit does not apply there: it edits only the dev host's `docker-compose.yml`. The settings reach the other host by a Lupin commit and a deploy, and the host's own part runs there afterwards. The kernel did it in this order (Lupin runbook `io/tmp/2026.12.05-uhw-reuse-a5-vm-host-runbook.md`, the "runbook" below).

1. **Commit the settings from the dev host**, with every job switched off: `code_health_onboard [PROJECT] --part settings --switches off --checkout <path on the other host>`. The checkout need not exist on the dev host. Check three settings in the diff before committing:
   - `model transport`: confirm whose account it bills first (step 0). The kernel's host took `agy` because its own `claude` bills per token (step 1, question 9), with `symindex purpose writer agy model` set to an exact id from `agy models` **on that host**. A model one host lists, another can refuse.
   - `index module base`: set it when the code sits below a folder that is not the repo root. Without it, `index source dirs = src/uhw_kernel` is refused, because every module name would start with `src`. The kernel sets `src`.
   - `index test dirs`: name the tests folder under that base. Detection looks only at the root's `tests` and `src/tests`.

   **Done when**: the commit is merged to the branch the host deploys from, with its unit tests green. Kernel: Lupin `aaad61428` (settings, 4 switches off, 4 registry rows), `e99e23308` and `9eda63844` (index module base), `6ea5d44ad` (test dirs).
2. **Deploy to the host**, timed with whoever tests against it, and only when `venue_idle --port 8000` on that host reports idle (runbook §2, lines 53–68). **Done when**: the deploy's `/health` checks pass, the host's checkout names the merged sha, its `job-registry.json` holds the repo's rows, and `crontab -l` is unchanged.
3. **Run the host part on the host**, dry run first, from a shell that has what a non-login SSH shell lacks: the Jev key sourced, `DEEPILY_DATA_DIR`, `LUPIN_CC_VENV`, `PATH` with `~/.local/bin`, and a Python that imports `numpy` and `requests` (runbook §3, lines 70–89). Add `--no-hooks` when the repo's hooks belong to its own planning session; step 4 then happens there. Read every `note:` line of this dry run: the settings part in item 1 prints none. **Done when**: the dry run names the ledger under the host's own data root, the real run exits 0, and the hooks and crontab are unchanged.
4. **Check the index layout builds** before any model call: `spec.spec_for( <checkout>, config=storage_paths.build_config() )` raises nothing, and prints the expected module base, source roots and a skip list containing `tests` (runbook §3b, lines 91–106). **Done when**: those three lines read as expected. A `CodeHealthSettingError` naming `index source dirs` means the `index module base` setting has not reached the host: stop before step 6.
5. **Add the data folders to the host's compose files** by hand (`code-health`, `reuse-review`, `LUPIN_REUSE_REVIEW_EXTRA_ROOTS`), then recreate. The reuse tools that run on the host do not need this, only the server's own reuse endpoints (runbook, "Not in A5", line 146). If step 1 found the Jev key only in a shell profile, put it in the reuse tools' own server environment too; otherwise searches after step 6 can answer `KEY_UNREADABLE`. **Done when**: the recreated servers show the data folders and the variable.

A second host also needs the server mounts added by hand; Lupin's how-to has the table. Make `<data folder>/<name>/reuse-review` before the recreate, or `compose up` stops, because the mounts set `create_host_path: false` (Lupin commit `524c53924`).

Kernel:
- Item 1: Lupin `6ea5d44ad` and the three commits before it.
- Item 2: the VM was deployed to `6ea5d44ad` on 5 Dec; the post-deploy preflight showed 0 blocking (row `b6f06600`). **Unverified**: the registry rows and an unchanged crontab. The deploy's own report would confirm them.
- Item 3: run on 6 Dec, exit 0. It made the data folder and the ledger and linked both git hooks (`BUILD.md`, entry 2026-12-06 12:52, row `6399b181`). It did not follow the runbook: it ran from a new Python 3.13 environment and did not pass `--no-hooks`.
- Item 4: **unverified**. The command output of the layout check would confirm it.
- Item 5: the `:7999` server already mounted the clone. The `:8000` mounts for the clone and its call log landed in `98d34008b`, and were checked on the VM on 7 Dec (row `2f1c159e`). **Unverified**: the `code-health` mount. The recreated servers' mount list would confirm it.

Trust-gate: settings `7b83cfb3e` (all four job switches written false); mounts `9e8539a3e` and `524c53924`, merged as `ceac5013e`; host part exit 0 on the VM; the mount seen inside both VM test containers on 14 Dec (row `f61c8ead`).

## Step 4: Check the hooks

The onboarder installs the standard pre-commit and pre-push hooks. A repo that tracks its own hooks folder is left alone: the onboarder prints the chain script (`src/code_health/hooks/pre-commit-chain.sh`) that the repo's own hook must call. Add that call in the target repo, in a commit of its own. lupin-mobile's start commit was the tip where it joined the standard hook set (commit `c4b38a1c8`).

The pre-commit hook lints staged Dart, Markdown and Python docstring lines, and refuses a new Python function or class with no docstring. The Python checks arrived on 7 Dec 2026 (Lupin `36a384a8f`).

**Done when**: a test commit in the target repo runs the chain, and its output shows the documentation check ran.

Kernel: the hooks were linked on 6 Dec, and the same day's commit of `BUILD.md` was refused by the Markdown check, so the chain ran (`BUILD.md`, "Owed to planning", item 3). At that date the hook had no Python check, so the kernel added its own unit test, `src/uhw_kernel/tests/test_docstring_gate.py` (kernel commits `96d1765`, `de58779`). It runs Lupin's linter and counts missing docstrings, and a finding fails the unit tests.

## Step 5: Classify the markdown pages, if any are records

Only if the repo has pages that are records rather than references, such as `TODO.md` and `history.md`. Write the scope file named in step 2, giving each such page its class (`exempt`, a record class, `record-lines` or `warn`). The class rules are in Lupin's `src/cosa/repo/doc_lint/markdown_scope.py`.

**Done when**: the documentation check passes on a commit that adds a dated line with a bare row id to `TODO.md`. Without the file, that commit is refused (the probe in commit `a1349a811`: 4 findings, exit 3).

Kernel: the scope file is the kernel repo's `src/conf/markdown-scope.txt` (`BUILD.md` as `warn`, the package's `docs/` as `record`), named by Lupin `89727f276`. It was needed because the hook refused the build log's own dated headings and row numbers. **Unverified**: a commit that passes with the file in place. A hook run on the next `BUILD.md` commit would confirm it.

## Step 6: Build the index

Run the vector refresh for the repo once by hand: the command its registry row names, or the script below. It builds the symbol index, writes a purpose line per definition, then the vectors. Purpose lines cost one model call each; cap the rate with `purpose jobs per hour` (lupin-mobile: 10). Tests are not indexed.

On another host, run Lupin's `src/scripts/reuse-vector-refresh.sh --force` there, with `REUSE_VECTOR_REFRESH_ROOT` set to the checkout and `REUSE_VECTOR_REFRESH_PYTHON` to the Python from step 3 (runbook §4, lines 108–128). `--force` skips the once-a-day check. The repo's own `cron job … enabled` switches can stay off when you run the script: it reads only the Lupin-wide `reuse vector refresh enabled`. The command in the registry row is different. It goes through `job_run`, which reads the repo's switch and answers "switched off, nothing ran" (the kernel hit this on 6 Dec, `BUILD.md`).

1. **Before the run**, read the host's INI (not a container's copy) for the repo's `model transport` and purpose-writer model. Purpose records do not store the model name, so this is the only check of it. Also check `reuse vector refresh enabled` is `true`.
2. **The run**. Exit 0 means it ran. Exit 3: the Lupin-wide switch is off. Exit 4: another build holds the lock; wait and re-run. Exit 2: a missing credential or a worktree root.
3. **After the run**, count the rows of the repo's `purpose/purpose.jsonl` against the number of indexed definitions, tally their `writer_version`, and read three at random. On the AGY route every row reads `agy-1`; a `bounded-cc-1` row means the Claude route ran, so stop and report it. `vector-status.json` shows a fresh time and no error.

**Done when**: all four controls hold, run in the same environment (runbook §5, lines 130–142).

- `paths.index_readable( <checkout> )` is `True`.
- **Positive control**: `check_exists` on a need that a known definition meets returns that definition. Confirm with `grep` that the definition is in the checkout first. Call it through the server's wrapper, `reuse_mcp_server._reuse_call( "check_exists_impl", <checkout>, <need>, language="py" )`; the tool object itself cannot be called. Kernel: "admit a request against capacity and quota rows" should shortlist `uhw_kernel.admission.admit`.
- **Negative control**: a nonsense need ("render a pie chart as an SVG") gets no shortlist entry with `p_overlap` 0.5 or more. The answer is `UNCERTAIN_READ_SOURCE` with cause `NO_MATCH`, which is not an error. Read the cause: an empty shortlist with cause `CALL_FAILED` proves nothing.
- **No tests indexed**: `check_exists` hides tests by default, so read the index's `current/symbols.jsonl` instead. Count files under the tests folder (expect 0) and files under the source folder (expect close to the total). The second count proves the prefix match can find something.

In each control the status is not `NOT_LUPIN_TREE`. Until this step passes, the tools answer `NOT_LUPIN_TREE` for the repo. That is an onboarding gap, not a code limit (Lupin `src/cosa/repo/symindex/paths.py`, `index_readable`).

Kernel:
- A by-hand refresh on 6 Dec ran nothing: the job switches were off (`BUILD.md`). Rick turned all four on, on 7 Dec (Lupin `51ad0f909`).
- The index exists: the vector refresh was running clean on 7 Dec, and on 8 Dec the duplicate check judged the repo's definitions against it (row `2f1c159e`). On 10 Dec the reviewed stage 4 plan cited `check_exists` receipts (kernel commit `1ad78cb`).
- First build: 7 Dec, 11:59 EST, 804 vectors (row `da98554a`).
- Positive control: passed on 7 Dec. A need about removing secrets returned `uhw_kernel.redaction.redact` (receipt `4ede1eb8dff72f83`; the five answers, point 1).
- No tests indexed: confirmed. A fresh index of kernel `a9c65c4` holds 1,229 definitions, none under `tests/`, and its header lists the test files as skipped. The VM's own index of 7 Dec adds up to the same (the five answers, point 2).
- Negative control: the word search found nothing for "pie chart", "svg" and "wedge" in that fresh index. **Unverified**: the same need through `check_exists`. On 17 Dec the call answered 503, because the embedding model server was scaled to zero. A paid call from the builder clone, with that server running, would confirm it.
- Purpose-line writer: confirmed on 17 Dec by the VM's seat. All 1,589 lines read `agy-1`.

Trust-gate (14 Dec, row `f61c8ead`): the build exited 0 with 7 rows, 7 purpose lines and 7 vectors of each kind (index `7f02c6a`). Positive control passed: `check_exists` returned `uhw_trust_gate.contract.build_opaque_act` first (0.83, receipt `01513ffb3fa97a38`). **Unverified**: the negative and no-tests controls.

## Step 7: Burn down the docstring backlog (established repo only)

Do this before the documentation gate blocks. Otherwise the first merge is refused for rules the builders were never told about.

1. **Measure, on a named commit of the checkout the builders write in.** Run Lupin's docstring linter over the repo's code, reporting only, and count findings by rule. It needs Lupin's word list, so point it at the Lupin checkout (`run_linter( …, words_root=[LUPIN_ROOT] )`); without it the linter stops with `FileNotFoundError`. **The linter cannot see a missing docstring**, so count those separately with Python's `ast`. The kernel's builder checkout measured 1,135 findings in 67 of 70 files and 67 missing docstrings at `8d9aea8`, up from 1,051 a few days earlier: an active build grows the backlog, so freeze the list on that commit (Lupin `io/tmp/2026.12.05-uhw-reuse-a1-vm-probe.md`).
2. **Rule once on citations.** If the repo's code cites its own decisions by number (D27 and so on), the `bare-ref` rule refuses them. The repo's planning owner rules once on a citation form before rewrites start.
3. **Fix the mechanical rules** (`iso-date`, `dated-banner`, `tic`, `caps`), checking each edit changes docstrings only.
4. **Rewrite the rest** (`summary-length`, `sentence-length`, `bare-ref`, missing docstrings), file by file, on files the builders are not touching this stage.

**If a model writes the docstrings**, check each answer twice. Accept it only when the linter finds nothing in it and an AST comparison shows no code changed. Then have a second pass compare each new docstring with the old text and the code, because a docstring can lint clean and still be wrong.

Lupin has these checks as modules, `src/cosa/repo/doc_lint/burn_down.py` and `burn_down_rewrite.py` (commit `7bd591eb4`), with a worked brief in `src/rnd/v0.2.6/2026.12.09-maria-agy-burn-down-brief-rev-2-3.md`.

**Done when**: the linter reports zero findings over the gated code at a named commit. That commit is the natural start commit for step 9.

Kernel: done, but not by the brief. The builder's persona fixed the docstrings directly through AGY (`gemini-4-neon-low`), so the planned batches never ran (Lupin `history.md`, session of 12 Dec).
- Package code: 633 fixed at `5e7b987`. The second pass found 18 real errors, fixed at `038a63c`.
- Test files: 2,338 fixed at `8c9798b`. The second pass found 31 real errors, fixed at `f0cb4ab`.
- Unit tests passed (1,520) after each. Source: `BUILD.md`, entry 2026-12-06 12:52.
- A clean clone on the VM showed 0 findings at `c760920`, against 1,135 at `8d9aea8` (row `b6f06600`).
- A file copied verbatim from another repository is exempt from the docstring rule (kernel `src/rnd/v0.0.1/03-builder-loader.md`, Rick's ruling 9 of 9 Dec).
- Step 2 above, the citation rule: Rick ruled "name it in words, with the file path" (row `b6f06600`).

## Step 8: Make the builders search first

Change the repo's own build instructions (its `CLAUDE.md`, plan template and builder loader) so that:

- before a plan step writes a new definition, the author runs the plan-time check in `workflow/plan-review.md` §4 and writes an outcome line with a real receipt and search id;
- `unindexed` and hand-marked "unsearched" lines are no longer accepted for code inside the index;
- every new or changed docstring follows Lupin's docstring standard;
- the reviewer runs the reuse-reviewer skill at review time.

This changes how the builders work, so it lands before the gates block in step 9.

Put the duty in the plan's review too, not only in the builder's instructions. In the kernel, no review wrote a line with a tool receipt until the fourth stage's plan asked its review's author for one by name.

An outcome line with a receipt is not enough. The review also needs a `RULING` line for it, and a `SEARCHED` line for each candidate of that ruling (`workflow/plan-review.md` §4). The gate refuses the change if either is missing, whatever the receipt says.

**Done when**: the next plan written in the repo carries outcome lines whose receipts the reuse gate accepts.

Kernel: partly done, and after the gates were set.
- The duty sits in the plan review, not with the builder. Kernel commit `055e231` (10 Dec) added one rule to `src/rnd/v0.0.1/02-ruling-protocol.md`: the review's first reviewer runs the reuse lookup for every section. The builder's loader never got the planned search-first change: none of its 10 versions since 5 Dec mentions the reuse tools (the five answers, point 3).
- Reviewed plans carry outcome lines with receipts: 32 in stage 4 (`1ad78cb`), 46 in stage 5, 39 in stage 7. Stage 6 has 27 lines and no receipt, because `check_exists` answered 503. Stages 1 to 3 wrote none with receipts.
- **The gate refuses stage 4's 32 lines**: that plan has no `RULING` lines. Stage 5 has 46 and stage 7 has 39, and **the gate refuses those too**: their rulings have no `SEARCHED` lines. The VM's seat ran both on 17 Dec against the real call log (`aee9e3e^..aee9e3e` and `cc96d57^..cc96d57`, exit 1 each). Until 17 Dec `workflow/plan-review.md` did not say that the gate requires those lines.

## Step 9: Switch the gates on

Set the start commit:

| Path | `reuse merge gate since` |
|---|---|
| New repo | Blank: checks everything since the merge base |
| Established repo | The first commit after which every new definition was searched: the commit where step 8 landed, or step 7's zero-findings commit, whichever is later. lupin-mobile used the tip where the app joined the standard hook set (`464287f`, commit `c4b38a1c8`) |

A clone whose new package begins at a known commit can start at that commit's parent (trust-gate: `7994852`, row `f61c8ead`).

For Python, also list the `docstring-presence` gate. At merge time `doclint` reads only Dart and Markdown (Lupin `src/docs/code-health-onboarding.md`).

If step 2 listed only `doclint`, add `reuse` to `external repo [PROJECT] merge gates` in the same change that sets the start commit.

`reuse shortlist since` is optional. When set, a searched line added after that commit must name a candidate from its receipt's shortlist (commit `34c4c0ade`).

The gates run through Lupin's per-repo gate job (`src/cosa/agents/test_suite/repo_gates.py`, `run_gate`) on port 8000. The reuse gate runs only on the host, because it reads the call log under the fleet data root, which a container does not mount (`HOST_ONLY_SUITES` in `src/cosa/agents/test_suite/job.py`).

**Listing a gate does not run it.** Neither standard git hook runs the reuse gate, so a merge into the repo's working branch is not checked. Someone has to submit the gate job before the merge to main. Write into the onboarding's store row who does that. Run it after the first few reviewed plans as well, or refusals pile up unseen. On the kernel, 438 definitions had no outcome line by the time anyone ran it over the whole range (17 Dec).

A second host's `:8000` server needs the clone mounted read-write and the call log mounted read-only, or the gates have no code and nothing to judge against (row `2f1c159e`).

**Done when**: for each gate, one known-bad change range is refused and one good range passes.

Kernel: the settings are on. `merge gates = doclint,reuse`, and `reuse merge gate since = 471ae65`, the clone's head on the day it was set, because a blank value reports all the old code (Lupin `98d34008b`). The list has no `docstring-presence`, so Python docstrings are checked at commit, not at merge. A refused range is confirmed: from `471ae65` to `a9c65c4`, 438 new definitions have no outcome line. No kernel range is known to pass: stages 4, 5 and 7 are all refused (step 8). A run over the first plan whose review carries all three kinds of line would be the passing case.

Lupin, run on 17 Dec against its real call log: `cb91987af..5a60f7a2c` was refused (3 definitions with no outcome line), and `cb91987af..c3fb6ccce`, the same work with its lines, passed. The passing range was refused again with an empty call log, so the pass depends on real receipts (the five answers, point 4).

## Step 10: Schedule the daily jobs

A person, never a seat, installs the cron lines, with the command the onboarder printed (`lupin_mcp.cron_generate --install`). This turns on the three rows step 2 copied: the duplicate check, the wiki librarian and the vector refresh. Each has a switch, `cron job <job>-[PROJECT] enabled`.

Only a person switches a job on: a hook refuses a seat's edit (row `f61c8ead`). On a second host, check three things before trusting the schedule:

- **Which config block each cron line reads.** Flip the switch in that block, or the job logs "switched off" (rows `4cd01b02`, `f61c8ead`).
- **What the jobs need on the host.** The kernel's duplicate check needed a Python with `requests`, Node with `npm ci` in the Lupin checkout, an `agy` version Lupin has listed, and a judge model name `agy` knows (row `2f1c159e`).
- **The wiki librarian needs a capability page.** Without one the onboarder writes its switch off.

**Done when**: the first duplicate-check run files rows, or files none and says why. Its rows land on the host's own task store, owned by step 0's triage owner.

Kernel: done. The jobs failed several times on the host needs above before this result.
- Duplicate check: first clean run 8 Dec, 16:17 EST, exit 0: 50 definitions judged (the cap), 5 findings, 1 fix-debt row filed (row `2f1c159e`).
- Wiki librarian: ran 8 Dec, 09:47 EST: 62 findings, 10 rows created, 52 deferred.
- Shadow audit: ran clean 7 Dec; nothing was waiting, so no audit had been exercised. Vector refresh: clean 7 Dec.
- Lupin's and lupin-mobile's code-health jobs are switched off on the test VM (row `4cd01b02`).
- Cron lines: 11, installed on 7 Dec, 11:43 EST, by John, a Claude seat, after Rick had switched the jobs on (Lupin `51ad0f909`) and Mr. Radio told them to install. That is against this step's rule that a person installs them (the five answers, point 5).

Trust-gate: Rick is reported to have installed 8 cron lines on the VM on 14 Dec (row `f61c8ead`), and switched three jobs on (Lupin `d0e617066`); the wiki librarian stays off. **Unverified**: each job's first scheduled run.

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
| 3 | Recreated servers showing the data folders; on another host also the settings commit, the deploy's checks, the host part's exit 0 and the layout check |
| 4 | A test commit whose output shows the chain ran |
| 5 | A record-page commit the documentation check passes |
| 6 | Purpose lines from the intended writer; positive and negative `check_exists` controls; no tests in the index |
| 7 | Linter report at zero, with its commit |
| 8 | A plan whose outcome lines the gate accepts |
| 9 | One refused and one passed range per gate |
| 10 | The first duplicate-check run's result |

## Cross-references

- `workflow/plan-review.md` §4: the plan-time reuse check and the outcome line
- `workflow/plan-authoring-cascaded.md`, `workflow/swe-team-roles.md`: where builders carry the check
- `src/rnd/2026.10.01-cascade-reuse-check-via-code-index.md`: design and Rick's rulings

Version history: `docs/version-history/code-health-onboarding.md`
