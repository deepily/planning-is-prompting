# Plan Review (Fitness + Ownership Gate)

**Purpose**: Two-pass quality gate for implementation plan documents, run **before any code is written**. Pass 1 enforces design-completeness (every step implementable by a competent-but-unfamiliar engineer without asking clarifying questions). Pass 2 enforces ownership-language clarity ("done" never claimed without AI-executed verification). A short REUSE pre-pass runs first to catch accidental redundancy.

**When to use**: **Mandatory for every plan DOCUMENT, regardless of pattern.** The trigger is the existence of a plan document, not the pattern that produced it — if `/p-is-p-01-planning` yielded a plan doc, that doc enters this gate before code is written. An investigation that produces no plan document has nothing to gate and is **out of scope by construction, not by exemption**. The gate then **dispatches by size (§4a): ≥ 2 reviewable sections → the cascade; otherwise → the critique branch.** The gate fires **between `/p-is-p-02-documentation` and code writing** — it is the doc-quality bar that the global `DOCUMENTATION-FIRST PROTOCOL` ("docs before code") doesn't impose on its own.

**For large plans (≥2 sections)**: consider `/plan-review-cascaded` — a parallelized 5-session wrapper that cascades plan sections through this skill's three passes in pipeline fashion (1 author + 3 reviewers + 1 manager-as-filter). Spends compute on inter-session DMs to save user attention; only foundational-severity findings escalate to the user. The cascaded skill REUSES this skill's rubric semantics (REUSE pre-pass / Pass 1 Fitness / Pass 2 Ownership-Language Audit) per-section instead of plan-wide. See `plan-review-cascaded.md` and `src/rnd/2026.05.17-cascaded-plan-review-pipeline.md` for the design.

**Origin**: Pattern lifted from Lupin v0.1.7 CJ Flow async multi-lane milestone (`<lupin>/src/rnd/v0.1.7/2026.04.23-cj-flow-async-multi-lane/05-` and `/06-`). Phases 1–3 of that milestone landed cleanly with no rework rounds attributable to ownership or completeness gaps in the design docs. Note: the originating Lupin pass-order was Adversarial→Fitness; PIP swapped to Fitness→Ownership-Audit (renamed from "Adversarial" on 2026-05-15 — see §3 and the rename plan at `src/rnd/2026.05.15-plan-review-rename-drop-adversarial.md`).

> **⚠️ SEQUENTIAL EXECUTION MANDATE (NON-NEGOTIABLE)**: The three passes — REUSE pre-pass (§4), Pass 1 Fitness (§5), Pass 2 Ownership-Language Audit (§8) — MUST run **strictly sequentially in that order**. Each pass must fully close (findings delivered, gate cleared, Resolution Loop converged) before the next pass begins. **Parallel execution is PROHIBITED**: do NOT spawn multiple `Agent` (subagent) tool calls in a single message to run two or three passes concurrently; do NOT split the prompts across simultaneous sessions; do NOT invoke them in any tool-call batch that fires them in parallel. The pass-ordering rationale in §3 is load-bearing — running them in parallel discards every benefit of the ordering and re-introduces the exact failure modes the gate was designed to prevent (wording polish on text fitness-resolution would have deleted; ownership analysis on a structural skeleton that REUSE would have dissolved). If you find yourself about to issue a single message containing multiple `Agent` invocations covering more than one pass, **STOP** — that is the failure mode this mandate names.
>
> **Exemption: the cascade (§4a).** The ban above governs an ordinary review (the §4a critique branch) run by one session over one plan. A plan routed to `/plan-review-cascaded` (two or more reviewable sections) is exempt from the "no simultaneous sessions" clause, because that command is built to run several seats at once: an Author, three stage reviewers and a Manager. What the cascade may do: work **different sections** at the same time, so one reviewer is on section A while another is on section B at a different stage. What still holds inside it, per section: the three stages run in order (Usability/Reuse, then Viability/Gap, then Ownership-Language, each carrying the rubric of the corresponding pass here), and a stage does not start on a section until the previous stage has closed on it. Two reviewers never work the same section at different stages at once, and the exemption does not cover fanning out `Agent` subagent calls inside a single session. The user gates at §6 and §9 do not fire per pass in the cascade; the Manager filters findings and escalates to the user only on the documented triggers (`plan-review-cascaded.md`, `plan-review-cascaded-parallelism.md` §4.2).
>
> **⚠️ NOT A SECURITY REVIEW**: Pass 2 (Ownership-Language Audit) hunts ownership-language gaps and test-execution hand-offs — places where "done" could be claimed without AI-executed verification, or where work is silently snuck onto the user. It is **NOT** a software-security review, threat model, or OWASP-style attack-surface audit. If you find yourself flagging path-traversal, manifest-tampering, Unicode-bypass, input-sanitization, or attack-surface findings, you are running the wrong pass — software-vulnerability discovery is a separate, out-of-scope concern. The word "adversarial" was retired from this gate's nomenclature on 2026-05-15 precisely because it pulled sessions into OWASP threat-model semantics. See `src/rnd/2026.05.15-plan-review-rename-drop-adversarial.md` for the rename rationale.
>
> **⚠️ Conversation Mode Awareness**: this gate has **non-negotiable user-decision pauses** at §6 (Gate 1, post-Fitness), §9 (Gate 2, post-Ownership-Audit), and §11 (Layer-3 Design Concerns). When `conversation_mode_active=true`, every pause is a voice gate.
>
> **Brevity mandate at gate sites**: NEVER read the findings table aloud row-by-row. The spoken `notify()` carries a 1–2 sentence headline ("Pass 1 found 7 fitness gaps, mostly around dispatcher routing — table is in your terminal"); the full table goes to the `abstract` parameter and the terminal reply. Same for Pass 2 ownership findings, and same for Layer-3 challenges (speak the headline, full justification stays in `abstract`). Use `priority="high"` on every blocking call — voice is the only channel reaching the user. Full spec: `cosa-voice-integration.md` §Conversation Mode → "TTS Response Brevity Mandate".

