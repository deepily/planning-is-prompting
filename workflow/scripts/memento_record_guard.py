#!/usr/bin/env python3
"""
Block writes that would truncate, orphan or misplace a memento record (PreToolUse hook).

    A convention carried by a command is a rule the moment someone does not run the command.

`memento_io.py` makes the destructive write impossible only for those who run it. A bare
`Write` call bypasses it, so this hook is the only thing acting on that path. Throughout:

    - deny Write or Edit to a memento record that already exists (truncation, mutation).
    - deny Write that creates a memento record (the create refusal).
    - deny Write or Edit to any memento path, record or pointer, that is not at its repo's
      canonical slot (the canonical-slot check).
    - allow Write or Edit to a canonical pointer path: overwriting a pointer destroys
      nothing, and the pointer is rewritten on every memento write.
    - allow everything else; a guard that blocks everything is an outage.

Record paths (immutable): <any>/io/mementos/<name>-<8 hex>.md,
<any>/.claude-memento-<name>-<8 hex>.md and <any>/.claude-memento-<8 hex>.md.
Pointer paths (writable): <any>/io/mementos/<persona>.md, <any>/.claude-memento-<persona>.md
and the retired flat <any>/.claude-memento.md.

Protocol: the tool call arrives as JSON on stdin. Exit 2 blocks and feeds stderr to the
agent, exit 0 allows, any other exit is a non-blocking error.

Known gaps:
  1. It fails open: missing, unparseable or absent from settings, the write proceeds. So it
     is the third layer, and the mirror and record/pointer split do not depend on it.
  2. It only sees Write and Edit. Bash creates and deletes records freely.
  3. The record pattern cannot tell a date from a session id, since digits are hex:
     `arnold-20260721.md` reads as a record and is refused. CREATE_DENIAL names the
     dotted-date form already in use.

The settings matcher must be "Write|Edit". With "Write" alone, the Edit branch never runs
while the config looks guarded, which is worse than no guard. `memento_io.py` writes with
python's open() through Bash, so this hook never fires on it.
"""
# The hook is not a backstop for a failed mechanism. It acts on the path where the mechanism is
# never invoked, and that path is real: María wrote io/mementos/maria-35446389.md with a bare Write
# call, no /plan-memento, no script, and it landed.
#
# Labels used in older rows and tests: F1 is the create refusal, F5 the canonical-slot check.
#
# What this file used to say, in the list above: "Allow a Write to a memento record path that does not
# exist (a new record is fine)." The code did exactly that and said so. The coverage was inverted: it
# blocked the one recoverable act (Write/Edit onto an existing record, where the operator still holds
# the content) and permitted the silent ones. A docstring that documents a hole as a design decision
# stops the next reader checking it. Recorded rather than deleted, because that is the finding.
#
# Why the create hole was the worst (F1, María, 2026-07-21): a raw Write that creates a record lands
# a file with no mirror and no pointer. It looks written, git status says nothing (it is gitignored),
# `resolve` still names the previous record, and the next `git clean -xdf` takes it. `memento_io.py
# write` picks every path itself and lands all three surfaces or fails loud.
#
# F1 narrows this hole and does not close it: `cat > io/mementos/x-1af4b598.md` issues no Write/Edit
# call. The denial text says so, deliberately: a guard that lets its user believe the door is locked
# when one hinge is off is worse than one that names the hinge.
#
# F1 has no prefix carve-out. A `rescued-` exemption was proposed, approved and killed within ten
# minutes on 2026-07-21. Its premise, that a rescuer has no session to run `write` as, is false:
#   printf '…' | memento_io.py write --persona "rescued maria" --session-id 35446389 --slot io
#   -> exit 0, record + mirror + pointer + sha parity, pointer at rescued-maria.md
# slugify() already gives the name the convention wants. The exemption would also have re-opened the
# class F1 closes: a carve-out grants orphans (no mirror, no pointer), and a 33-file rescue batch was
# queued behind it. An exemption stops being narrow when it becomes the bulk path. If a rescue batch
# trips the post-game gate, `--no-post-game "<reason>"` stamps the reason into the record.
# Lesson: approving a carve-out on a plausible mechanism claim, without running the sanctioned path,
# is how a hole gets sanctioned. The mechanism was verified present, not verified working.
#
# Why the wrong place is invisible (F5, store row af0c5700): a Write to `io/mementos/<slug>.md` from
# a subdirectory creates its parents and succeeds at <repo>/src/cosa/rest/io/mementos/, which nobody
# reads. On 2026-07-20 a crew memento was reported written and was absent from the canonical slot.
#
# The immunity claim that sat here is struck (2026-07-21): "memento_io.py is immune (it resolves via
# git rev-parse --show-toplevel), so this too is only reachable on the bypass path." Both halves were
# wrong. --show-toplevel answers "which tree am I in", so from a linked worktree memento_io wrote to
# <worktree>/io/mementos/: the wrong-place hole through the sanctioned verb. Fixed in find_repo_root
# by the --git-dir vs --git-common-dir discriminator (repos on --git-common-dir, trees on realpath).
# Measured: 6 worktrees on lupin, 2 already prunable under /tmp, so a record there is deleted twice
# over having reported success both times.
#
# F1 asks "is this the sanctioned verb?"; F5 asks "is this the sanctioned place?". A misdirected
# pointer is as invisible as a misdirected record, and F1 never sees pointers, by design.
#
# F5 resolves relative paths against payload["cwd"], never os.getcwd() (Rio, before it shipped): the
# hook's cwd is not the agent's, so os.getcwd() would allow the exact write that filed the bug and
# block legitimate ones, while passing every criterion written with absolute paths. Every path is
# normalized (normpath + realpath) before matching. Also Rio's, reproduced against the shipped guard:
# <repo>/io/mementos/../mementos/rio-abcd1234.md named an existing record and exited 0, because the
# segment before mementos/ is `..`, not `io`.
#
# Two destructive tools: Write truncates a record; Edit mutates it and silently leaves the
# out-of-repo mirror stale. The one amendment path is `memento_io.py amend` (appends, re-mirrors and
# re-points in one call). The matcher lives at settings.json:57.
#
# A Bash `rm` matcher was considered and cut (2026-07-21): `git clean -xdf`, the documented
# nine-record catastrophe, has no `rm` token. The deletion vector has its own row.
#
# The root pointer went per-persona at 00fac2b (2026-09-02), so both live pointers are per-persona and
# the flat name is read-only legacy. is_record_path returns False for .claude-memento-maria.md and
# .claude-memento-mr-radio.md, and both record forms still match; verified by execution.

