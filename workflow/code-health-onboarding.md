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
| Target checkout | `[CHECKOUT]`, the absolute path of the target repo's main checkout |
| Data folder | `<projects folder>-data/[PROJECT]`, beside the folder that holds the checkouts, unless `DEEPILY_DATA_DIR` says otherwise. The onboarder names it in its ledger line. Written `[DATA]` below |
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
    N --> S["Run order below"]
    E --> S
```

| Step | New repo | Established repo |
|---|---|---|
| 7. Docstring burn-down | Skip. Nothing to burn down | Run it. The documentation gate blocks only after it reaches zero |
| 9. Start commit | Leave `reuse merge gate since` blank: the gate checks everything since the merge base | Set it, or the gate counts the whole history as new (lupin-mobile: 164 missing outcome lines, commit `34c4c0ade`) |
| Everything else | Same | Same |

**Run the steps in this order: 0, 1, 2, 3, 5, 6, 7, 4, 8, 9, 10** (a new repo skips 7). The numbers name the steps; this order keeps the risky parts last:

- Step 2 writes settings with every job switched off and installs no hooks.
- Step 4 links the hooks only after the scope file (step 5) and the backlog (step 7) are dealt with. The pre-commit hook takes effect at once for every session that shares the checkout.
- Jobs are switched on in step 10, after who pays is decided and step 6 has passed.

---

## Step 0: Name the people and the host

The accountable manager files the onboarding's store row first. Decide, and write into it:

- **Triage owner** and **accountable manager**: the personas who own and chase the rows the duplicate check files.
- **The host** that runs the tooling: the Lupin dev server, or another Lupin host. The kernel runs on a test VM, because its builder lives there (Rick's ruling 1, row `b6f06600`).
- **Who pays for model calls**: the purpose lines and the duplicate-check judge call a model. The kernel uses AGY first (ruling 2). **Confirm whose account a transport bills before choosing it**: the same transport can bill different people on different hosts. Worked example: on the Lupin dev host, do not pick `model transport = agy`, because AGY there bills Rick's personal account (his ruling of 5 Dec 2026).
  - **The choices.** `model transport` is `claude` (blank, the default) or `agy`. It covers the purpose lines and the duplicate-check judge. With `claude`, purpose lines run as jobs on the `:7999` server and bill that container's own login; the judge runs from cron on the host and bills the host's `claude` login.
  - **Reuse searches bill separately, on either choice.** Every search calls Jev, at $0.042 per million tokens; the largest measured lookup was 42,360 tokens (Lupin `src/lupin_mcp/reuse_ledger.py`).
  - **How to confirm an account.** Host: `claude auth status`. Server, on the dev host: `docker exec lupin-rest-dev claude auth status`. Both print the email and subscription type. No command is known to show the AGY account name; ask whoever signed it in.
  - **If the payer is undecided**, leave `model transport` blank and go on to the dry run. **The real step 2 waits until the payer is decided**, and step 0 is not done until then.
- **Which gates**: `doclint`, `reuse`, or both, and `docstring-presence` as well **for any Python repo**: at merge `doclint` reads no Python, so without it no Python docstring is checked there. The kernel and lupin-mobile both use `doclint` and `reuse`.

**A second clone of an onboarded repository** also needs a decision: its own registration, or a shared one. The trust-gate clone got its own, because it has its own package and checkout, so its index and spend ledger stay separate. Its blank settings copied the kernel clone's values (Rick's rulings, 14 Dec, row `f61c8ead`).

**Done when**: the row names the owner, the manager, the host, the model account and the gates.

## Step 1: Probe the host, read only

On the Lupin dev server, skip questions 1 to 4, 6 and 8, which lupin-mobile proved. Still answer 5, 7, 9 and 10, which depend on the repo and its payer. On any other host, answer every question with the command output, reading only. The kernel's probe answered all of them in four minutes (Lupin `io/tmp/2026.12.05-uhw-reuse-a1-vm-probe.md`).

| # | Question | How to answer it | What the kernel probe found |
|---|---|---|---|
| 1 | Is there a fleet data root, and does the target repo have data folders in it? | List it; look for `<repo>/reuse-review/` and `<repo>/code-health/` | Root present; `reuse-review` present; no `code-health` folder yet |
| 2 | Does the host's Lupin answer the embeddings endpoint? | `GET /api/embeddings/info` on port 7999 **with** the API key. Without the key it answers 401, which proves nothing | 200, 768 dimensions, `ready` |
| 3 | Can the reuse tools read a Jev key? | Find where the key is exported, then check the reuse tools' own environment, not only your shell's | The key was only in `~/.bashrc`, not in the reuse tools' server settings: a gap to close in step 3 |
| 4 | Does the builder's Claude Code session see the reuse tools? | Its MCP server list; its call log under `<repo>/reuse-review/call-log/` | Yes; every past call answered `NOT_LUPIN_TREE`, meaning only the index is missing |
| 5 | Is the model account for purpose lines and the judge signed in, and with what quota? | `claude auth status` and `agy usage`. No shell command for the `claude` quota is known; `/usage` inside a session shows it (unverified) | AGY signed in, quota shown; the account name is not shown |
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

Run it with a Python that imports `requests`, with `PYTHONPATH` naming Lupin's `src`; without it the command fails with `ModuleNotFoundError`. On the test VM, Lupin's `.venv` and the system Python both failed the import of `requests`, and `~/.venv-lupin-mcp/bin/python` worked (row `f61c8ead`).

Dry run first:

```bash
cd "[LUPIN_ROOT]" && PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m lupin_mcp.code_health_onboard [PROJECT] \
    --owner <persona> --manager <persona> --jev-token-limit 1428571428 --ceiling 800 \
    --set "merge gates=<gates>" --dry-run