---

## 1. Hierarchy of Anchors

The review enforces a **three-layer anchor stack**. Findings reference the layer they challenge; only Layer 3 has a "Design concerns" override path.

| Layer | What lives there | Override policy |
|-------|------------------|-----------------|
| **Layer 1: Global rule** | `~/.claude/CLAUDE.md` `TEST OWNERSHIP MANDATE` ("user is never a tester"); `DOCUMENTATION-FIRST PROTOCOL` | **Non-negotiable.** No surface lane. Findings that conflict with Layer 1 fix the docs, not the rule. |
| **Layer 2: Project anchor (optional)** | `00-working-contract.md` instantiating Layer 1 for a specific milestone (test-layer enumeration, gated user involvement, cannot-execute rule) | **Non-negotiable** when present. Same policy as Layer 1. Skip Layer 2 if the milestone has no executable work (Pattern 2/5 research/design plans). |
| **Layer 3: Milestone anchor** | `01-design-review.md` §3 (or `03-decisions.md`) — numbered+dated decisions like `Q1`–`Q7 FROZEN YYYY-MM-DD` | **Challengeable via "Design concerns" lane.** Findings that challenge Layer 3 are surfaced (not silently overridden) and require explicit user decision before review continues. |

**Rule**: Every finding from Pass 1 or Pass 2 names which layer it challenges. Layer 1 / Layer 2 findings produce wording fixes. Layer 3 findings produce either a wording fix OR a "Design concerns" entry that pauses the review until the user decides.

---

## 2. Prerequisites

The review's greps are **blind without doc conventions**. Verify these before invoking:

1. The doc-set was created via `/p-is-p-02-documentation` (Pattern A/B/C structure).
2. Conventions established per [`p-is-p-02-documenting-the-implementation.md` §"Doc Conventions for Plan-Review Compatibility"](p-is-p-02-documenting-the-implementation.md):
   - **Convention 1**: working-contract document (optional but recommended)
   - **Convention 2**: decision-anchor format (numbered + `FROZEN` dated)
   - **Convention 3**: `EXECUTOR: AI / HUMAN <reason>` tagging on every verification step
   - **Convention 4**: `TBD` and `Open sub-question N:` markers for explicit unresolved questions
   - **Convention 5**: "Manual E2E" semantics (means "not-yet-automated", NEVER "human does it")

If any convention is missing, the review is calibrated wrong: stop and amend the docs first, or log a skip-with-reason in `00-index.md` so the affected pass exempts the missing convention. Convention 4 is what Pass 1 (Fitness) greps depend on; Conventions 3 and 5 are what Pass 2 (Ownership-Language Audit) greps depend on.

---

## 3. Pass Ordering: Fitness Before Ownership-Audit — and Strictly Sequential

**The order is deliberate**: REUSE pre-pass → Pass 1 (Fitness, design completeness) → Pass 2 (Ownership-Language Audit, executor language).

**Strictly sequential — never parallel**: each pass must fully close before the next begins. "Fully closed" means findings delivered, the user gate cleared, approved fixes applied, and the Resolution Loop's convergence re-grep returns zero new hits. **Spawning multiple `Agent` (subagent) tool calls in a single message to run two or three passes in parallel is PROHIBITED**, as is splitting the prompts across simultaneous sessions or any other concurrent-execution dodge. The user gates at §6 and §9 only function in a serial pipeline; running passes concurrently silently bypasses them. If a competent-but-impatient agent thinks it can save wall-clock time by parallelizing, the answer is no — the pass-ordering argument below explains why (and the user has explicitly observed this failure mode in practice). The one exemption is the cascade (§4a), which parallelizes across sections and stays strictly sequential within each; see the exemption note under the mandate at the top of this file.

**Why this order**: structural gaps invalidate ownership analysis. If half the plan is `TBD` or has missing steps, polishing test-ownership wording on the present half is premature — those steps may be deleted, redesigned, or substantively reworked at fitness-resolution time, and the wording analysis is wasted. Pass 1 (Fitness) hardens the structural skeleton; Pass 2 (Ownership-Language Audit) then polishes the executor language on text that is stable.

**Counter-argument considered**: ownership errors can also "invalidate" completeness analysis — a step saying "user verifies X" passes a completeness check when it shouldn't, because the step fundamentally violates Layer 1. The mitigation is that Pass 2 catches these as ownership violations after Pass 1 closes — they don't escape, they're just deferred to the pass specialized for that failure mode. The reverse failure (wording polish on text about to be deleted) has no such mitigation in the alternative ordering, which is why fitness-first wins on net.

**REUSE stays first**: REUSE findings can dissolve entire "new" components, which would invalidate BOTH fitness AND ownership analyses on those components. Cheapest, most-impactful filter first.

**Empirical note**: the originating Lupin v0.1.7 milestone ran what it called "adversarial-first" (its Pass 2 was the same ownership-language check now called Ownership-Language Audit in PIP) and landed cleanly. PIP swapped to Fitness-first based on the structural-gaps argument above, and on 2026-05-15 renamed Pass 2 from "Adversarial" → "Ownership-Language Audit" because the old name pulled sessions into OWASP threat-model semantics. Both orderings remain defensible on signal grounds; if a future milestone shows the swap regresses signal, this rationale is the place to revisit.

---

## 4a. Dispatch: Cascade or Critique

> **This section runs BEFORE the passes below.** It routes the plan document; §4–§8 are what the chosen route then executes. (Numbered `4a` because it is the branch taken *into* the pass sequence, not a fourth pass.)

Every plan document that reaches this gate is routed by **SIZE, not by pattern**:

| Shape | Route | Why |
|---|---|---|
| **≥ 2 independently-reviewable sections** | `/plan-review-cascaded` | Reviewer attention is the binding constraint; sections pipeline. |
| **Otherwise (single-section / small)** | **The critique branch (below)** | One plan, one adversary. |

### The critique branch

**SPAWN ONE CRITIC SEAT.** While skeleton crew is on (`manager-autonomy.md` §2) nothing is spawned: a peer manager acts as the critic. While it is off, spawn the seat. The branch is not a different procedure you run on yourself — it exists to supply a **SECOND PERSON**. **Self-critique does not satisfy this branch.** A session that reviews its own plan has produced zero other-seat checks, which is the exact gap this dispatch was added to close.

**The critic receives**: the plan document, and the standing mandates it must honor.
**The critic's mandate** is the Reviewer charter already in force ([`swe-team-roles.md`](swe-team-roles.md) § Reviewer): *adversarial review — you try to refute, not rubber-stamp.* Nothing new is created here; the charter is applied one phase earlier, to a spec instead of a diff.

### 🔑 THE BAR (non-negotiable)

The critique MUST produce ONE of:
- **(a)** a refutation of **≥ 1 specific claim** in the plan, **CITED** to the claim it refutes; or
- **(b)** a written **ACCOUNT** of what was attacked and why it held — what they tried to break, how they tried, and why it survived.

**AN ACCOUNT, NOT A VERDICT.** *"Looks good"* is a **contract violation, not a pass.** A clean critique is one you *tried and failed* to break, and the account is the evidence that you tried.

> **An account whose only method is reading is not an account. State what you RAN, not what you considered. A receipt shows the work happened; it does not show the work bore on the claim. The reader is the check on relevance.**

**Both sentences are load-bearing, and the second is the residual stated where the rule is.** The first closes the vacuous account (*"I read it and it seemed fine"* is not a method). The second is the part that is **not solved**: a receipt can be real, re-runnable, and bear on nothing — a command that counts headings in this very section is genuine and establishes nothing about the plan. **No mechanism here forces relevance; the reader does.** This is stated inside the bar rather than in a footnote because *an unresolved judgment inside a confident frame becomes a resolved one* — the next reader would otherwise inherit a bar they believe is closed.

> **Why the bar is the feature**: without it, *"reviewer glanced, looks good"* is **a check that cannot fail** — a control whose passing state is indistinguishable from its own absence. The branch would then certify plans while measuring nothing.

### 📌 THIS BAR IS NO LONGER PLAN-REVIEW-SCOPED (Rick, 2026-07-21 — `79cf5c2c`)

**The 0% figure was never a fact about plan review. It is a fact about READING** — ten-plus failures, three seats, one day, none found by reading, including four the critic seat authored and read back. Canonizing it in one tier left every other *"I looked at it and it seems fine"* on the board accepting the exact method the lesson disqualifies.

It now binds, **stated at each tier's own surface rather than as one global sentence somebody has to remember applies to them**:

| tier | where it is stated |
|---|---|
| plan review | **here**, §4a (origin) |
| code review | [`swe-team-roles.md`](swe-team-roles.md) § Reviewer |
| cascade stage handoffs | [`plan-review-cascaded-common.md`](plan-review-cascaded-common.md) § Light-review gate |
| reap sign-offs | [`post-game.md`](post-game.md) § 3.5.2 |
| memento review / rehydrate | [`memento-management.md`](memento-management.md) § element 9 |

**Doc review has no separate surface** — a reviewed doc enters this gate, so §4a already is it. Recorded so the absence reads as checked rather than forgotten.

**The cost objection is closed by measurement, not argument**: **~24s** for one heavy-form account, with one demonstrated catch in its first application. ⚠️ **Carry the scope boundary with the number** (per `0c7c6779`): that is account-WRITING for a claim whose runs were already done, measured **once**, **in this tier**. It is the measured cost of the FORM — not of the bar in any tier it was just widened to.

⚠️ **`ec8defde` is not precedent against this.** It addressed M1 build-plan precision, not review rigor; the seat who cited it that way **retracted the citation himself** — *"a true claim buying coverage it does not have."* Whatever the argument for narrowing the bar later is, it must be made on its own merits.

---

## 4. Pre-pass: REUSE Detection

**Why first**: REUSE findings can dissolve "new" components entirely (a proposed helper turns out to already exist). Running this before Pass 1 means Pass 1 reviews the post-correction surface, not prose that's about to be deleted.

**The prompt** (paste verbatim into a fresh-context session targeting the doc-set):