import hashlib
import json
import os
import re
import subprocess
import sys

# The first-line marker `memento_io.py` stamps on every POINTER it writes. Duplicated here
# rather than imported because this hook must run standalone, from any cwd, with no package
# on the path — and it is pinned by a test that fails if the two ever drift apart.
POINTER_MARK = "<!-- MEMENTO POINTER"

# AN UNRESOLVABLE COLLISION, HANDLED IN THE DENIAL TEXT RATHER THAN IN THE PATTERN — do not
# reach for a regex fix (Rio found it, Mr. Radio ruled, María overturned the first ruling,
# 2026-07-21). DIGITS ARE HEX, so `[0-9a-f]{8}` matches an 8-digit DATE: a file named
# `io/mementos/arnold-20260721.md` classifies as a RECORD, and F1 therefore refuses to create
# it even though it is not a record at all.
#
# BOTH TIGHTENINGS ARE WORSE THAN THE COLLISION, and the second is worse in the direction that
# matters:
#
#   "require >=1 non-digit hex char in the sid8"  -> breaks ALL-DIGIT session ids (~2.3% of
#       them) and breaks them SILENTLY: a real record classifies as not-a-record, so F1 waves
#       the orphan straight through. That trades a LOUD FALSE-BLOCK for a SILENT FALSE-ALLOW,
#       on the exact path this build exists to close.
#   "anchor on session-id shape"                  -> does not separate them. A date is 8
#       digits; a sid8 can be 8 digits. Genuinely indistinguishable by pattern.
#
# SO THE DISPOSITION IS ACCEPT-AND-PIN, and the escape is the collision's own property:
# `short_sid()` accepts `20260721` BECAUSE it is valid hex, so a seat that wants that exact
# filename passes the eight digits AS the session id and `write` emits it byte-identically,
# with a mirror and a pointer. The refusal is a nudge onto the sanctioned verb, not a wall.
#
#     memento_io.py write --persona "arnold" --session-id 20260721 --slot io
#     -> io/mementos/arnold-20260721.md   EXIT 0   (executed, not reasoned)
#
# TWO INTERMEDIATE RULINGS WERE WRONG HERE AND BOTH DIED TO EXECUTION — recorded because the
# corrections are worth more than the conclusion. (1) "the refusal has no satisfiable
# alternative, so `write` cannot help" — false, the probe above. (2) "list the DOTTED-date form
# as the escape" — false twice over: `slugify` eats dots so `write` cannot emit one, AND the
# dotted form is POINTER-shaped, so F1 never fired on it in the first place. Listing it would
# have implied a refusal that does not exist and sent a future author hunting a workaround for
# nothing. A stale claim, authored fresh, inside the fix.
#
# CREATE_DENIAL therefore names escape #1 and carries the dotted form only as a SCOPE NOTE.
# Pinned by a test that asserts the denial TEXT names the session-id escape, not merely that
# it denied.
RECORD_IO_RE   = re.compile( r"(^|/)io/mementos/[^/]+-[0-9a-f]{8}\.md$" )
RECORD_ROOT_RE = re.compile( r"(^|/)\.claude-memento-(?:[^/]+-)?[0-9a-f]{8}\.md$" )