```

| Argument | Why |
|---|---|
| `--jev-token-limit 1428571428` | The value the running repos use: $60 of Jev for this repo |
| `--ceiling 800` | The value the running repos use: the most judge calls in one duplicate-check run |

Every job switch is written `false` and no hook is installed. A person switches the jobs on in step 10, and step 4 links the hooks. `--switches on` and `--hooks` ask for either one earlier; neither belongs in this step.

**Read what the dry run prints.** It writes nothing and calls no model.

| Lines | What they show | Check |
|---|---|---|
| `key:` | Each per-repo key and the value the INI will hold; a key already there is marked kept | Compare with a running repo: `grep -E '^external repo lupin-mobile ' "[LUPIN_ROOT]/src/conf/lupin-app.ini"`. A key you did not `--set` is blank, except the four required ones, `path`, `allowed prefixes` and the shadow-audit budgets, copied from lupin-mobile |
| `switch:` | Each job switch | All `false` |
| `registry row:`, `mounted folder:` | The job rows and data folders the run adds | `not listed:` names what is left out |
| `start time:`, `self-closing title:` | The vector refresh's schedule, and the stale-vector title that will mint queued | No other row starts at that time; the title carries this repo's prefix |
| `hooks:` | Whether the run installs them | `not installed` |
| `index:` | All and public definitions, the files that hold a public one, the most purpose-line calls a first build can make, and the `test_*` files. A further line names a configured folder that does not exist, a missing tool, or files that do not parse | Set the `index` keys below until these are what you expect. `nothing was counted` is not a pass |

**Check the test files.** The index skips only folders named `tests`. Tests that sit beside the code are indexed, so the `index:` line must say `0 of those files are named test_*`: set `index exclude files`. In planning-is-prompting, 1,390 of 1,807 public definitions were test functions before it was set.

**Set `index source dirs` unless everything in the tree is source.** With it blank, the index reads the whole tree, including untracked scratch files and any worktree inside it. `docstring-presence` (step 9) also refuses to run without it.

Read the dry run's plan and **every `note:` line it prints**. Then, **only once step 0 names who pays**, run the same command without `--dry-run`. The notes warn about module names that start with `src.`, a wiki with no capability page and a reuse gate with no start commit. In order, the run writes the INI and splainer keys, copies lupin-mobile's job-registry rows, adds the compose mounts, makes the host data folders and seeds the Jev ledger (the onboarder's module docstring lists every step). It installs no cron lines, and it prints the hook command; keep that line for step 4.

**On the dev server, commit what it wrote in the Lupin checkout**: `src/conf/lupin-app.ini`, `src/conf/lupin-app-splainer.ini`, `src/conf/job-registry.json` and `docker-compose.yml`. Agree the branch first with whoever holds Lupin's open work, above all while a release pull request is open.

**The onboarder's output fails Lupin tests that pin counts and lists.** Update them on the same branch before merging. Run the census guards (`src/tests/run-census-guards.sh --list` gives the ids) and every unit test file that mentions job-registry, `docker-compose.yml`, splainer, "external repo" or `lupin-app.ini`. On planning-is-prompting (31 Dec, row `fe75146b`) these failed. Two of the failures were onboarder faults, since fixed: it now starts the vector refresh at a time no other row uses and lists the repo's stale-vector title itself. The trust-gate commit `7b83cfb3e` is another worked example.

| What pins the old state | Update |
|---|---|
| Registry job counts and the cron-managed count | Add the new rows (four there) |
| Lists of repo names, own-summary jobs, shadow-audit jobs and per-repo INI keys | Add the repo |
| `test_compose_reuse_extra_roots.py` | The variable names one folder more |
| `deploy/test_compose_service_parity.py` | A dated entry for each mount the VM does not have |
| `test_cron_generate_repo_key.py` | Filter the repo's cron lines out of Lupin's captured lines |
| `test_code_health_onboard.py` (it copies the real compose file) | Expect the repo's folder before the scratch repo's |

Settings worth setting by `--set`, learned on lupin-mobile:

| Key `external repo [PROJECT] …` | Set it when | lupin-mobile value |
|---|---|---|
| `index languages` | Detection guesses wrong. Allowed: `py`, `ts`, `dart` | `py,dart` |
| `index source dirs` / `index test dirs` | Code lives outside the usual folders | `lib,tool,src/scripts` / blank |
| `index exclude` | Folder names to skip | build and platform folders |
| `index exclude files` | Files to skip by path pattern. Test modules beside scripts otherwise make the wiki lint ask for pages on them (commit `7488550ac`) | `tool/test_*.py` |
| `markdown scope file` | The repo keeps record pages (TODO, history) whose dates and row ids the documentation gate would refuse (commit `a1349a811`). The file itself is written and committed in step 5 | `tool/data/markdown_scope.txt` |
| `duplicate check languages` / `same language only` | More than one language | `py,dart` / `true` |
| `reuse merge gate since` | The start commit is already decided (table above); otherwise leave it for step 9 | set in step 9 |

**Decide these on every repo.** A blank is not always harmless:

| Key | Blank means | Running repos use |
|---|---|---|
| `purpose jobs per hour` | No cap on purpose-line calls | 10 |
| `duplicate check daily cap` | No daily cap on judge calls | 800 |
| `duplicate check languages` | `py` and `ts` | the repo's own languages |
| `duplicate check same language only` | `false` | `true` |
| `index source dirs` | The whole tree | the source folders |
| `markdown scope file` | Every Markdown page is a reference page | a path, step 5 |
| `merge gates` | No gate job for this repo | step 0's choices |

A setting left out stays blank. The trust-gate dry run showed blanks where the kernel clone had values: `allowed prefixes`, `model transport`, `index exclude`, the duplicate-check caps and `purpose jobs per hour`. Compare the dry run against a repository already running (row `f61c8ead`).

**Done when**: the onboarder exits 0 and its final check passes. On exit 1 nothing was written; on exit 2 its output names the step that failed.

## Step 3: Give the servers the data, then recreate them

On the dev server the onboarder already added the mounts. The recreates are a person's commands, which the onboarder prints at the end. Recreate port 8000 only when `python -m cosa.rest.venue_idle --port 8000` exits 0. The two services are `lupin-rest-dev` (`:7999`) and `lupin-rest-test` (`:8000`). The new mounts are the repo's `code-health` and `reuse-review` data folders.

**Recreating `:7999` interrupts every session**, so check for a running job and warn the fleet first. `bounce-dev-server.sh` does not do this step for you: the onboarder also changes an environment value, and on environment drift that script only restarts, then prints the recreate command. A recreate also serves every saved file in the Lupin checkout, committed or not. A person runs, from the shell that normally starts the servers:

```bash
cd "[LUPIN_ROOT]" && export LUPIN_ROOT="$PWD"
python3 src/scripts/bounce_busy_probe.py          # exit 10: a job is running, wait
BOUNCE_REASON="data mounts for [PROJECT]" python3 src/scripts/bounce_dev_warn.py
docker compose up -d --force-recreate lupin-rest-dev
PYTHONPATH=src python3 -m cosa.rest.venue_idle --port 8000 && docker compose up -d --force-recreate lupin-rest-test
```

The warning script exits 0 when every session acknowledged, 1 when some did not and 2 when nobody was warned (read from its header; not run for this guide).

Check each server, using `lupin-rest-dev` then `lupin-rest-test`:

```bash
docker inspect lupin-rest-dev --format '{{range .Mounts}}{{println .Destination}}{{end}}' | grep "/[PROJECT]/"   # two folders
docker exec lupin-rest-dev printenv LUPIN_REUSE_REVIEW_EXTRA_ROOTS                                             # names [PROJECT]
```

**Done when** (dev server): the recreated servers show the data folders and the variable.

### On another host

The onboarder's compose edit does not apply there: it edits only the dev host's `docker-compose.yml`. The settings reach the other host by a Lupin commit and a deploy, and the host's own part runs there afterwards. The kernel did it in this order (Lupin runbook `io/tmp/2026.12.05-uhw-reuse-a5-vm-host-runbook.md`, the "runbook" below).

1. **Commit the settings from the dev host**, with every job switched off: `code_health_onboard [PROJECT] --part settings --checkout <path on the other host>`, with the owner, manager, limits and `--set` values of the command above. The checkout need not exist on the dev host. Check three settings in the diff before committing:
   - `model transport`: confirm whose account it bills first (step 0). The kernel's host took `agy` because its own `claude` bills per token (step 1, question 9), with `symindex purpose writer agy model` set to an exact id from `agy models` **on that host**. A model one host lists, another can refuse.
   - `index module base`: set it when the code sits below a folder that is not the repo root. Without it, `index source dirs = src/uhw_kernel` is refused, because every module name would start with `src`. The kernel sets `src`.
   - `index test dirs`: name the tests folder under that base. Detection looks only at the root's `tests` and `src/tests`.

   **Done when**: the commit is merged to the branch the host deploys from, with its unit tests green. Kernel: Lupin `aaad61428` (settings, 4 switches off, 4 registry rows), `e99e23308` and `9eda63844` (index module base), `6ea5d44ad` (test dirs).
2. **Deploy to the host**, timed with whoever tests against it, and only when `venue_idle --port 8000` on that host reports idle (runbook §2, lines 53–68). **Done when**: the deploy's `/health` checks pass, the host's checkout names the merged sha, its `job-registry.json` holds the repo's rows, and `crontab -l` is unchanged.
3. **Run the host part on the host**, dry run first, from a shell that has what a non-login SSH shell lacks: the Jev key sourced, `DEEPILY_DATA_DIR`, `LUPIN_CC_VENV`, `PATH` with `~/.local/bin`, and a Python that imports `numpy` and `requests` (runbook §3, lines 70–89). It installs no hooks; step 4 links them, in the repo's own planning session when the hooks belong to it. Its dry run lists the committed keys and switches, which this part does not write, and counts the index on this host. Read every `note:` line of this dry run: the settings part in item 1 prints none. **Done when**: the dry run names the ledger under the host's own data root, the real run exits 0, and the hooks and crontab are unchanged.
4. **Check the index layout builds** before any model call: `spec.spec_for( <checkout>, config=storage_paths.build_config() )` raises nothing, and prints the expected module base, source roots and a skip list containing `tests` (runbook §3b, lines 91–106). **Done when**: those three lines read as expected. A `CodeHealthSettingError` naming `index source dirs` means the `index module base` setting has not reached the host: stop before step 6.
5. **Add the data folders to the host's compose files** by hand (`code-health`, `reuse-review`, `LUPIN_REUSE_REVIEW_EXTRA_ROOTS`), then recreate. The reuse tools that run on the host do not need this, only the server's own reuse endpoints (runbook, "Not in A5", line 146). If step 1 found the Jev key only in a shell profile, put it in the reuse tools' own server environment too; otherwise searches after step 6 can answer `KEY_UNREADABLE`. **Done when**: the recreated servers show the data folders and the variable.

A second host also needs the server mounts added by hand; Lupin's how-to has the table. Make `<data folder>/<name>/reuse-review` before the recreate, or `compose up` stops, because the mounts set `create_host_path: false` (Lupin commit `524c53924`).

Kernel:
- Item 1: Lupin `6ea5d44ad` and the three commits before it.
- Item 2: the VM was deployed to `6ea5d44ad` on 5 Dec; the post-deploy preflight showed 0 blocking (row `b6f06600`). **Unverified**: the registry rows and an unchanged crontab. The deploy's own report would confirm them.
- Item 3: run on 6 Dec, exit 0. It made the data folder and the ledger and linked both git hooks (`BUILD.md`, entry 2026-12-06 12:52, row `6399b181`). It did not follow the runbook: it ran from a new Python 3.13 environment and did not pass `--no-hooks`, which the onboarder then needed to leave the hooks alone.
- Item 4: **unverified**. The command output of the layout check would confirm it.
- Item 5: the `:7999` server already mounted the clone. The `:8000` mounts for the clone and its call log landed in `98d34008b`, and were checked on the VM on 7 Dec (row `2f1c159e`). **Unverified**: the `code-health` mount. The recreated servers' mount list would confirm it.

Trust-gate: settings `7b83cfb3e` (all four job switches written false); mounts `9e8539a3e` and `524c53924`, merged as `ceac5013e`; host part exit 0 on the VM; the mount seen inside both VM test containers on 14 Dec (row `f61c8ead`).

## Step 4: Check the hooks

**Run this step after steps 5 and 7.** Run the hook command step 2 printed (`src/scripts/install-git-hooks.sh --target <checkout> --chain-dir <Lupin checkout>/src/code_health/hooks`), or run the onboarder with `[PROJECT] --part host --checkout [CHECKOUT] --hooks`, which links them too. Tell every session that shares the checkout first: the hook applies to their next commit.

It links the standard pre-commit and pre-push hooks. **The pre-push chain is a placeholder**: it prints that there is no pre-push gate and exits 0. Other hooks, such as a `reference-transaction` hook, are not part of this. A repo that tracks its own hooks folder is left alone: the installer prints the chain script (`src/code_health/hooks/pre-commit-chain.sh`) that the repo's own hook must call. Add that call in the target repo, in a commit of its own. lupin-mobile's start commit was the tip where it joined the standard hook set (commit `c4b38a1c8`).

The pre-commit hook lints staged Dart, Markdown and Python docstring lines, and refuses a new Python function or class with no docstring. The Python checks arrived on 7 Dec 2026 (Lupin `36a384a8f`).

**Done when**: a test commit in the target repo runs the chain, and its output shows the documentation check ran. If step 5 wrote a scope file, one such commit adds a dated line with a bare row id to `TODO.md` and passes. Then remove the test lines with `git revert`; do not reset a shared checkout.

Kernel: the hooks were linked on 6 Dec, and the same day's commit of `BUILD.md` was refused by the Markdown check, so the chain ran (`BUILD.md`, "Owed to planning", item 3). At that date the hook had no Python check, so the kernel added its own unit test, `src/uhw_kernel/tests/test_docstring_gate.py` (kernel commits `96d1765`, `de58779`). It runs Lupin's linter and counts missing docstrings, and a finding fails the unit tests.

Planning-is-prompting: linked on 31 Dec. Its session-end commit `140583b` passed with Markdown warnings. A docstring in capitals, committed in a throwaway detached worktree, was refused. That test leaves nothing to revert: remove the worktree.

## Step 5: Classify the markdown pages, if any are records

Only if the repo has pages that are records rather than references, such as `TODO.md` and `history.md`. Write the scope file named in step 2, giving each such page its class. Use `src/conf/markdown-scope.txt`, the kernel clones' path, unless the repo has its own place for settings. A line is one class and one path, where the path is a `.md` file or a folder ending in `/`:

```text
# class  path
record   history.md
record   todo-archive/
warn     workflow/
```

The classes are `reference` (the default), `record`, `record-lines`, `warn` (findings printed, never refused) and `exempt`; their rules are in Lupin's `src/cosa/repo/doc_lint/markdown_scope.py`. **Commit the file before gating anything**: the gate reads it as the merge base has it, and a missing file makes every page a reference page.

**The triage owner decides here whether the repo's Markdown is gated at all.** In a mostly-Markdown repo, run step 7's measurement first. Pages nobody means to rewrite go in as `warn`. No single line covers a whole repo; this prints one `warn` line for every top folder and root page that holds Markdown:

```bash
git -C "[CHECKOUT]" ls-files '*.md' | awk -F/ '{ print ( NF > 1 ? $1 "/" : $1 ) }' | sort -u | sed 's/^/warn /'
```

A folder or root page added later is a reference page until it is listed.

**Done when**: the file is committed. Step 4's test commit proves it; without the file, a `TODO.md` line with a date and a bare row id is refused (the probe in commit `a1349a811`: 4 findings, exit 3).

Kernel: the scope file is the kernel repo's `src/conf/markdown-scope.txt` (`BUILD.md` as `warn`, the package's `docs/` as `record`), named by Lupin `89727f276`. It was needed because the hook refused the build log's own dated headings and row numbers. **Unverified**: a commit that passes with the file in place. A hook run on the next `BUILD.md` commit would confirm it.

## Step 6: Build the index

Run the vector refresh for the repo once by hand: the command its registry row names, or the script below. On the dev server, from any shell:

```bash
REUSE_VECTOR_REFRESH_ENV=~/.lupin/reuse-vector-refresh.env REUSE_VECTOR_REFRESH_ROOT=[CHECKOUT] "[LUPIN_ROOT]/src/scripts/reuse-vector-refresh.sh" --force
```

It builds the symbol index, writes purpose lines for the public definitions, then the vectors. **One model call covers 25 definitions**; `purpose jobs per hour` caps the calls, not the lines (lupin-mobile: 10). **A capped build waits, it does not exit**: past the cap it sleeps until an hour-old call drops out, and prints `waiting N s`. Allow about `calls / cap` hours, rounded up: 17 calls at 10 an hour take over an hour. Blank means no cap. Only folders named `tests` and the `index exclude files` patterns keep tests out (step 2).

**On the `claude` transport each call is a job submitted to `:7999`**, so the shell needs `LUPIN_TEST_INTERACTIVE_MOCK_JOBS_EMAIL` and `LUPIN_TEST_INTERACTIVE_MOCK_JOBS_PASSWORD`. The command above and the refresh row both read them from `~/.lupin/reuse-vector-refresh.env`, which the dev host already has. Where it is missing, a person with a `gcloud` login and `LUPIN_GCP_PROJECT_ID` set writes it with `src/scripts/lupin-vm.sh push-test-mock-login local` (not run for this guide).

On another host, run Lupin's `src/scripts/reuse-vector-refresh.sh --force` there, with `REUSE_VECTOR_REFRESH_ROOT` set to the checkout and `REUSE_VECTOR_REFRESH_PYTHON` to the Python from step 3 (runbook §4, lines 108–128). `--force` skips the once-a-day check. The repo's own `cron job … enabled` switches can stay off when you run the script: it reads only the Lupin-wide `reuse vector refresh enabled`. The command in the registry row is different. It goes through `job_run`, which reads the repo's switch and answers "switched off, nothing ran" (the kernel hit this on 6 Dec, `BUILD.md`).

1. **Before the run**, read the host's INI (not a container's copy) for the repo's `model transport` and purpose-writer model. Purpose records do not store the model name, so this is the only check of it. Also check `reuse vector refresh enabled` is `true`.
2. **The run**. Exit 0 means it ran. Exit 3: the Lupin-wide switch is off. Exit 4: another build holds the lock; wait and re-run. Exit 2: a missing credential or a worktree root.
3. **After the run**, read `[DATA]/reuse-review/refresh/vector-status.json`: `missing_purpose_lines` is 0, `stale` is false and `last_error` is null. The row count of `[DATA]/reuse-review/purpose-lines/purpose.jsonl` need not equal the number of searchable definitions (planning-is-prompting: 423 lines, 409 definitions). Tally its `writer_version` and read three lines at random. The Claude route writes `bounded-cc-1` and the AGY route `agy-1`. The other route's name means the wrong one ran, so stop and report it.

**Done when**: all four controls hold, run in the same environment (runbook §5, lines 130–142).

- `paths.index_readable( <checkout> )` is `True`.
- **Positive control**: `check_exists` on a need that a known definition meets returns that definition. Confirm with `grep` that the definition is in the checkout first. Call it through the server's wrapper, with the command below this list; the tool object itself cannot be called. Kernel: "admit a request against capacity and quota rows" should shortlist `uhw_kernel.admission.admit`.
- **Negative control**: a nonsense need ("render a pie chart as an SVG") gets no shortlist entry with `p_overlap` 0.5 or more. The answer is `UNCERTAIN_READ_SOURCE` with cause `NO_MATCH`, which is not an error. Read the cause: an empty shortlist with cause `CALL_FAILED` proves nothing.
- **No tests indexed**: `check_exists` hides tests by default, so read `[DATA]/reuse-review/index/[PROJECT]/current/symbols.jsonl` instead. Count files under a tests folder (expect 0), files named `test_*` (expect 0) and files under the source folder (expect close to the total). The last count proves the match can find something. With no tests folder the first count is 0 whatever was indexed.

The command for both controls. It is a paid Jev call. The shell needs the Jev key in `JEV_API_TOASTER`, and the two spending limits below. Without them the call answers `UNLEDGERED_RUN` and sends nothing. Take their values from the `env` of the registered `cosa-voice` server in `~/.claude.json` (50 and 64000 on the dev host):

```bash
cd "[LUPIN_ROOT]" && LUPIN_REUSE_JEV_PACK_SIZE=50 LUPIN_REUSE_JEV_TOKEN_CEILING=64000 PYTHONPATH=src .venv/bin/python -c 'import sys; from lupin_mcp import reuse_mcp_server as s; print( s._reuse_call( "check_exists_impl", sys.argv[ 1 ], sys.argv[ 2 ], language="py" ) )' "[CHECKOUT]" "<need>"
```

Both controls were run this way on the dev host for planning-is-prompting.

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

Planning-is-prompting (1 Jan 2027, row `fe75146b`), all four controls passed:
- The build exited 0 in 65 minutes with 424 vectors of each kind. Most of that was the wait at 10 calls an hour.
- Positive: "find detached worktree heads whose commits no branch contains" returned `orphaned_head_sweep.sweep` first, `p_overlap` 1.0 (receipt `49c8fa6beee90b37`).
- Negative: "render a pie chart as an SVG" answered `UNCERTAIN_READ_SOURCE`, cause `NO_MATCH`, with an empty shortlist (receipt `ebd9ff15a35379b8`).
- No tests: 409 definitions, all under `workflow/scripts`, none in a `test_*` file.

## Step 7: Burn down the docstring backlog (established repo only)

Do this before the documentation gate blocks. Otherwise the first merge is refused for rules the builders were never told about.

1. **Measure, on a named commit of the checkout the builders write in.** This command writes nothing and calls no model:

```bash
cd "[LUPIN_ROOT]" && PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m cosa.repo.doc_lint.backlog "[CHECKOUT]"
```

   It prints the commit it measured (marked when tracked files have uncommitted changes), the docstring and Markdown findings by rule, and the number of missing docstrings. Exit 0 means measured; exit 2 means it could not measure.

   - **Python** findings are docstring findings. **The linter cannot see a missing docstring**, so the command counts those separately.
   - **Markdown** counts too: at merge the documentation gate reads Markdown and Dart. It reads changed lines only, so an old finding blocks nothing until someone edits its line. The count ignores the scope file.
   - **Test files are outside the linter's scope** (`test_*`, `conftest.py`, and `tests` or `rnd` folders), so they are not in any count.

   An active build grows the backlog, so freeze the list on that commit. The kernel's builder checkout measured 1,135 findings in 67 of 70 files and 67 missing docstrings at `8d9aea8`, up from 1,051 a few days earlier (Lupin `io/tmp/2026.12.05-uhw-reuse-a1-vm-probe.md`).
2. **Rule once on citations.** If the repo's code cites its own decisions by number (D27 and so on), the `bare-ref` rule refuses them. The accountable manager (step 0) rules once on a citation form before rewrites start.
3. **Fix the mechanical rules** (`iso-date`, `dated-banner`, `tic`, `caps`, `glyph`), checking each edit changes docstrings only.
4. **Rewrite the rest** (`summary-length`, `sentence-length`, `preface-length`, `docstring-length`, `bare-ref`, `agent-imperative`, missing docstrings), file by file, on files the builders are not touching this stage.

**No command fixes the mechanical rules in another repo.** Fix them by hand or with a model. Lupin's `caps_fix` needs Lupin's word list inside the repo it edits, so it fails elsewhere with `FileNotFoundError`. These commands check a batch, from `[LUPIN_ROOT]` with `PYTHONPATH=src`:

```bash
.venv/bin/python -m cosa.repo.doc_lint.burn_down lint      [CHECKOUT] [LUPIN_ROOT] ALL <file>...   # findings left
.venv/bin/python -m cosa.repo.doc_lint.burn_down missing   [CHECKOUT] <base sha> --zero <file>...  # docstrings left
.venv/bin/python -m cosa.repo.doc_lint.burn_down docs-only [CHECKOUT] <base sha> <source folder>/  # nothing else changed
```

`docs-only` refuses any untracked file and any change outside the folder you name (its default is the kernel's), so run the batch in a clean worktree. A model rewrite of one file is `python -m cosa.repo.doc_lint.burn_down_rewrite <model> <file> <findings> <out> src/cosa/repo/doc_lint/burn_down_rules.txt`, started in a folder outside any git repo (read from the code; not run, it is a model call).

**If a model writes the docstrings**, check each answer twice. Accept it only when the linter finds nothing in it and an AST comparison shows no code changed. Then have a second pass compare each new docstring with the old text and the code, because a docstring can lint clean and still be wrong.

Lupin has these checks as modules, `src/cosa/repo/doc_lint/burn_down.py` and `burn_down_rewrite.py` (commit `7bd591eb4`), with a worked brief in `src/rnd/v0.2.6/2026.12.09-maria-agy-burn-down-brief-rev-2-3.md`.

**Done when**: the command reports zero docstring findings and zero missing docstrings at a named commit, with no `not counted` line. Markdown is cleared, or classed `warn` in step 5. That commit is the natural start commit for step 9.

Kernel: done, but not by the brief. The builder's persona fixed the docstrings directly through AGY (`gemini-4-neon-low`), so the planned batches never ran (Lupin `history.md`, session of 12 Dec).
- Package code: 633 fixed at `5e7b987`. The second pass found 18 real errors, fixed at `038a63c`.
- Test files: 2,338 fixed at `8c9798b`. The second pass found 31 real errors, fixed at `f0cb4ab`.
- Unit tests passed (1,520) after each. Source: `BUILD.md`, entry 2026-12-06 12:52.
- A clean clone on the VM showed 0 findings at `c760920`, against 1,135 at `8d9aea8` (row `b6f06600`).
- A file copied verbatim from another repository is exempt from the docstring rule (kernel `src/rnd/v0.0.1/03-builder-loader.md`, Rick's ruling 9 of 9 Dec).
- Step 2 above, the citation rule: Rick ruled "name it in words, with the file path" (row `b6f06600`).

## Step 8: Make the builders search first

Change the repo's own build instructions (its `CLAUDE.md`, plan template and builder loader; with no loader, `CLAUDE.md` alone) so that:

- before a plan step writes a new definition, the author runs the plan-time check in `workflow/plan-review.md` §4 and writes an outcome line with a real receipt and search id;
- `unindexed` and hand-marked "unsearched" lines are no longer accepted for code inside the index;
- every new or changed docstring follows Lupin's docstring standard;
- the reviewer runs the reuse-reviewer skill at review time. It lives in Lupin, at `.claude/skills/reuse-reviewer/SKILL.md`, and a session in another repo does not list it: tell the reviewer to read that file and follow it.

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

**Make these later changes by hand.** The onboarder refuses to write the settings of an onboarded repo a second time. In Lupin's `src/conf/lupin-app.ini`, edit `external repo [PROJECT] merge gates` and `external repo [PROJECT] reuse merge gate since`, and commit. `docstring-presence` also needs `index source dirs`; with it blank the gate refuses to run.

**Submit the gate job** from the Lupin checkout, with the test-account variables of step 6, once `venue_idle` allows. The `:8000` server reads the INI once per process, so after changing `merge gates`, restart it when idle. The start commit is read fresh by each gate run (both read from the code, not run):

```bash
PYTHONPATH=src .venv/bin/python src/scripts/submit-test-suite.py --test-types all \
    --repo [PROJECT] --repo-ref <sha> --repo-base <branch>