```
We are about to implement {{MILESTONE_NAME}}. Before reading the docs for
fitness or ownership review, do a REUSE PRE-PASS.

Read every plan doc in {{PLAN_DOC_PATHS}}. For each "new" thing the plan
proposes (helper, primitive, queue, emitter, rate-limiter, route, schema,
fixture, anything), actively grep {{CODEBASE_ROOTS}} for prior art before
accepting it as new. Do NOT skip the grep. The most common silent failure
mode of AI-authored plans is missing existing helpers.

For each new-thing, run the reuse check (below), then output one row:

| New thing the plan proposes | Need sent | Candidates read (file:line) | Verdict | Outcome line |

Verdicts (pick exactly one):
- reuse-as-is        — existing code already does what the plan needs
- extend-existing    — extend the named existing function/class
- genuinely-new      — after reading every candidate, nothing does the
                       job; name the difference

The reuse check, per new-thing:
1. Write the need: what the code would do, not what it would be called.
2. If the reuse tools are installed (in Lupin: `check_exists`,
   `record_search`, `fetch_similar`), call the lookup (`check_exists`)
   with the need, the language, and `root` set to the target repo's
   tree whenever you are not resident in that repo. Keep the receipt
   id, the verdict and any cause.
3. Run the tool's plain-text search (`record_search`) on that receipt
   every time, adding three to six identifier words you would expect
   existing code to use. Pass the same `root`. Keep its search id.
4. Read the source: the top-rated candidate first, then the rest of the
   shortlist, then what the search found.
5. Rule, and write the outcome line in the last column.

Reading the answer:
- A shortlisted candidate is a lead, not a match. Expect most of the
  shortlist to be look-alikes. Never rule on a score.
- "Uncertain, read the source" means the tool does not know. It never
  means nothing exists.
- A failed lookup (the tool hit a limit or a call failed) still counts.
  Cite its receipt, record the cause, run the search, and decide from
  the source, as for any uncertain answer.
- Send the need itself where the tool takes one. A lookup on a nearby
  existing symbol does not send the need, so the row says so.
- An empty or short shortlist is not "nothing exists" either.
- genuinely-new needs the candidates read and the search cited. It is
  never ruled on a shortlist, a score or an uncertain answer alone.

If no reuse tool is installed, or the tool refuses this repository,
grep {{CODEBASE_ROOTS}}, read what grep finds, and write `unindexed` in
both id positions of the outcome line.

If the lookup could not check reuse at all (it answers
`NOT_LUPIN_TREE`, `KEY_UNREADABLE` or `INDEX_STALE`, or this session
has no reuse tools), put this line above the table, once per repository
and status, and in a cascade DM it to the Manager as soon as you see it:

REUSE NOT CHECKED :: <repo path> :: <status, or TOOLS_ABSENT> :: <cause in plain words> :: this is not "no duplicates found" :: setup: planning-is-prompting → workflow/code-health-onboarding.md

DO NOT fix anything yet. Deliver the table. Wait for my confirmation.
After I review, I'll tell you which findings to apply.
```

**The reuse tools and their order**: the tools are Lupin's reuse search, exposed as MCP tools: `check_exists` (the lookup; sends the need, returns a receipt id, a verdict and a shortlist), `record_search` (the plain-text search on that receipt; returns a search id) and `fetch_similar` (what an existing or newly written symbol resembles; use it on each new definition in a diff). Every seat that runs a reuse check follows the same order, and a document that tells a seat to check for reuse names these tools and points here:

1. `check_exists( need, language, root )`: the need in your own words, `language` (`py`, `ts`, `dart` or `all`; there is no default), and `root` set to the target repo's tree **whenever the seat is not resident in that repo**. Without `root` the tool searches the repo your session runs in and answers about the wrong code. Keep the `receipt_id`.
2. `record_search( receipt_id, extra_terms, root )`: every time, with three to six identifier words you would expect existing code to use. Keep the `search_id`.
3. Read the source of every shortlisted and nearest candidate. A score is not a reading.
4. Write the `REUSE-OUTCOME` line below, citing the receipt and the search id. For a definition already written, `fetch_similar( entry, language, root )` is the lookup, and it also returns a receipt.

A seat that skips the tools has not run the check, whatever its grep found: in the cascade-opl-remediation review the Stage 1 seat used them only after the manager told it to, and then cited three receipts and three search ids. Where the tools are not installed, or refuse the repository, the fallback below applies.

**When the lookup could not check reuse**: some failures mean the repository or the seat is not set up for the lookup, so no comparison against existing code was made. Whoever asked for the review has to hear that, because an empty shortlist from such a call otherwise reads as a clean result. Take the status from the tool's own answer: `causes` on `check_exists` and `fetch_similar`, `error` on `record_search`.

| Status | Say it in these words |
| --- | --- |
| `NOT_LUPIN_TREE` | the reuse tools do not cover this repository: it is not registered or has no built index. Check `root` first, because a wrong path gives the same answer |
| `KEY_UNREADABLE` | the reuse tools cannot read the model key, so no candidate was judged |
| `INDEX_STALE` | the index could not be built or brought up to date, so nothing was compared |
| `TOOLS_ABSENT` (our word; no tool says it) | this session has no reuse tools |

1. **Write the notice**, once per repository and status. It starts the pre-pass table or the section's review, and never replaces the outcome lines:

   ```text
   REUSE NOT CHECKED :: <repo path> :: <status> :: <cause in plain words> :: this is not "no duplicates found" :: setup: planning-is-prompting → workflow/code-health-onboarding.md
   ```

2. **Get it to whoever requested the review.** In a cascade the seat DMs it to the Manager, who passes it on (`plan-review-cascaded.md` §6.6). In a single-session review it goes at the top of the report.
3. **Still check by hand.** Grep, read what grep finds, and write the outcome line. A position the tool gave no id for holds `unindexed`; with `NOT_LUPIN_TREE` or `TOOLS_ABSENT` both do. With `KEY_UNREADABLE`, `record_search` still runs: cite both ids.
4. **Never write that no duplicates were found.** Write what was searched by hand and that the reuse lookup did not run.

A repository the tools do cover gets none of this: no notice, and the order above as written. The other causes (`CALL_FAILED`, `BUDGET_SPENT`, `NO_MATCH` and the rest) are ordinary uncertain answers, handled by "Reading the answer" in the prompt. `LANGUAGE_REQUIRED` and `BAD_SEARCH_KEY` are mistakes in the call: fix it and call again.

**The outcome line**: every check ends in one line that ties the lookup to what the plan decided. A script can read it, so outcomes can be counted later.

```text
REUSE-OUTCOME <receipt id> :: <search id> :: REUSED <symbol> | EXTENDED <symbol> | WROTE_NEW <difference> :: <plan path>#<step>
```