# TWO PREDICATES, DELIBERATELY, BECAUSE THEY ANSWER TWO DIFFERENT QUESTIONS.
#
#   RECORD_*  answers "is this a RECORD?"      — NARROW, naming-based.   F1 (deny CREATE).
#   MEMENTO_* answers "is this a MEMENTO PATH?" — BROAD, location-based.  F5 (deny WRONG SLOT).
#
# Collapsing them is how F5 would inherit F1's blind spots, and the corpus says exactly how
# expensive that would be. Censused by Rio, 2026-07-21, `lupin/io/mementos/`: 215 files, of
# which 22 are record-shaped and 193 are not — and the 193 are overwhelmingly FREE-FORM, not
# the bare `<persona>.md` pointer shape anyone would code to:
#
#     buffer-delivery-builder-brief-2026.06.15.md
#     70cbff3e-focus-mode-prep.md
#     c121037b-pokecap-hold-fix-HELD-2026.06.16.md
#
# An F5 gated on "record regex OR bare-persona pointer" would therefore run on ~10% of its own
# surface WHILE ITS TESTS WENT GREEN — a rule that covers a tenth of what it claims is the
# precise failure shape this whole build exists to kill. So F5's predicate is ANY `.md` under
# an `io/mementos/` path segment (nested subdirectories included) plus the root-slot shapes.
# Being permissive about WHAT COUNTS AS A MEMENTO makes F5 stricter, never looser: it only
# ever decides WHERE a thing may be written, and that question is well-posed for every
# memento-shaped file regardless of how it is named.
MEMENTO_IO_RE   = re.compile( r"(^|/)io/mementos/.+\.md$" )
MEMENTO_ROOT_RE = re.compile( r"(^|/)\.claude-memento[^/]*\.md$" )

# Every tool that can change a file's bytes in place. `MultiEdit` is not present in this
# harness today; it is listed anyway because covering a tool that does not exist costs
# nothing, and NOT covering one that appears later costs a record.
MUTATING_TOOLS = { "Write", "Edit", "MultiEdit" }

# `git rev-parse` runs on the latency path of every Write, so it is gated behind the cheap
# regex above AND capped. A guard that hangs is an outage with extra steps.
GIT_TIMEOUT_SECONDS = 5

DENIAL = """⛔ REFUSED: `{tool}` on an EXISTING memento RECORD. A record is IMMUTABLE.

    {path}

`Write` TRUNCATES it. `Edit` MUTATES it and silently leaves the out-of-repo MIRROR stale — the
copy that exists to survive `git clean -xdf` would quietly stop matching the record. Both are
refused here. On 2026-07-13 a bare `Write` destroyed two irreplaceable records, by someone who
HAD the archive rule written down and was being careful at the time. A rule does not act.

THERE IS EXACTLY ONE WAY TO CHANGE A RECORD, AND IT IS NOT A RAW TOOL:

    python3 $PLANNING_IS_PROMPTING_ROOT/workflow/scripts/memento_io.py amend \\
        --persona "<persona>" --session-id "<session_id>" --slot <io|root>  < amendment.md

It APPENDS your amendment under its own stamp (it never rewrites what came before), re-syncs the
mirror, and regenerates the pointer — in ONE call, or it fails loud. Nothing to remember.

Writing a NEW memento instead?  Same script, `write` verb — it picks every path itself and
cannot overwrite anything, because your session_id makes the path unique:

    python3 $PLANNING_IS_PROMPTING_ROOT/workflow/scripts/memento_io.py write \\
        --persona "<persona>" --session-id "<session_id>" --slot <io|root>  < content.md

Do NOT go looking for another raw tool to get around this. There isn't one that is safe, and
that is the entire point: the safe act and the natural act are now the same act.

See planning-is-prompting -> workflow/memento-management.md section 3."""