```

**Ranges to prove each gate.** Make each commit in a throwaway detached worktree of the target repo, never pushed. Pass its sha as `--repo-ref` and its parent's sha as `--repo-base`, so the range is that one commit. A bad commit needs `git commit --no-verify`, because the hook would refuse it; a person does that. None of these was run for this guide.

| Gate | Bad commit: refused | Good commit: passes |
|---|---|---|
| `doclint` | A line with a word in capitals for emphasis, on a reference page | The same line in plain words |
| `docstring-presence` | A new function under `index source dirs` with no docstring | The same function with one |
| `reuse` | A new function with a docstring and no outcome line | A commit from a reviewed plan, with its outcome, `RULING` and `SEARCHED` lines |

`reuse shortlist since` is optional. When set, a searched line added after that commit must name a candidate from its receipt's shortlist (commit `34c4c0ade`).

The gates run through Lupin's per-repo gate job (`src/cosa/agents/test_suite/repo_gates.py`, `run_gate`) on port 8000. The reuse gate reads the call log under the fleet data root, so the `:8000` server needs the `reuse-review` mount from step 2. The host-only rule for `reuse` (`HOST_ONLY_SUITES` in `src/cosa/agents/test_suite/job.py`) covers Lupin's own suite, not another repo's gate job.

**Listing a gate does not run it.** Neither standard git hook runs the reuse gate, so a merge into the repo's working branch is not checked. Someone has to submit the gate job before the merge to main. Write into the onboarding's store row who does that. Run it after the first few reviewed plans as well, or refusals pile up unseen. On the kernel, 438 definitions had no outcome line by the time anyone ran it over the whole range (17 Dec).

A second host's `:8000` server needs the clone mounted read-write and the call log mounted read-only, or the gates have no code and nothing to judge against (row `2f1c159e`).

**Done when**: for each gate, one known-bad change range is refused and one good range passes.

Kernel: the settings are on. `merge gates = doclint,reuse`, and `reuse merge gate since = 471ae65`, the clone's head on the day it was set, because a blank value reports all the old code (Lupin `98d34008b`). The list has no `docstring-presence`, so Python docstrings are checked at commit, not at merge. A refused range is confirmed: from `471ae65` to `a9c65c4`, 438 new definitions have no outcome line. No kernel range is known to pass: stages 4, 5 and 7 are all refused (step 8). A run over the first plan whose review carries all three kinds of line would be the passing case.

Lupin, run on 17 Dec against its real call log: `cb91987af..5a60f7a2c` was refused (3 definitions with no outcome line), and `cb91987af..c3fb6ccce`, the same work with its lines, passed. The passing range was refused again with an empty call log, so the pass depends on real receipts (the five answers, point 4).

## Step 10: Schedule the daily jobs

A person, never a seat, installs the cron lines. The command writes every Lupin cron line, not only this repo's, so read the difference first:

```bash
cd "[LUPIN_ROOT]" && PYTHONPATH=src .venv/bin/python -m lupin_mcp.cron_generate --diff
cd "[LUPIN_ROOT]" && PYTHONPATH=src .venv/bin/python -m lupin_mcp.cron_generate --install
crontab -l | grep "[PROJECT]"
```
 This schedules the four rows step 2 copied: the duplicate check, the wiki librarian, the vector refresh and the shadow audit. **The shadow audit spends tokens and stays off** until a person sets its limits and switches it on, after its cron line is installed. Each has a switch, `cron job <job>-[PROJECT] enabled`, written `false` in step 2. Switch a job on only after who pays is decided (step 0) and step 6 has passed. The vector refresh line also needs `REUSE_VECTOR_REFRESH_ENV` (step 6).

Only a person switches a job on: a hook refuses a seat's edit (row `f61c8ead`). On a second host, check three things before trusting the schedule:

- **Which config block each cron line reads.** Flip the switch in that block, or the job logs "switched off" (rows `4cd01b02`, `f61c8ead`).
- **What the jobs need on the host.** The kernel's duplicate check needed a Python with `requests`, Node with `npm ci` in the Lupin checkout, an `agy` version Lupin has listed, and a judge model name `agy` knows (row `2f1c159e`).
- **The wiki librarian needs a capability page.** Without one, a one-host run writes its switch off even with `--switches on`.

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