- The plan author writes it when the step is planned. The implementer confirms it, or writes a second line, when the code lands, so a plan that said `REUSED` and shipped new code shows both.
- `WROTE_NEW` takes any text that does not contain ` :: `. There is no fixed list of reasons.
- Where the tool sends nothing for a definition it refuses, the receipt position holds `excluded`. Where the code is outside the tool's index or repository, both id positions hold `unindexed`, and the reviewer challenges the line.
- A receipt with no outcome line is a lookup nobody acted on.

**The exact grammar, where lupin's checker is the authority**: the template above is a shape, not the grammar. A repository that installs a checker is held to the checker's patterns. Lupin's are `STEP_PATTERN` and `OUTCOME_RE` in `lupin_mcp/reuse_outcome.py` and `RULING_RE` in `lupin_mcp/reuse_exit_gate.py`; when this text and those files disagree, the files win.

- **Receipt**: 16 lowercase hex characters, or `excluded`, or `unindexed`. **Search id**: `rs-` and 10 lowercase hex characters, or `unindexed`.
- **`REUSED` and `EXTENDED` take exactly one bare symbol** (no whitespace, and not a `::` token). Any reason text after the symbol makes the line fail. Put the reason in the ruling line.
- **`WROTE_NEW` takes the difference as free text** that does not contain ` :: `.
- **Step**: the plan path (no whitespace, no `#`), then `#`, then a section number, a dash and the step id (`#3-1`, `#12.3-D1`), or `diff` for a task row that has no plan. `#1` is refused.
- **Each receipt also needs a ruling line** in the review document: `RULING <id> :: DUPLICATE | EXTEND <symbol> | DISTINCT <text> :: reuse-receipt: <receipt> :: search: <search id>`. `<id>` is the id of the definition being ruled on, and the `:: search:` tail is optional. The ruling kind pairs with the outcome kind: `DUPLICATE` with `REUSED`, `EXTEND` with `EXTENDED`, `DISTINCT` with `WROTE_NEW`. A line that starts with `RULING` and does not match is refused, the same as a bad outcome line.
- **Each ruling also needs its `SEARCHED` lines** (`SEARCHED_RE` in the same file), with the same `<id>` as the ruling: `SEARCHED <id> :: <search id> :: <candidate> :: SAME_JOB | RELATED | UNRELATED :: <why>`. Write one for every candidate on the receipt's shortlist and one for every candidate the search named. If the search named none, write `SEARCHED <id> :: <search id> :: none :: <why>`. The merge gate refuses a ruling with no `SEARCHED` line. The one exception is a ruling that cites `unindexed` for code the index cannot hold.