CREATE_DENIAL = """⛔ REFUSED: `{tool}` CREATING a memento RECORD. Use the script — it is one line.

    {path}

A record written by a raw tool lands ALONE. No out-of-repo MIRROR, so `git clean -xdf` takes it
and nothing else has a copy. No POINTER, so `resolve` and every naive reader still name the
PREVIOUS record — your memento is on disk and invisible to the mechanism that reads mementos.
It is gitignored, so `git status` says nothing either. It looks written. On 2026-07-20 exactly
that happened to a crew memento: reported written, absent where anyone would look for it.

    python3 $PLANNING_IS_PROMPTING_ROOT/workflow/scripts/memento_io.py write \\
        --persona "<persona>" --session-id "<session_id>" --slot <io|root>  < content.md

That ONE call writes the record, the mirror and the pointer, verifies record bytes == mirror
bytes by sha256, repairs .gitignore if needed, and fails LOUD and non-zero if any leg fails.
It picks every path itself — from the git toplevel, so it cannot land in the wrong directory —
and it CANNOT overwrite anything, because your session_id makes the path unique.

Your persona and session_id are already in this session's context from the Phase-A
get_session_info() call. There is no new information to gather.

⚠️ EVERY WAY THROUGH THIS REFUSAL, ENUMERATED — because a denial with no reachable alternative
   is an outage, not a guard. THE ANSWER IS NEVER A RAW TOOL. If `write` exits non-zero, do NOT
   read that as "the script won't let me, so I'll do it by hand": that lands the orphan this
   refusal exists to prevent. There is an escape for every case, and each is RECORDED rather
   than silent:

   1. GATED BY THE POST-GAME (exit 6, "owes a POST-GAME") -> run /plan-post-game, or, if a
      retro genuinely is not owed:
          --no-post-game "<reason>"
      The reason is written INTO the record, the mirror and the pointer. A fresh worktree or a
      gated session ALWAYS has a spellable way to record its state.

   2. YOUR FILENAME ENDS IN AN 8-DIGIT DATE (`arnold-20260721.md`) AND IS NOT A RECORD AT ALL.
      You have hit a known collision: DIGITS ARE HEX, so this guard cannot tell an 8-digit date
      from an 8-hex session id. THE SAME PROPERTY IS THE ESCAPE — pass the eight digits AS the
      session id and `write` emits the byte-identical filename, with a mirror and a pointer:

          memento_io.py write --persona "arnold" --session-id 20260721 --slot io
          -> io/mementos/arnold-20260721.md   (+ mirror, + pointer)

   3. RESCUING ANOTHER SEAT'S FRAGMENT? `write` already does this — `--session-id` is a FLAG,
      not your live session, so pass the RESCUEE's id and a "rescued <persona>" name:

          memento_io.py write --persona "rescued maria" --session-id 35446389 --slot io

      That lands record + mirror + pointer, exactly like any other write. A rescue does NOT
      need a raw tool, and there is no `rescued-` exemption in this guard — one was proposed on
      this premise, and the premise was false.

   4. GITIGNORE REFUSED (exit 4, "NOT gitignored") -> fix .gitignore. A memento git can see is
      a memento someone commits.

   5. THE RECORD IS ALREADY YOURS (exit 3, "already exists") -> it is immutable; use `amend`.

   SCOPE NOTE, NOT AN ESCAPE: a DOTTED-date name (`arnold-legacy-2026.07.19-220000.md`,
   `cheech-2026.06.30-0022-reviewer.md`) is POINTER-shaped — F1 never fires on it, so there is
   nothing to work around there. It is named here only so nobody goes hunting for a workaround
   to a refusal that does not occur.

⚠️ WHAT THIS GUARD CANNOT SEE, said plainly so you do not mistake it for a locked door: it fires
   only on Write/Edit tool calls. `Bash` never reaches it, so `cat > io/mementos/x-1af4b598.md`
   creates the same orphan and nothing stops you. This refusal NARROWS the hole; it does not
   close it. Routing around it via Bash is not a clever workaround — it is the identical defect
   with one more step, and no guard will catch it.

See planning-is-prompting -> workflow/memento-management.md section 3."""