One worked set (ids are made up; a real line cites ids from the tool's call log):

```text
REUSE-OUTCOME 0123456789abcdef :: rs-0123456789 :: EXTENDED cosa.repo.symindex.spec.IndexSpec :: src/rnd/example/plan.md#6-C5
RULING cosa.repo.new_thing.NewThing :: EXTEND cosa.repo.symindex.spec.IndexSpec :: reuse-receipt: 0123456789abcdef :: search: rs-0123456789
SEARCHED cosa.repo.new_thing.NewThing :: rs-0123456789 :: cosa.repo.symindex.spec.IndexSpec :: SAME_JOB :: it already reads the settings the step needs
SEARCHED cosa.repo.new_thing.NewThing :: rs-0123456789 :: cosa.repo.symindex.paths.index_readable :: UNRELATED :: it only says whether an index exists
```

**When the check is required**: the outcome lines are required from the day this text lands; an installed checker adds refusal, not the requirement. Where the repository installs a reuse tool and an outcome checker, every planning and coding decision goes through the check. The checker refuses a line that starts with `REUSE-OUTCOME` and does not match the format. It refuses a line whose receipt or search id is not in the tool's call log, with two exceptions. `excluded` passes when the log holds the matching refused call. `unindexed` passes the checker, because the log holds nothing to check it against, and the reviewer challenges it instead. A decision with no outcome line is refused. Where no checker is installed, write the lines anyway.

**Why every rule above exists**: lupin measured its checker on 1 and 2 Nov 2026. On 70 real requests, the median request had 7 wrong candidates rated 0.30 or higher, the shortlist line, and the best-rated wrong candidate's median rating was 0.95. The right answer was the top-rated candidate in 50 of the 60 requests where it was rated (lupin `io/write-ups/2026.11.02-judge-stage-a-reference-chloe.md`). Judged one pair at a time on 97 real labelled pairs, the judge rated 19 of 46 not-same pairs at 0.30 or higher, 41% (lupin `io/write-ups/2026.11.02-stage-c-results-chloe.md`). The index search never found 10 of 70 known answers (lupin revised plan §15.3), and the plain-text search on the request text alone found 1 of those 10 (a replay, 2 Nov). Design and rulings: this repository's `src/rnd/2026.10.01-cascade-reuse-check-via-code-index.md` §8.

**Three vocabularies**: the tool, this pre-pass and a code-review skill each name the same outcomes differently. This table maps them, so a receipt cited in a prior-art row needs no translation. The example names are lupin's `check_exists` verdicts and its reuse-reviewer skill.

| `check_exists` verdict | Section 4 prior-art label | Outcome line | Reuse-reviewer ruling |
| --- | --- | --- | --- |
| `REUSE` | `reuse-as-is` | `REUSED <symbol>` | `DUPLICATE` |
| `EXTEND` | `extend-existing` | `EXTENDED <symbol>` | `EXTEND <symbol>` |
| `UNCERTAIN_READ_SOURCE` | none yet: read the source first | whichever the reading supports | the reviewer rules only after reading the candidates |
| none: the tool never says it | `genuinely-new`, after reading | `WROTE_NEW <difference>` | `DISTINCT <why>`, after reading |

`check_exists` no longer answers `NEW`. A sweep that found nothing answers `UNCERTAIN_READ_SOURCE` with the cause `NO_MATCH`, and still names the nearest entries to read.

**After review**: apply approved findings as edits to the plan docs. Append a "Prior art referenced" section to `00-index.md` listing all `reuse-as-is` and `extend-existing` verdicts with their file:line pointers and receipt ids — this persists past the review and is useful at code-write time.

**Single-doc plans**: the REUSE pre-pass works on any doc shape, not just multi-doc Pattern A/B/C structures. It runs as part of this gate under the critique branch (§4a) — **there is no separate standalone command.**

> ⚠️ **`/plan-review-reuse` DOES NOT EXIST AND MUST NOT BE BUILT.** It was prescribed in three places and specified in detail in `.claude/commands/plan-review.md` as a sub-command, with worked examples — and was never invocable, because commands resolve one-file-per-command and no such file exists. **The dangling references were resolved BY THIS DISPATCH, not by minting the missing command.** This note is written here precisely so a later reader does not "fix" the absence by building it. *Specified, exemplified, and unreachable* is the failure shape; the spec is what made readers confident it existed.

---

## 5. Pass 1: Fitness-to-Implement Review (Design Completeness)

**What it hunts**: Places where the design isn't yet detailed enough for a competent-but-unfamiliar engineer to implement without asking clarifying questions.

**The prompt** (paste verbatim into the same session, after REUSE findings are resolved):

```
We are resuming work on {{MILESTONE_NAME}} on branch {{BRANCH_NAME}}.

Before you do anything, read these files IN ORDER. Do not skip. Do not
skim.

{{ANCHOR_FILES}}              # e.g., ~/.claude/CLAUDE.md TEST OWNERSHIP MANDATE
                              #       00-working-contract.md (if present)
{{DESIGN_ANCHOR_FILE}}        # e.g., 01-design-review.md (Q-N decisions)
{{PLAN_DOC_PATHS}}            # ordered list of phase design docs + execution logs

Your first task is NOT to implement. It is a FITNESS-TO-IMPLEMENT REVIEW
of those docs. Goal: find places where the design is not yet detailed
enough that a competent but unfamiliar engineer could implement it
without asking clarifying questions. {{ANCHOR_FILES}} are authoritative;
every other doc must conform to them.

For each finding, output one row:

| File | Line or section | Deficiency type | What's missing / ambiguous | Proposed fix |

Deficiency types to look for (8 total — REUSE was handled in the pre-pass):

- AMBIGUITY — a step that requires a judgment call the design doesn't
  specify (e.g., "handle errors" without saying how)
- COMPLETENESS — a sub-step mentioned in passing but not enumerated
  (e.g., "also update tests" without listing which)
- TESTABILITY — a step where you can't tell how success would be verified
- ORDERING — a step implicitly dependent on something earlier that the
  docs don't state
- DECISION TRACEABILITY — a design choice that doesn't trace back to a
  {{DECISION_ANCHOR_FORMAT}} decision in {{DESIGN_ANCHOR_FILE}} or to an
  anchor statement
- SCOPE — something declared in-scope but not designed, or designed but
  unclear which phase it belongs to
- RISK SURFACE — behavior the design is silent on that will matter at
  implementation time (error paths, edge cases, concurrency races beyond
  the ones already addressed)
- EXTERNAL DEPENDENCIES — a step that depends on an external
  system / API / file whose contract the design doesn't specify

Also explicitly propose an answer for each of these TBDs currently
flagged in the design docs (do not leave them open):

{{TBD_QUESTIONS}}

Run these greps and include them in your report:

    grep -rn "TBD\|confirm during impl\|decide at impl time\|tbd" {{GREP_TARGETS}}
    grep -rn "Open sub-question" {{GREP_TARGETS}}

DO NOT fix anything yet. Deliver:
(a) the findings table
(b) explicit answers to the {{TBD_QUESTIONS}} above
(c) a "Design concerns" section for anything that would warrant
    challenging a {{DECISION_ANCHOR_FORMAT}} decision (surface, don't
    silently override)

I'll review and decide which findings to resolve before Pass 2 begins.
```

**Output** (the prompt's deliverables: the findings table, the TBD answers and the raw output of the two greps):
- "Design concerns" section (mandatory in Pass 1, even if empty — say so explicitly)

---

## 6. Gate 1 (Non-Negotiable)

> **DO NOT fix anything yet. Deliver the findings table, the TBD answers, and the Design concerns section. Wait for my confirmation.**

This is the single most-violated rule of the technique. The temptation to apply "obvious" fixes immediately is exactly the failure mode the gate prevents. The user reviews findings, decides which to apply, then approves a fix pass.

**Anti-pattern**: AI volunteering "since these are obvious wording tweaks, let me just apply them and move on." The whole point of the two-pass structure is that the user keeps the decision authority over which findings to act on. Bypassing the gate turns the review into rubber-stamping.

**If the AI proposes to skip the gate**, the human-side response is: *"No. Findings only. I'll tell you which to apply."*

---

## 7. Resolution Loop

The Resolution Loop runs after each pass's gate clears with approved fixes. It applies identically to Pass 1 (Fitness) and Pass 2 (Ownership-Language Audit).

After the user approves specific fixes:

1. **Snapshot the pre-fix grep output** (the just-completed pass already produced this; save it as the diff baseline).
2. **Apply approved fixes** as edits to the plan docs. Apply only what the user approved.
3. **Re-run the same greps** the just-completed pass ran (Pass 1: TBD + Open-sub-question; Pass 2: Manual + EXECUTOR: HUMAN + bare-checkbox regex).
4. **Diff against the baseline**:
   - Pre-existing hits that were targeted by approved fixes should now be gone.
   - New hits should be zero. If a fix introduced a new flag (e.g., a Pass 1 fix added a new `TBD` marker, or a Pass 2 fix added an unjustified `EXECUTOR: HUMAN` line), the fix is incomplete — return to step 2.
5. **Convergence check**: when the diff shows zero new hits AND every approved fix is reflected, the loop closes.
6. Advance to the next stage:
   - If Pass 1 (Fitness) just closed → proceed to Pass 2 (Ownership-Language Audit).
   - If Pass 2 (Ownership-Language Audit) just closed → review complete; update idempotency marker per §12.

**Why this step matters**: without it, "resolved" is self-reported by the same agent that just generated the fixes — exactly the rubber-stamping failure mode the gates exist to prevent. The greps are cheap (seconds), objective, and falsifiable.

---

## 8. Pass 2: Ownership-Language Audit

**What it hunts**: Every place "done" could be claimed without the AI having actually executed verification, or where a reader would default to thinking "the user will do this step." This is **NOT** a software-security audit — see the top-of-doc "NOT A SECURITY REVIEW" banner. The audit hunts ownership-language gaps, not vulnerabilities.

**Context**: Pass 2 reuses Pass 1's working memory of the docs. Do NOT instruct the AI to re-read.

**The prompt** (paste after Pass 1 + Resolution Loop converge):

```
Now do an OWNERSHIP-LANGUAGE AUDIT of the same docs you read in the
previous pass. You do not need to re-read the docs — use the context
from the previous pass. Read them as a forensic auditor whose goal is
to find every place where you could plausibly claim "done" without
having actually executed verification yourself, or where a reader would
default to thinking "the user will do this step." {{ANCHOR_FILES}} are
authoritative; every other doc must conform to them.

This is NOT a security review. Do NOT flag path-traversal, input
sanitization, manifest tampering, Unicode bypass, or any other
attack-surface / threat-model concern. Software-vulnerability discovery
is out of scope. The audit hunts executor-tagging gaps and silent
hand-offs to the user, period.

For each finding, output one row in this table:

| File | Line | Problem | Proposed fix |

Specifically flag:

- Any verification/test step lacking an explicit `EXECUTOR: AI` or
  `EXECUTOR: HUMAN` tag (bare checkboxes and numbered items both count)
- Any `EXECUTOR: HUMAN` line without a same-line justification for why
  a human is required
- Any verb implying human action without a clear subject ("verify,"
  "confirm," "observe," "check," "inspect," "ensure") — each should be
  reframed as an AI assertion or an explicitly justified HUMAN step
- Any "Expected:" / "Confirm:" clause that reads like a user checklist
  rather than an AI assertion with a specific pass/fail criterion
- Any verification step the AI couldn't actually execute (requires a UI click,
  requires privileged access); also flag any step that needs a free GPU, because no test or
  job touches a GPU (`testing-baseline.md` § no test or job touches a GPU), so the step must go
  through the model service instead — flag these even if
  tagged EXECUTOR: AI, because the tag is a lie if execution is impossible
- Any place where sign-off is punted to the user without first requiring
  the AI to produce and report evidence
- Any residual "Manual E2E" / "manual E2E" / "manual test" language

Run these three greps as part of the review and include their outputs
in your findings:

    grep -rn "Manual\|manual" {{GREP_TARGETS}}
    grep -rn "EXECUTOR: HUMAN" {{GREP_TARGETS}}
    grep -rnE "^\- \[ \] [^E]" {{GREP_TARGETS}}

DO NOT fix anything yet. Deliver the findings table.

After the review, wait for my confirmation before proceeding. Code
implementation begins only after I have reviewed your findings and given
explicit go-ahead. Do not start any code edits, do not run any tests,
do not modify any of these docs, until I confirm.

One more constraint: if during the review you notice anything that would
also warrant a design change (not just a wording/tagging fix), flag it
separately in a "Design concerns" section below the findings table. The
{{DECISION_ANCHOR_FORMAT}} decisions in {{DESIGN_ANCHOR_FILE}} are the
frozen anchor; surface challenges to them, don't silently override.
```

**Output** (the prompt's deliverables: the findings table and the raw output of the three greps):
- (Optional) "Design concerns" section if Layer 3 challenges surface

---

## 9. Gate 2

Same shape as Gate 1:

> **DO NOT fix anything yet. Deliver the findings table. Wait for my confirmation.**

Then return to the Resolution Loop (§7) — apply approved fixes, re-run the three Pass 2 greps against the baseline, confirm convergence.

---

## 10. Termination Rule

The Resolution Loop can iterate. Terminate when **either** condition fires:

1. **Quality**: 0 new structural findings; only wording tweaks remain. ("Structural" = changes the meaning of a step or its ownership; "wording" = clarification that doesn't change behavior.)
2. **Count**: 2 full rounds completed. Stop regardless of remaining findings; log open issues into the `00-index.md` "Open follow-ups" section and proceed.

**Belt-and-suspenders**: the dual heuristic guards against quality-vs-count gaming. Count-based termination alone is gameable (one wide-impact finding splits into ten cosmetic ones). Quality-based termination alone leaves a pathology vector if the AI mis-classifies findings as "wording" to escape the loop. Both rules together close those holes.

---

## 11. Layer-3 Design Concerns: Closing the Loop

When a "Design concerns" entry surfaces in either pass, **the review pauses**. The flow is:

1. AI surfaces the concern with: which decision is being challenged (e.g., "Q3 in `01-design-review.md` §3"), what the challenge is, and what minimal change to the decision would resolve it.
2. **User decides**:
   - **Reject** — note the rejection in the design doc (keeps challenge history) and continue review.
   - **Amend** — re-open the design-anchor doc, add a new `Q-N+1` or amend an existing `Q-N`, **re-date the FROZEN line** to today's date, then continue review.
   - **Defer** — log to `00-index.md` "Open follow-ups" with explicit reason; concern parks until a named follow-up trigger.
3. Review resumes from the gate where the concern surfaced — not from the top.

**Anti-pattern**: parking design concerns to "phase-end retrospective." That's after code is written, which is exactly what plan-review exists to prevent. If a Layer 3 challenge is real, it gets resolved before code begins.

---

## 12. Idempotency & Re-Invocation

Plan-review is not a one-shot. As phases progress and docs evolve, the gate can be re-invoked.

**Idempotency marker**: `00-index.md` carries a `last-reviewed-at: YYYY-MM-DD (commit-hash)` line in its status block. Updated automatically at the close of each successful review.

**Re-invocation behavior**:
- If `last-reviewed-at` is older than the most recent `git log` modification of any plan doc → re-run is needed; proceed.
- If `last-reviewed-at` is current → AI prompts the user: *"Last review was on YYYY-MM-DD against commit X. Docs have not changed since. Re-run anyway?"*

**Partial re-runs**: the bundled `/plan-review` command supports `--from=<phase>`:
- `--from=reuse` (default if no flag) — full pipeline: REUSE → Pass 1 (Fitness) → Pass 2 (Ownership-Language Audit)
- `--from=fitness` — skip REUSE; start at Pass 1 (Fitness)
- `--from=ownership` — skip REUSE and Pass 1 (Fitness); start at Pass 2 (Ownership-Language Audit). **Hard-break rename 2026-05-15**: the old `--from=adversarial` flag was retired — there is NO backward-compat alias. Old scripts/aliases referencing `--from=adversarial` will fail loudly.

Use partial re-runs only when the user explicitly asserts the skipped passes are still resolved. The default is full pipeline.

---

## 13. Anti-Patterns

The gate violations above are each stated where they apply; one more is listed here:

| Anti-pattern | Why it's prohibited |
|--------------|---------------------|
| Collapsing Pass 1 + Pass 2 into one prompt | Each pass hunts orthogonal failure modes. Bundling loses signal. |

---

## 14. Cross-References

**Within PIP**:
- [`p-is-p-00-start-here.md`](p-is-p-00-start-here.md) — the gate fires after `/p-is-p-02-documentation` per the flowchart
- [`p-is-p-01-planning-the-work.md`](p-is-p-01-planning-the-work.md) — every plan document fires the gate; work that produces no plan document has nothing to gate
- [`p-is-p-02-documenting-the-implementation.md`](p-is-p-02-documenting-the-implementation.md) §"Doc Conventions for Plan-Review Compatibility" — the convention specs the review depends on (Conventions 1–5)
- [`plan-serialization.md`](plan-serialization.md) — plan-review runs on serialized plan docs, not on draft `~/.claude/plans/` files

**In `~/.claude/CLAUDE.md`**:
- `TEST OWNERSHIP MANDATE` — Layer 1 anchor for Pass 2 (Ownership-Language Audit; "user is never a tester")
- `DOCUMENTATION-FIRST PROTOCOL` — the gap plan-review fills (docs before code, but no quality bar on the docs)

---

## Parametrization Slots

The prompts in §4, §5, and §8 contain double-brace placeholders that per-project wrappers fill in. Reference table:

| Slot | Filled with | Used by |
|------|-------------|---------|
| `{{MILESTONE_NAME}}` | Human-readable milestone name (e.g., "CJ Flow async multi-lane") | REUSE pre-pass, Pass 2 |
| `{{BRANCH_NAME}}` | Active branch (e.g., `wip-v0.1.7-...`) | Pass 1 intro |
| `{{ANCHOR_FILES}}` | Ordered list of Layer 1 + Layer 2 files (e.g., `~/.claude/CLAUDE.md` + `00-working-contract.md`) | Pass 1, Pass 2 |
| `{{DESIGN_ANCHOR_FILE}}` | Layer 3 file (e.g., `01-design-review.md`) | Pass 1, Pass 2 |
| `{{DECISION_ANCHOR_FORMAT}}` | The format used (e.g., "Q1–Q7 frozen 2026-04-23" or "D1–D5") | Pass 1, Pass 2 |
| `{{PLAN_DOC_PATHS}}` | Ordered list of all plan docs to be reviewed (phase designs + execution logs) | REUSE pre-pass, Pass 1 |
| `{{CODEBASE_ROOTS}}` | Source-tree paths to grep for prior art (e.g., `src/cosa/ src/lupin_app/`) | REUSE pre-pass |
| `{{GREP_TARGETS}}` | Doc directory the greps run against (e.g., `src/rnd/v0.1.7/<milestone>/`) | Pass 1, Pass 2 |
| `{{TBD_QUESTIONS}}` | Numbered enumeration of currently-flagged TBDs in the docs (per-milestone, fills at invocation time) | Pass 1 |

Per-project skill wrappers at `<project>/.claude/skills/plan-review/SKILL.md` (out of scope for this canonical doc; tracked separately) auto-discover most of these (anchor files via well-known paths, plan docs via target-directory enumeration, greps via the directory itself) and inject the project-specific tags and the decision-anchor format. `{{TBD_QUESTIONS}}` is the only slot that's per-milestone and must be enumerated explicitly at invocation.

---

## Origin Artifacts

The two source prompts in Lupin (kept as historical artifacts; canonical version is this file). Both files are headed `[DONE, DO NOT REEXECUTE]` and parametrized to one specific milestone; this canonical doc is the abstract version, and per-milestone wrappers fill in the slots:

- `<lupin>/src/rnd/v0.1.7/2026.04.23-cj-flow-async-multi-lane/05-adversarial-review-prompt.md` — historical Lupin Pass-2 instance (filename preserved for archival fidelity; PIP renamed the equivalent pass to "Ownership-Language Audit" on 2026-05-15)
- `<lupin>/src/rnd/v0.1.7/2026.04.23-cj-flow-async-multi-lane/06-fitness-review-prompt.md` — Pass 1 (Fitness) instance

---

## Version History

Full history: `docs/version-history/plan-review.md`.