UNMIRRORED_POINTER_DENIAL = """⛔ REFUSED: this POINTER path currently holds an UNMIRRORED RECORD.

    {path}

Overwriting a pointer destroys nothing — that is the whole premise of the record/pointer split,
and this guard allows it unconditionally. But the file sitting at that path right now is NOT a
pointer. It is RECORD content, hand-written straight to the slot, and it has NO out-of-repo
mirror. **Your write would be the last thing that ever happened to it.**

Store row a18bfec9, 2026-07-21: exactly this shape went unnoticed for EIGHT DAYS. A bare-slot
write leaves no pointer to notice and no mirror to compare against, so nothing reported it.

THIS IS NOT A REFUSAL TO WRITE HERE. It is a refusal to write here YET — preserve first:

    python3 $PLANNING_IS_PROMPTING_ROOT/workflow/scripts/memento_io.py migrate \\
        --repo {repo} --apply

That twins the current content under an immutable name and mirrors it, moving and deleting
nothing. Re-run your write afterwards and it will be allowed, because by then it destroys
nothing. Or skip both steps and land your content properly in one call:

    python3 $PLANNING_IS_PROMPTING_ROOT/workflow/scripts/memento_io.py write \\
        --persona "<persona>" --session-id "<session_id>" --slot <io|root>  < content.md

which writes a record, a mirror and this pointer, and cannot overwrite anything.

See planning-is-prompting -> workflow/memento-management.md section 3."""

SLOT_DENIAL = """⛔ REFUSED: memento write to a NON-CANONICAL location. This one is SILENT.

    you wrote to : {path}
    canonical    : {expected}

The `Write` tool creates parent directories, so a memento path that is RELATIVE
(`io/mementos/<name>.md`) lands under whatever the cwd happens to be. From a subdirectory that
succeeds, with no error, at a directory nobody reads. Store row af0c5700, 2026-07-20: a crew
memento reported written and was absent at the canonical slot — a slug write had matched the
NEAREST `io/mementos`, a real sibling directory, instead of the repo-root one.

The canonical slot is at the GIT TOPLEVEL of this file's own repo — `io/mementos/` directly
under it, or `.claude-memento*.md` directly in it. Worktrees and nested repos are fine: the
check is relative to the target's OWN toplevel, never to any one repo.

    Write to the canonical path above — or, better, do not pick paths by hand at all:

    python3 $PLANNING_IS_PROMPTING_ROOT/workflow/scripts/memento_io.py write \\
        --persona "<persona>" --session-id "<session_id>" --slot <io|root>  < content.md

That script resolves its target with `git rev-parse --show-toplevel` and is immune to this
entire failure mode.

See planning-is-prompting -> workflow/memento-management.md section 3."""

def is_record_path( path ):
    """
    Say whether `path` names a memento record (immutable) rather than a pointer.

    Requires:
        - path is a string filesystem path

    Ensures:
        - True iff path matches a record naming pattern (session-id suffixed)
        - False for pointer paths and every non-memento path
    """
    norm = path.replace( os.sep, "/" )
    return bool( RECORD_IO_RE.search( norm ) or RECORD_ROOT_RE.search( norm ) )


def is_memento_path( path ):
    """
    Say whether `path` names a memento at all, record or pointer, either slot.

    This is the cheap gate before the canonical-slot check's `git` subprocess: the hook
    runs on every Write.

    Requires:
        - path is a string filesystem path

    Ensures:
        - True for records and pointers, in the io slot or the root slot
        - False for every non-memento path
        - a superset of is_record_path()
    """
    norm = path.replace( os.sep, "/" )
    return bool( MEMENTO_IO_RE.search( norm ) or MEMENTO_ROOT_RE.search( norm ) )


def git_toplevel( path ):
    """
    Return the git top level of the repo that would contain `path`.

    A target that does not exist yet is judged from its nearest existing ancestor. A
    worktree resolves to the main repo: its `io/mementos/` is not a canonical slot.

    Requires:
        - path is an absolute filesystem path

    Ensures:
        - returns the realpath of the git top level containing `path`
        - returns None outside a git tree, with git missing or too slow, all of which mean
          allow upstream: this guard never blocks what it cannot resolve
    """
# Corrected 2026-07-21 (row af0c5700). This used to claim a worktree's --show-toplevel was "correct
# here: a worktree's io/mementos/ is its own canonical slot". Struck: it was no ruling, it entered as
# an incidental justification inside 929146d, a commit about guard-coverage inversion. On lupin that
# day there were six worktrees, two prunable under /tmp/claude-1001/.../scratchpad/. Tiffany caught it
# before either change landed alone, which would have left two contradictory definitions.
    start = path
    while not os.path.isdir( start ):
        parent = os.path.dirname( start )
        if parent == start: return None
        start = parent

    try:
        result = subprocess.run( [ "git", "-C", start, "rev-parse", "--show-toplevel" ],
                                 capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS )
    except ( OSError, subprocess.SubprocessError ):
        return None

    if result.returncode != 0: return None
    top = result.stdout.strip()
    if not top: return None
    return os.path.realpath( top )



def resolve_target( path, payload_cwd ):
    """
    Turn the call's `file_path` into the absolute path the write will land on.

    The agent's cwd comes from the payload, never `os.getcwd()`, since a relative path's
    verdict depends on it. `normpath` collapses `..` before any pattern sees the path.

    Requires:
        - path is the call's file_path, absolute or relative
        - payload_cwd is the agent's cwd from the payload, or None

    Ensures:
        - returns an absolute, normalized path
        - a relative path is resolved against payload_cwd when present
        - without payload_cwd, returns the path normalized but not resolved against any cwd
          (see resolve_is_reliable): guessing a cwd is how the defect is built
    """
# The canonical-slot check is won or lost here (Rio, before the code shipped). Measured with the
# payload held at the af0c5700 shape (cwd=<repo>/src/cosa/rest, file_path=io/mementos/foo-abcd1234.md):
#     hook cwd = <repo>                 -> resolves to the canonical slot, F5 says nothing
#     hook cwd = <repo>/src/cosa/rest   -> resolves to the decoy, F5 fires
# Same input, two answers. On the pointer path, which F1 is blind to by design, the first row is the
# bug unfixed under a green suite. Normalization matters too (Rio again):
# <repo>/io/mementos/../mementos/rio-abcd1234.md names an existing record and exited 0. It is pure
# string work, free on a hot path that runs on every Write.
    if os.path.isabs( path ):        return os.path.normpath( path )
    if payload_cwd:                  return os.path.normpath( os.path.join( payload_cwd, path ) )
    return os.path.normpath( path )


def resolve_is_reliable( path, payload_cwd ):
    """
    Say whether the target can be located, or only guessed.

    Ensures:
        - True iff the path is absolute, or a cwd was given to resolve it against
        - False for a relative path with no payload cwd, which means allow

    Allowing is deliberate. A relative path with no cwd could be the canonical slot or the
    decoy, and denying on suspicion would block legitimate writes. A guard that blocks
    correct work is an outage, and an outage gets disabled. The limit: if the harness stops
    sending `cwd`, the slot check silently covers absolute paths only. A test names it.
    """
    return bool( os.path.isabs( path ) or payload_cwd )


def canonical_slot_violation( abs_path ):
    """
    Say whether this memento is being written outside its repo's canonical slot.

    Requires:
        - abs_path is absolute, normalized and passes is_memento_path()

    Ensures:
        - returns None at the canonical slot, or when no answer is available (fail open)
        - otherwise returns the absolute canonical path, verbatim, so it can be pasted
        - io-slot mementos are canonical at <toplevel>/io/mementos/<repo-relative tail>
        - root-slot mementos (.claude-memento*.md) at <toplevel>/<name>
        - a worktree passes on its own root and a nested repo on its own top level: the
          check is relative to the target's repo
    """
# realpath is applied here, not in resolve_target, because it costs syscalls per path component and
# this runs only for paths the regex matched. Symlinks must be resolved on both sides: repos on
# `git --git-common-dir`, trees on `realpath`.
    real_path = os.path.realpath( abs_path )
    top       = git_toplevel( real_path )
    if top is None: return None                       # not in a git tree: ALLOW

    norm = real_path.replace( os.sep, "/" )

    # io-slot FIRST: a file living under an `io/mementos/` directory is judged by that
    # DIRECTORY's placement, whatever its basename happens to look like. The tail after
    # `io/mementos/` is preserved, so the canonical path this names is the SAME file in the
    # right place — nested subdirectories included, rather than flattened into the root.
    if MEMENTO_IO_RE.search( norm ):
        tail     = norm.split( "io/mementos/" )[ -1 ]
        expected = os.path.join( top, "io", "mementos", *tail.split( "/" ) )
    else:
        expected = os.path.join( top, os.path.basename( real_path ) )

    if os.path.realpath( expected ) == real_path: return None
    return expected


# THE DRIFT THAT LIVED IN THE CONTRACT BLOCK BELOW, and why this note is OUT here rather than
# inside the docstring. Until 2026-07-21 the `Ensures` block read "CREATES a record (F1, except
# the `rescued-` exemption)" and listed "a canonical `rescued-` create" among the ALLOW cases —
# describing a carve-out the code no longer had, in the edit whose entire purpose was removing
# it. Same mechanism as memento-management.md claiming "Unit-tested 13/13" about a file with
# zero tests. Found by a reviewer READING, twice: nothing could go red.
#
# THE SECOND FINDING IS WHY THIS IS A COMMENT NOW. The first fix quoted those dead sentences
# INSIDE the docstring as history — and a reviewer read the quotes as live contract and filed
# the drift again, correctly, off the line numbers. A Design-by-Contract block is the
# MACHINE-READABLE statement of behaviour; anything in it that is not current behaviour is a
# false contract no matter how it is labelled. History belongs beside the contract, never
# within it.

def content_is_a_record( tool_input ):
    """
    Decide from the bytes to be written whether a create is a record (refuse) or a pointer.

    Content, not filename, decides: an invented record name and a pointer `<persona>.md`
    are identical as strings. Identity is the file's first line, as `is_pointer_file` uses.

    Requires:
        - tool_input is the call's `tool_input` dict (any shape; never trusted)

    Ensures:
        - False when `content` is absent, not a string or empty: unjudgeable, so allow
        - False when the first line starts with POINTER_MARK, a legitimate pointer
        - True otherwise: memento-shaped bytes under a name the record pattern misses, the
          orphan this closes
        - never raises
    """
# Row c260f8fe. The create refusal asks "is this a record?" by a narrow naming pattern, so a memento
# written under an invented name sailed through. Measured in one session, two seats, same intent:
#     clayton-16d6b7ec.md                      conforming -> refused; he used the script
#     2026.07.21-extra-2-c44ab9da-memento.md   invented   -> never fired; no pointer, no mirror,
#                                                            gitignored, so git clean takes it
# Deviating from the convention got past the check. Directory membership is the property and the
# filename is only the spelling. memento_io.py solved this long ago and this reuses its rule.
# A payload with no readable content is a shape the hook cannot judge, so it declines to.
    content = ( tool_input or { } ).get( "content" )
    if not isinstance( content, str ) or not content:
        return False
    return not content.lstrip().startswith( POINTER_MARK )


def is_pointer_file( path ):
    """
    Say whether the file identifies itself as a pointer on its first line.

    A bare-slot record and a real pointer live at identical paths; only the bytes differ.

    Requires:
        - path is an absolute filesystem path

    Ensures:
        - True iff the file exists and its first line starts with the pointer marker
        - False on any read error; the caller reads False as "cannot confirm", never as
          "confirmed record"
    """
    try:
        with open( path, encoding="utf-8", errors="replace" ) as fh:
            return fh.readline().startswith( POINTER_MARK )
    except OSError:
        return False


def destroys_the_last_copy( abs_path ):
    """
    Say whether overwriting the canonical pointer here destroys a record's last copy.

    Requires:
        - abs_path is absolute and already classified as a canonical pointer path

    Ensures:
        - True only when all three of these hold:
            1. the target exists: a write onto nothing destroys nothing.
            2. it is not a pointer: overwriting a real pointer destroys nothing.
            3. it has no byte-identical mirror: a mirrored overwrite is recoverable.
        - False whenever anything cannot be resolved (no git top level, unreadable file,
          path outside the repo): fail open
    """
# Store row a18bfec9, then 1dd41cde (Tiffany, 2026-07-21). This used to return 0 unconditionally, "a
# canonical pointer: allow, always". That is right for a real pointer, since Layer 2 rewrites it on
# every memento write and a blanket refusal would break memento_io.py. But io/mementos/<persona>.md is
# a pointer path, not necessarily a pointer file: a memento hand-written there put record content in
# it, and the next write destroyed it. That was the eight-day defect, which nothing reported.
# On the lupin corpus of 2026-07-21 this fires on none of the 7 residual bare slots, because
# remediation mirrored them all. It guards the next unmirrored one.
    if not os.path.exists( abs_path ):     return False        # (1)
    if is_pointer_file( abs_path ):        return False        # (2)

    top = git_toplevel( abs_path )
    if top is None: return False

    try:
        rel = os.path.relpath( abs_path, top )
    except ValueError:
        return False
    if rel.startswith( ".." ): return False                    # outside its own repo: unresolvable

    mirror = os.path.join( os.path.expanduser( "~" ), ".claude", "mementos",
                           os.path.basename( top ), rel )
    if not os.path.exists( mirror ): return True               # (3) present, not a pointer, no mirror

    try:
        with open( abs_path, "rb" ) as a, open( mirror, "rb" ) as b:
            return hashlib.sha256( a.read() ).digest() != hashlib.sha256( b.read() ).digest()
    except OSError:
        return False


def main():
    """
    Judge one tool call.

    Ensures:
        - exits 2 for a Write, Edit or MultiEdit onto an existing record
        - exits 2 for any Write that creates a record, with no exemption
        - exits 2 for any memento write, record or pointer, to a non-canonical slot
        - exits 0 otherwise, including a canonical pointer write, other files and tools,
          paths outside git, relative paths with no cwd and malformed input
    """
    try:
        payload = json.load( sys.stdin )
    except ( json.JSONDecodeError, ValueError ):
        return 0

    tool = payload.get( "tool_name" )
    if tool not in MUTATING_TOOLS: return 0

    tool_input = payload.get( "tool_input" ) or {}
    path       = tool_input.get( "file_path" )
    if not path or not isinstance( path, str ): return 0

    # The AGENT's cwd, from the payload. Never os.getcwd() — see resolve_target.
    payload_cwd = payload.get( "cwd" )
    if not isinstance( payload_cwd, str ): payload_cwd = None

    abs_path = resolve_target( path, payload_cwd )

    # The BROAD predicate gates the expensive work: this hook runs on EVERY Write, and
    # `git rev-parse` is a subprocess. Everything else in the universe leaves here.
    if not is_memento_path( abs_path ): return 0

    # F5 BEFORE F1, deliberately. A misdirected NEW record trips both, and the operator needs
    # to be told WHERE it should have gone — which is also the only message the POINTER case
    # can ever get, since F1 is blind to pointers.
    if resolve_is_reliable( path, payload_cwd ):
        expected = canonical_slot_violation( abs_path )
        if expected is not None:
            print( SLOT_DENIAL.format( path=abs_path, expected=expected ), file=sys.stderr )
            return 2

    # A CANONICAL POINTER PATH — allowed, but no longer UNCONDITIONALLY, and no longer on a
    # CREATE. Two guards below; if neither fires, this still returns 0 exactly as it always did.
    if not is_record_path( abs_path ):
        if destroys_the_last_copy( abs_path ):
            print( UNMIRRORED_POINTER_DENIAL.format(
                path=abs_path, repo=git_toplevel( abs_path ) or "<repo>" ), file=sys.stderr )
            return 2
        # F1b — THE FILENAME HOLE (row c260f8fe). F1 above asks "is this a RECORD?" using the
        # NARROW naming pattern, so a memento written under a name that does not match the
        # convention was never seen as a record at all and fell to this branch, where a
        # non-existent target destroys nothing and returned ALLOW.
        #
        # ⇒ DEVIATING FROM THE CONVENTION BOUGHT YOU PAST THE CHECK. Being unusual was the one
        #   thing that defeated it. Measured, same session, two seats, same intent:
        #     clayton-16d6b7ec.md                       CONFORMING   -> refused, used the script
        #     2026.07.21-extra-2-c44ab9da-memento.md    INVENTED     -> guard never fired;
        #                                                              record on disk, NO pointer,
        #                                                              NO mirror, and io/mementos
        #                                                              is gitignored
        #
        # THE ROW'S OWN FIX, ADOPTED VERBATIM: **directory membership is the property; filename is
        # the spelling.** A rule about spelling is satisfied by respelling.
        #
        # ⚠️ WHY REFUSING A *CREATE* HERE DOES NOT BREAK LAYER 2 — the objection this branch's
        #    original ALLOW existed to answer. Layer 2 rewrites the pointer on EVERY memento
        #    write, so blocking pointer writes would be an outage. But a rewrite acts on a file
        #    that EXISTS; this arm fires only when the target does NOT. And `memento_io.py`
        #    writes with python's own `open()` via Bash, issuing no Write/Edit tool call, so the
        #    sanctioned pointer write never reaches this hook at all (stated in this module's
        #    docstring and verified there, not assumed). There is no legitimate raw-tool CREATE
        #    of a canonical memento path — record or pointer.
        if not os.path.exists( abs_path ) and content_is_a_record( tool_input ):
            print( CREATE_DENIAL.format( tool=tool, path=abs_path ), file=sys.stderr )
            return 2
        return 0

    if os.path.exists( abs_path ):
        print( DENIAL.format( tool=tool, path=abs_path ), file=sys.stderr )
        return 2

    # F1 IS ABSOLUTE. There is no prefix carve-out here, and there was one for about six
    # minutes on 2026-07-21 — see the module docstring for why it died. Nothing to widen.
    print( CREATE_DENIAL.format( tool=tool, path=abs_path ), file=sys.stderr )
    return 2


if __name__ == "__main__":
    sys.exit( main() )
