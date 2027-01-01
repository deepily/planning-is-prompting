#!/usr/bin/env python3
"""
Write and read mementos, so no step of saving one is left to an agent's memory.

Workflow: workflow/memento-management.md.

  * `write` makes the record, its mirror outside the repo and the pointer in one call
  * an existing record path is refused, so a record cannot be overwritten
  * the gitignore is repaired if a record would leak into git
  * any failed leg exits non-zero, so a record never lands unmirrored, except a kernel
    persona's, whose mirror only the kernel writes
  * `write --slot root` refuses when a crew ran and no post-game exists;
    `--no-post-game <reason>` escapes and is recorded in the record

The post-game gate does not cover every seat. A worktree-isolated or freshly cloned
seat is ungated, so do not read its silence as coverage of crewed work. It only measures
text, so any document of similar length passes. The source comments list the limits.

Exit codes:
    0   success.
    1   adopt: misuse refusal; resolve: no record found.
    3   write: a record already exists, and records are immutable.
    4   write: post-write verification found a divergent mirror.
    5   write: verification found a problem; sync: the mirror differs;
        adopt: the record's bytes changed, a data-integrity failure.
    6   post-game gate owed (write, amend).
    7   amend: --session-id does not own the resolved record.
    8   amend: you have not written a record of your own yet.
    9   amend: --allow-foreign-record does not apply on the `root` slot.
    10  adopt: would move the pointer back to an older record.
    11  the pointer does not name the newest record for this persona.
    12  write, amend: the session id could not be confirmed against the seat's bridge;
        --allow-foreign-session-id escapes.
    13  write, amend: no identity: `LUPIN_PERSONA_ID` is unset or not eight hex digits, and
        there is no session bridge.

Under the kernel, `LUPIN_PERSONA_ID` is the id, ahead of the bridge, and the stamp reads
`persona_id=` instead of `session_id=`. `LUPIN_MEMENTO_MIRROR` is the mirror folder of this
repository. Only the kernel writes it: with `LUPIN_PERSONA_ID` set, no verb writes the mirror.
"""

# Why nothing is left to memory: a written rule to archive a slot before overwriting it did not
# stop two irreplaceable records being destroyed. A committed memento is written less honestly,
# so records stay out of git (Rick's decision).
#
# What the post-game gate does not cover. Rely on it for what the docstring lists and nothing more.
#
# 1. It arms only on `--slot root`. That is by design: a worker owes a retro deposit, not a
#    post-game. `--slot` is required and a bare call exits 2, so the ungated slot is never
#    selected by omission.
# 2. Its evidence does not travel. Arming reads other seats' records in `io/mementos/`, which
#    is gitignored (see REQUIRED_IGNORES), so a clone or `git worktree add` finds no crew, never
#    arms and writes at exit 0 in silence. Measured 25 records in the working repo and none in a
#    fresh worktree of the same commit. Rick's ruling: this hole is open and is not being fixed.
#    Reading the task store instead does not work: a post-game leaves no queryable row. That was
#    measured for the `plan` rows and the `gate` class, not every class or repo. Committing the
#    crew records would put handoff notes in history for good. Having a post-game file a row puts
#    a human step in front of the evidence, which is the failure the gate exists to catch.
# 3. The content floor cannot recognise a retrospective. A 1,130-byte design doc with no
#    retrospective content passes. A required marker is guessable and a required section list
#    becomes boilerplate, so no cheap remedy is known.
#
# Points 2 and 3 are on different sides. Whether a found retro counts is an evidence question;
# whether the gate asks at all is an arming question, and arming is Rick's to rule.
#
# Layout, per repo (`repo_root` is `git rev-parse --show-toplevel`):
#
#     slot=io    record   io/mementos/<persona>-<sid8>.md          immutable
#                pointer  io/mementos/<persona>.md                 mutable, regenerable
#     slot=root  record   .claude-memento-<persona>-<sid8>.md      immutable
#                pointer  .claude-memento-<persona>.md             mutable, regenerable
#                legacy   .claude-memento.md                       read-only, transitional
#     mirror     ~/.claude/mementos/<repo>/<record path relative to the repo root>
#
# The mirror keeps the repo-relative path, so a restore is a copy back and the slots cannot
# collide. The pointer is a full copy of the record behind a pointer header. It is not a symlink,
# because a write through a symlink destroys the record. It is not a one-line stub, because a
# plain reader (`seed_memento`, `cat`) would fetch a useless line. Overwriting it destroys nothing.
#
# Exit codes: exit 6 is one condition shared by `write` and `amend`, so do not renumber it per
# verb. Exit 5 covers two unlike conditions ("re-run the sync" and "a record was altered") and
# deserves its own code. Exit 1 for resolve is its documented contract, like grep's. Renumbering
# is a caller-visible change and belongs in its own commit.

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

from pathlib import Path

MIRROR_HOME     = Path.home() / ".claude" / "mementos"
SID_RE          = re.compile( r"^[0-9a-f]{8}$" )
HEX8_SUFFIX_RE  = re.compile( r"-[0-9a-f]{8}$" )
DATEISH_RE      = re.compile( r"\d{4}[.\-]\d{2}[.\-]\d{2}|\d{6,}" )
POINTER_MARK    = "<!-- MEMENTO POINTER"

REQUIRED_IGNORES = [ "io/mementos/", ".claude-memento.md", ".claude-memento-*.md" ]

MIRROR_NOT_WRITTEN = "not written; the kernel copies this record"

# ---- the EPHEMERAL slot (approach A, plan 2026-08-06 §4.3; Rick GO 2026-08-17) --------
#
# `slot=tmp` writes the memento OUTSIDE the repo, under a boot-wiped temp directory, so the
# nightly reboot collects it and nobody has to. It is the ONE case that is not repo-relative,
# and it deliberately breaks two of this design's invariants — because both invariants exist
# to buy DURABILITY, and durability is exactly what this slot is built to NOT have:
#
#   * NO MIRROR. The out-of-repo mirror exists to survive `git clean` — i.e. to make a memento
#     durable. Mirroring an ephemeral memento would rebuild the very clutter this slot deletes.
#   * NO GITIGNORE / candor guard. That guard keeps a repo-relative record out of `git status`.
#     A path under /tmp is outside the repo; `git check-ignore` has nothing to say about it.
#
# io and root are UNTOUCHED — they stay durable for anything that still wants a lasting record.
# The base is env-driven with a /tmp fallback (mirrors LUPIN_HOLD_DIR).
TMP_MEMENTO_FALLBACK = "/tmp/mementos"


def tmp_memento_base():
    """
    Return the ephemeral memento base folder.

    Ensures:
        - returns $LUPIN_MEMENTO_DIR when set, else /tmp/mementos

    The variable is read on each call, so a test can redirect it in-process and a later
    change is picked up. This is the one place the environment is consulted.
    """
    return Path( os.environ.get( "LUPIN_MEMENTO_DIR", TMP_MEMENTO_FALLBACK ) )


def is_ephemeral_slot( slot ):
    """
    Say whether a slot writes outside the repo, to the boot-wiped temp base.

    Ensures:
        - True only for "tmp", which has no mirror and no gitignore guard
    """
    return slot == "tmp"


def slot_base_dir( repo_root, slot, seat_root=None ):
    """
    Return the folder a slot's record and pointer paths are relative to.

    Requires:
        - repo_root is the repo's canonical root (find_repo_root)
        - seat_root is the tree the seat stands in (find_seat_root); required for "root"

    Ensures:
        - io   -> repo_root
        - root -> seat_root, which in the main checkout is repo_root
        - tmp  -> tmp_memento_base() / <repo basename>, absolute and outside the repo

    Raises:
        - ValueError on an unknown slot
        - ValueError when slot is "root" and seat_root is missing, so a caller that forgets
          fails loudly and never falls back to repo_root
    """
    # Record: store rows be452d5f, af0c5700.
    # The two slots have two readers standing in two places, so they take two roots.
    #   root: the seat reads it while rehydrating in its own tree, so the record must be there.
    #         The writer owns the path and the reader follows; moving root to the main checkout
    #         would stop worktree seats self-respinning. Do not add a claim here about the reader's
    #         code: a comment cannot keep cross-repo parity true, only a test that varies the slot
    #         in a real linked worktree can.
    #   io:   a manager reads it from the main checkout about a seat that may be dead, so the
    #         repo-canonical folder is right. Do not make io per-seat.
    # The mirror stays keyed on repo_root (see mirror_path_for), so a record in a prunable
    # worktree stays durable. A per-worktree mirror would lose that.
    if slot == "io":   return repo_root
    if slot == "root":
        if seat_root is None:
            raise ValueError(
                "the 'root' slot needs the SEAT's own tree and none was supplied — pass "
                "seat_root=find_seat_root( start ). Defaulting to repo_root here is what "
                "made every worktree seat unable to self_respin (row 6c64d2f5)."
            )
        return seat_root
    if slot == "tmp":  return tmp_memento_base() / repo_root.name
    raise ValueError( f"unknown slot {slot!r} (expected 'io', 'root' or 'tmp')" )


def _path_is_under( path, ancestor ):
    """
    Say whether `path` is `ancestor` or lies beneath it.

    Ensures:
        - both are resolved first, and nothing is raised
        - the same answer as Path.is_relative_to, on any Python version
    """
    try:
        Path( path ).resolve().relative_to( Path( ancestor ).resolve() )
        return True
    except ValueError:
        return False

# ---- the post-game gate (ruling R-1, Rick 2026-07-16) --------------------------------
#
# Doctrine ALREADY said to run /plan-post-game after a significant engagement. On
# 2026-07-16 it did not fire, and Rick had to catch it himself in the narrow window
# before a re-spin destroyed the fresh memories. A LOUDER MUST on the same page would
# have been the run's own disease a third time. So the duty lives HERE, at the choke
# point every re-spin must pass through: you cannot write the memento that ends the
# engagement without either the post-game existing, or SAYING IN THE RECORD why not.
#
# The bar is deliberately narrow. `qualifies()` fires only where the evidence is on
# disk and unambiguous: OTHER seats wrote records in this repo, recently, and you are
# writing the root-slot memento that ends your own context. A solo session does not
# trip it; a worker seat does not trip it (a worker owes a DEPOSIT, not a post-game).
# A wrong qualifies() blocks a re-spin at the worst possible moment — hence the escape,
# and hence a bar that under-fires by construction rather than over-fires.
#
# KNOWN LIMITATION, stated because the escape is what covers it: this check is PER-REPO.
# A retro for a cross-repo engagement lands in ONE repo's io/post-games/ — on 2026-07-16
# the M1 retro landed in `skills-distillation` while the crew's records sat here. This
# gate WILL over-fire on the other repo. That is a real cost and the reason --no-post-game
# must stay trivially reachable: the correct answer there is to take the escape and name
# the retro's actual path in the reason, which leaves a cross-repo pointer in the record.
# A fleet-wide retro index would fix it properly. Nobody has built one; do not pretend
# this fires only where a retro is genuinely missing.

# WHAT THE FIRST ADVERSARIAL REVIEW FOUND (Clayton, 2026-07-18, item 14b3951d) — three defects,
# all of them found BY RUNNING THE GATE and none of them by reading it. The author read this code
# many times and predicted none. That is the entry that belongs above the fix:
#
#   (1) THE WINDOW WAS DEFEATED BY ORDINARY GIT OPERATIONS. `within_window` trusted mtime, and
#       `git worktree add` / checkout / clone / rebase / stash-pop rewrite mtime wholesale. A retro
#       from 2026-06-30 satisfied this gate on 2026-07-18 because a worktree had just been created.
#       No adversary: that is what a CAREFUL seat does, and it is literally what the reviewer did in
#       order to review honestly. The gate was defeated by the act of checking it. Fixed by asking
#       GIT for a tracked file's age (`git log -1 --format=%at`, the AUTHOR date) and falling back
#       to mtime only for untracked files, where mtime is the only clock there is. The first cut of
#       this fix read `%ct` and was defeated by `rebase`, an operation named in this very paragraph
#       — see `authored_at` for that near-miss; this narration ALSO said %ct for a while after the
#       code said %at, which is the same drift, in the sentence describing the fix for the drift.
#
#   (2) A ZERO-BYTE FILE PASSED. `touch io/post-games/x.md` satisfied the gate; so did the
#       heading-only stub an interrupted /plan-post-game actually leaves behind. This was an
#       EXISTENCE CHECK WEARING A GATE'S CLOTHES — the exact defect class ruling R-3 names, shipped
#       by R-3's own author. The irony was already in this file: cmd_write has ALWAYS refused an
#       empty memento body ("nothing to record"). Presence != content was known here, and was
#       applied to the INPUT while the EVIDENCE went unchecked. Fixed by POST_GAME_MIN_*.
#
#   (3) THE TEST SUITE'S POSITIVE CONTROL ENCODED THE DEFECT. Its `plant()` helper wrote the
#       8-byte string "planted\n" and the suite asserted that satisfied the gate — 17/17 green,
#       internally consistent, and unable to distinguish this gate from `os.path.exists()`. Every
#       negative control sat on `qualifies()`; not one sat on the evidence side. Both polarities of
#       the wrong half were proven, and the green was reported as if it covered the claim.
#
# THE STANDING LESSON, because it is now four consecutive seats: reading did not find any of this.
# Running it did. A docstring that overstates its mechanism is what stops the next reader checking,
# which is why the two below now claim only what is enforced.

ENGAGEMENT_WINDOW_HOURS = 24
# ⚠️ THE `**/` FORMS ARE LOAD-BEARING, NOT BELT-AND-BRACES (row 47a5b286, 2026-07-25).
# This list used to hold only the FLAT `src/rnd/*` forms. Lupin files its R&D under VERSIONED
# subdirectories — `src/rnd/v0.1.9/2026.07.20-…-post-game.md` — which a single-level glob cannot
# see. Measured at filing: FOUR real post-games sat in `src/rnd/v0.1.9/` and the gate matched
# ZERO of them, so it refused a write, the author wrote the retro, and it refused again.
#
# ⇒ A GATE THAT CANNOT SEE THE THING IT DEMANDS IS NOT STRICT, IT IS BROKEN — and it fails toward
#   the escape: the honest next move looks like reaching for `--no-post-game`, which is how a
#   real gate teaches people to route around it. `pathlib.glob` treats `**/` as zero-or-more
#   directories, so each `**/` form SUBSUMES its flat sibling; both are kept anyway, because a
#   reader scanning this list should not have to know that rule to believe the flat case works.
# `src/docs/post-games/` is the corpus since 2026-10-03 (post-game.md §5.6), one folder per
# work-branch version, so only the `**/` form can see a retro there. The older homes stay in
# the list because a repo that has not moved yet still files its retros in one of them.
POST_GAME_GLOBS         = [ "src/docs/post-games/*.md", "src/docs/post-games/**/*.md",
                            "io/post-games/*.md", "io/post-games/**/*.md",
                            "src/rnd/*post-game*.md", "src/rnd/**/*post-game*.md",
                            "src/rnd/*postgame*.md",  "src/rnd/**/*postgame*.md" ]

# Never evidence of a retro, however fresh: the directory's own furniture. `io/post-games/*.md`
# matches the README that documents the directory, and a README edit is not a retrospective.
POST_GAME_EXCLUDED_NAMES = { "readme.md", "index.md", "template.md" }

# The CONTENT FLOOR (defect 2). Calibrated against all 23 retro artifacts in this repo on
# 2026-07-18: the SMALLEST was 5,735 bytes / 32 non-blank lines. The byte floor sits ~5.7x below
# that, so it cannot reject genuine work, while a touch (0 bytes), an interrupted stub (12 bytes)
# and the old suite's "planted\n" (8 bytes) all fall far beneath it. Deliberately loose: this gate
# must under-fire rather than block a re-spin at the worst possible moment, and the escape stays
# trivially reachable. It is a FLOOR, not a quality bar — it separates "someone wrote a
# retrospective" from "a file exists". Nothing here stops a seat determined to pad, and it is not
# trying to; a 1,000-byte lorem ipsum passes, and that is a known non-property, not an oversight.
#
# THERE IS ONE FLOOR, AND IT IS BYTES. There was a second — a non-blank-line count — and removing
# it is the most instructive thing that happened to this file. The short version: a line floor at 12
# rejected real prose (it red-lit four of this suite's own tests, because dense paragraphs collapse
# into few lines while bytes are style-invariant); lowering it to 4 fixed that and introduced a
# worse problem; the ruling was DROP, then reversed to 4 on a good argument, then reversed BACK to
# DROP by measurement. The measurement is the only part that matters:
#
#   CONFIG bytes=1000 lines=4        CONFIG bytes=1000 lines=0 (this one)
#     mutate BYTES->0  26 passed ❌     mutate BYTES->0  2 failed ✅
#     mutate LINES->0  26 passed ❌     mutate LINES->0  26 passed
#
# WITH BOTH FLOORS LIVE AND NO ISOLATING TEST, NEITHER FLOOR IS INDIVIDUALLY DETECTABLE. Every junk
# case fails BOTH (an empty file has 0 bytes AND 0 lines), so deleting either leaves the other
# catching everything and the suite reports green regardless. The suite could not tell you whether
# the byte floor existed.
#
# THE CLASS — and the SECOND version of it, because the first was wrong and the correction is the
# more useful artifact:
#
#   FIRST NAME (2026-07-18, mine at María's instruction, WRONG): "a redundancy that hides vacuity."
#   CORRECTED NAME (Rachel's wording): A REDUNDANCY MAKES A MISSING TEST INVISIBLE. Two checks
#   covering each other do not CREATE vacuity — they HIDE it, because each looks individually
#   justified and the suite reads green whether either exists. THE REMEDY IS A TEST THAT ISOLATES
#   EACH MEMBER OF A REDUNDANT PAIR, NOT AVOIDING REDUNDANCY.
#   María's rider, kept: it is the check-that-cannot-fail (ruling R-3) with a SECOND AUTHOR, and
#   neither author can see it from their own side.
#
# WHY THE NAME CHANGED, recorded because the refutation is worth more than a clean statement: it was
# corrected by MEASURING THE OPTION THAT WAS NOT TAKEN. Keeping lines=4 and adding two isolating
# tests gives control 28 passed, BYTES->0 caught, LINES->0 caught — both floors individually
# detectable with the redundancy fully intact. So the redundancy was never the defect; the MISSING
# TEST was. The first name blamed a structure and was unactionable ("avoid redundancy"); the second
# names a gap and is buildable. A reader meeting this comment gets the refutation instead of
# re-deriving it.
#
# WHICH ALSO CORRECTS A SENTENCE THAT STOOD HERE: "dropping the line floor is what makes the byte
# floor load-bearing." Not so. THE ISOLATING TEST is what makes it detectable — the drop merely
# removes the other place it could hide. The floor was dropped for a different and better reason,
# below.
#
# What was given up, honestly: the line floor's one unique catch was single-line padding (1,600
# bytes on one line clears bytes and would now pass). That is contrived, and more to the point it is
# a DELIBERATE act by a seat trying to get past the gate — the exact adversary the paragraph below
# already disclaims defending against. Paying an untestable floor to defend a disclaimed threat
# model is a bad trade. See test_a_many_lined_but_tiny_file_is_not_a_post_game, which exists so the
# remaining floor can never become undetectable again.
#
# Calibrated against all 23 retro artifacts in this repo on 2026-07-18: the SMALLEST was 5,735 bytes
# / 32 non-blank lines. The floor sits ~5.7x below that, so it cannot reject genuine work, while a
# touch (0 bytes), an interrupted stub (12 bytes) and the old suite's "planted\n" (8 bytes) fall far
# beneath it. Deliberately loose: this gate must under-fire rather than block a re-spin at the worst
# possible moment, and the escape stays trivially reachable. It is a FLOOR, not a quality bar — it
# separates "someone wrote a retrospective" from "a file exists". Nothing here stops a seat
# determined to pad, and it is not trying to; a 1,000-byte lorem ipsum passes, and that is a known
# non-property, not an oversight.
POST_GAME_MIN_BYTES          = 1000
POST_GAME_MIN_NONBLANK_LINES = 0


# ---------------------------------------------------------------- helpers

def run_git( repo_root, *args ):
    """
    Run a git command inside repo_root.

    Requires:
        - repo_root is an existing directory

    Ensures:
        - returns a CompletedProcess with captured text stdout and stderr
        - never raises on a non-zero exit; callers inspect returncode
    """
    return subprocess.run(
        [ "git", "-C", str( repo_root ) ] + list( args ),
        capture_output=True, text=True
    )


def find_repo_root( start ):
    """
    Resolve the repo root that owns `start`, whose `io/mementos/` is the canonical slot.

    Requires:
        - start is a path inside a git working tree

    Ensures:
        - returns an absolute Path to the repo root that owns `start`
        - from a linked worktree, returns the main repo root
        - from a plain repo, a subdirectory or a nested repo, returns --show-toplevel

    Raises:
        - RuntimeError if start is not inside a git working tree
    """
    # Record: store row af0c5700.
    # --show-toplevel answers "which tree am I in". In a linked worktree that is the worktree,
    # so a memento written there reported success and no reader or reap ever looked; a worktree
    # prune or the tmp sweep then destroyed it.
    # Only a linked worktree has --git-dir differing from --git-common-dir, and only then is the
    # common dir's parent taken:
    #     plain repo, subdirectory, nested repo   equal     -> --show-toplevel
    #     linked worktree                         differ    -> parent of the common dir
    # A nested repo owns its own slot. A submodule's common dir is <parent>/.git/modules/<name>,
    # whose parent is not a working tree, so never derive the root from the common dir alone.
    result = subprocess.run(
        [ "git", "-C", str( start ), "rev-parse", "--show-toplevel" ],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        raise RuntimeError( f"not inside a git working tree: {start}\n{result.stderr.strip()}" )
    toplevel = Path( result.stdout.strip() ).resolve()

    # `--git-common-dir` is emitted RELATIVE to `start` for a plain repo (".git",
    # "../../../.git"), absolute for a worktree — so resolve before comparing.
    # Resolved against `start`, which is the cwd git answered from. `--path-format=
    # absolute` would do this in one call but needs git >= 2.31, and this resolver
    # runs on every operator's box, not just ours.
    git_dir    = _git_path( start, "--git-dir" )
    common_dir = _git_path( start, "--git-common-dir" )
    if git_dir is None or common_dir is None:
        return toplevel                     # can't discriminate -> today's answer
    if git_dir == common_dir:
        return toplevel                     # plain repo / subdir / nested repo
    return common_dir.parent                # linked worktree -> the MAIN root


def find_seat_root( start ):
    """
    Resolve the working tree the seat stands in.

    find_repo_root asks which repo owns this work and collapses a linked worktree to the
    main checkout. This asks which tree the seat is in and does not. It is wrong for the
    io slot: a write there would report success where no reader or reap looks.

    Requires:
        - start is a path inside a git working tree

    Ensures:
        - returns an absolute Path to the working tree containing `start`
        - from a linked worktree, returns the worktree, not the main root
        - from the main checkout, returns the same path find_repo_root would

    Raises:
        - RuntimeError if start is not inside a git working tree
    """
    # Record: store rows 6c64d2f5, af0c5700.
    result = subprocess.run(
        [ "git", "-C", str( start ), "rev-parse", "--show-toplevel" ],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        raise RuntimeError( f"not inside a git working tree: {start}\n{result.stderr.strip()}" )
    return Path( result.stdout.strip() ).resolve()


def _git_path( start, flag ):
    """
    Resolve one `git rev-parse <flag>` path answer to an absolute Path.

    Requires:
        - start is a path inside a git working tree; flag is a rev-parse path flag

    Ensures:
        - returns an absolute, symlink-resolved Path, resolving a relative answer against
          `start`, the folder git answered from
        - returns None when git fails or answers empty, so the caller falls back rather
          than guessing a root
        - never raises
    """
    result = subprocess.run(
        [ "git", "-C", str( start ), "rev-parse", flag ],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        return None
    answer = result.stdout.strip()
    if not answer:
        return None
    path = Path( answer )
    if not path.is_absolute():
        path = Path( start ) / path
    return path.resolve()


def slugify( persona ):
    """
    Slugify a persona name (PG-6): lowercase, accents stripped, spaces to hyphens.

    Requires:
        - persona is a non-empty string

    Ensures:
        - returns a lowercase hyphenated slug containing only [a-z0-9-]
        - an accented display name gets its canonical key's slug: "María" -> "maria",
          "Chloé" -> "chloe". Turning the accent into a hyphen would fork the memento
          chain away from the canonical name
    """
    # Record: store row bb1dcbfc.
    slug = unicodedata.normalize( "NFKD", persona.strip() )
    slug = "".join( c for c in slug if not unicodedata.combining( c ) ).lower()
    slug = re.sub( r"[^a-z0-9]+", "-", slug ).strip( "-" )
    if not slug: raise ValueError( f"persona slugifies to nothing: {persona!r}" )
    return slug


def short_sid( session_id ):
    """
    Normalize a session id to its 8-character short form.

    Requires:
        - session_id is a string of at least 8 characters whose first 8 are lowercase hex

    Ensures:
        - returns the 8-character short session id

    Raises:
        - ValueError if the first 8 characters are not lowercase hex
    """
    sid = session_id.strip().lower()[ :8 ]
    if not SID_RE.match( sid ):
        raise ValueError( f"session_id must start with 8 hex chars, got {session_id!r}" )
    return sid


# ── THE SEAT'S OWN SESSION ID — RESOLVED, NOT TRUSTED (row 2dbf9618) ───────────────
#
# 🔴 WHAT WENT WRONG, measured by María 🌸 2026-09-05. `write --session-id <X>` TRUSTED
# the value it was handed: it stamped X into the record header and named the file
# `.claude-memento-<persona>-<X>.md`, and it never asked the bridge whether X was this
# seat's id at all. `self_respin` — the verb that later READS that record — resolves the
# seat FROM THE BRIDGE, deliberately: "NEVER taken from a caller argument — so this can
# only ever aim at your own pane."
#
# Two derivations of one value. And a seat has TWO plausible ids to hand this flag:
#
#     get_session_info().claude_code.session_id          the HARNESS / transient id
#     get_session_info().claude_code.stable_session_id   the seat's durable id
#
# The flag's own help said "from get_session_info()" and named neither. She passed the
# first — the field literally called `session_id` — and the memento she had written
# ninety seconds earlier came back to her as A PRIOR HOLDER'S.
#
# 🔴 AND IT IS NOT A COIN FLIP BETWEEN TWO EQUALLY-VALID IDS: ONE OF THEM IS DESTROYED BY
# THE VERY OPERATION THE MEMENTO EXISTS TO SURVIVE. Measured on her seat, same field,
# either side of one /clear:
#
#     BEFORE   claude_code.session_id        = 67f36ad1
#     AFTER    claude_code.session_id        = 44f9c4be-...
#     BOTH     claude_code.stable_session_id = b9c93948
#
# So a memento stamped with the harness id names a session that does not exist on the far
# side of the clear. The successor derives a different id and correctly reports that it
# cannot find itself. That settles which id is canonical without appealing to preference:
# the stable id is the only value that survives the operation.
#
# ⚠️ AND THE COST IS NOT A CONFUSING ERROR. The instructed response to a missing memento
# is to WRITE ONE — and a seat at high context with a clear pending is exactly the
# population that hand-writes a record, which is the one anti-pattern this whole file
# exists to remove. A false "prior holder" verdict sits directly on that path.
#
# ⇒ THE FIX REMOVES THE SECOND DERIVATION RATHER THAN DOCUMENTING IT BETTER (ruled
# 2026-09-05). `--session-id` is now OPTIONAL on `write` and `amend`, and where it is
# passed it is an ASSERTION, never an override:
#
#     omitted, bridge resolves   -> the seat's STABLE id -- THE PRESCRIBED CALL
#     == the seat's stable id    -> accepted, and says so
#     == the seat's TRANSIENT id -> REFUSED, exit 12, naming BOTH ids
#     any other value            -> REFUSED, exit 12 -- the bridge cannot CONFIRM it
#     passed, but no bridge      -> REFUSED, exit 12 -- there is nothing to confirm against
#     omitted, and no bridge     -> REFUSED, exit 13 -- never a guess
#     --allow-foreign-session-id -> the ONLY way through, and it must be spelled out loud
#
# 🔴 THE THIRD AND FOURTH ROWS ARE MARÍA'S RULING OF 2026-09-05 15:17, AND THEY OVERRULED
# MY OWN FIRST CUT — recorded because the rejected version is the one a later reader will
# be tempted to restore. I built the narrow form first: refuse the transient id, WARN on
# anything else. Her objection is the correct one and it is about POPULATIONS, not taste:
# the narrow form catches only "a harness id where a stable id belongs", while the defect
# class is "the writer stamped an id the verifier will not derive", and a stale id from
# three clears ago sits in the second set and not the first. A warning does not stop it.
#
# ⇒ ANY id the bridge cannot CONFIRM is refused. "Cannot confirm" includes the case where
# there is no bridge at all: an unconfirmable id and an unconfirmed one are the same fact
# about what this process knows, and giving them different answers would be this file's
# own two-derivations defect wearing a third face.
#
# ⚠️ AND THE ESCAPE IS REQUIRED TO BE SPELLED, ALSO HER RULING: "a rescue path that works
# without the flag is not acceptable." The rescue — writing ANOTHER seat's fragment under
# your own persona, `--persona "rescued maria" --session-id 35446389`, see
# `guard_pointer_collision` — is real and must stay reachable. It is now reachable only
# through `--allow-foreign-session-id`, which is the same shape as `amend`'s existing
# `--allow-foreign-record`: refuse by default, and make the deliberate act a thing you
# have to TYPE. An escape you can take by accident is not a gate.
#
# ⚠️ THE COST, STATED SO NOBODY DISCOVERS IT: any caller with no session bridge — CI, a
# plain shell, this directory's own test suite — must now pass BOTH `--session-id` and
# `--allow-foreign-session-id`. That is a deliberate trade of convenience for the property
# that no unconfirmed id is ever stamped silently. Ten test files in this directory were
# updated in the same commit; a new one written against the old two-argument call will
# refuse at exit 12 and say exactly which flag it wants.
#
# ⚠️ `adopt --session-id` IS NOT TOUCHED AND MUST NOT BE. Its flag answers a different
# question -- "which session does the record ON DISK belong to", read off that record's
# own filename -- and is routinely and correctly another seat's id.


def bridge_sessions_dir():
    """
    Return the folder that holds the session bridge files.

    Ensures:
        - returns $LUPIN_HOOK_SESSIONS_DIR as a Path when set and non-empty
        - else ~/.claude/lupin-sessions, read at call time, so a test can redirect `$HOME`
          or the variable
        - never raises
    """
    # The variable is LUPIN_HOOK_SESSIONS_DIR, not LUPIN_SESSIONS_DIR: tmux-server.service pins
    # the latter to the real folder in every seat, which would defeat redirection. This mirrors
    # lupin's lupin_cli.claude_code.hooks.lib.sessions_dir, and the default mirrors lupin commit
    # 75d9cda39. It is copied, not imported, because this script runs where that package is not
    # importable.
    override = os.environ.get( "LUPIN_HOOK_SESSIONS_DIR" )
    if override:
        return Path( override )
    return Path( os.path.expanduser( "~/.claude/lupin-sessions" ) )


def parent_pid_of( pid ):
    """
    Return the parent process id of a process.

    Requires:
        - pid is an int

    Ensures:
        - returns the parent pid from /proc/<pid>/stat, or None when it cannot be read or parsed
        - parses past the last ')', so a command name with spaces or parens cannot shift
          the fields
        - never raises
    """
    try:
        stat  = Path( f"/proc/{pid}/stat" ).read_text()
        after = stat[ stat.rindex( ")" ) + 2 : ].split()
        return int( after[ 1 ] )
    except ( OSError, ValueError, IndexError ):
        return None


def read_seat_bridge():
    """
    Read this seat's session bridge by walking the process tree upward.

    Ensures:
        - returns the bridge dict of the nearest ancestor that has one, checking the caller's
          parent and then its parent: a verb run from a seat's Bash tool is
          python3 -> bash -> claude
        - returns None when neither has a bridge, the folder is absent or the file does not parse
        - reads only, and never raises
    """
    # No fallback on the working directory, on purpose. Taking the newest bridge with a matching
    # cwd would pick the most recently active peer seat in that folder and stamp the peer's
    # session id into your memento. An unresolvable bridge must read as unresolvable, and the
    # caller refuses rather than guesses.
    d = bridge_sessions_dir()
    if not d.is_dir():
        return None
    pid = os.getppid()
    for _ in range( 2 ):
        if not pid or pid <= 1:
            return None
        f = d / f"cc-{pid}.json"
        if f.exists():
            try:
                return json.loads( f.read_text() )
            except ( OSError, ValueError ):
                return None
        pid = parent_pid_of( pid )
    return None


def seat_session_ids( bridge=None ):
    """
    Return this seat's stable and transient short session ids.

    Requires:
        - bridge is a parsed bridge dict, or None to read this seat's own

    Ensures:
        - returns ( stable_sid8, transient_sid8 ); either may be None, and both are when
          no bridge resolves
        - both pass through short_sid, so later comparisons cannot differ on case or length
        - never raises: an id of an unexpected shape reads as None
    """
    if bridge is None:
        bridge = read_seat_bridge()
    if not bridge:
        return None, None

    def _norm( v ):
        """Return an id's short form, or None when it is absent or malformed."""
        try:
            return short_sid( v ) if v else None
        except ValueError:
            return None

    return _norm( bridge.get( "stable_session_id" ) ), _norm( bridge.get( "session_id" ) )


def read_persona_id():
    """
    Read the id the kernel gave this persona.

    Ensures:
        - returns $LUPIN_PERSONA_ID, or None when it is unset or empty
        - does not judge its form; resolve_session_id does
    """
    return os.environ.get( "LUPIN_PERSONA_ID" ) or None


def get_stamp_key( sid ):
    """
    Return the name under which an id is stamped.

    Requires:
        - sid is the resolved short id

    Ensures:
        - "persona_id" when the id is the kernel's, else "session_id", which lupin's
          dismissal reads (src/lupin_mcp/reap_memento.py)
    """
    return "persona_id" if sid == read_persona_id() else "session_id"


def resolve_persona_id( persona_id, passed, allow_foreign ):
    """
    Resolve the id of a write the kernel identified.

    Requires:
        - persona_id is a non-empty $LUPIN_PERSONA_ID
        - passed and allow_foreign are as for resolve_session_id

    Ensures:
        - returns persona_id when no id is passed or the passed one agrees
        - returns a disagreeing id only with allow_foreign
        - SystemExit(13) when persona_id is not eight hex digits
        - SystemExit(12) for a disagreeing id, and for allow_foreign with no id
    """
    if not SID_RE.fullmatch( persona_id ):
        print( f"REFUSED: LUPIN_PERSONA_ID is {persona_id!r}, not eight lower-case hex digits.", file=sys.stderr )
        print(  "         It is set, so the session bridge is not consulted in its place.", file=sys.stderr )
        sys.exit( 13 )
    if passed is None:
        if allow_foreign:
            print( "REFUSED: --allow-foreign-session-id was passed with no --session-id.", file=sys.stderr )
            sys.exit( 12 )
        print( f"persona id: {persona_id} — from LUPIN_PERSONA_ID.", file=sys.stderr )
        return persona_id
    sid = short_sid( passed )
    if sid == persona_id:
        print( f"persona id: {sid} — matches LUPIN_PERSONA_ID.", file=sys.stderr )
        return sid
    if allow_foreign:
        print( f"session id: {sid} — TAKEN AS GIVEN. --allow-foreign-session-id waived the "
               f"check against LUPIN_PERSONA_ID ({persona_id}).", file=sys.stderr )
        return sid
    print( f"REFUSED: --session-id {sid} disagrees with LUPIN_PERSONA_ID ({persona_id}).", file=sys.stderr )
    print(  "         Omit --session-id to write your own memento.", file=sys.stderr )
    sys.exit( 12 )


def resolve_session_id( passed, verb, allow_foreign=False ):
    """
    Resolve the one session id this write will be stamped with.

    `LUPIN_PERSONA_ID`, when set, answers ahead of the bridge (resolve_persona_id).

    Requires:
        - passed is the caller's --session-id, or None when the flag was omitted
        - verb is "write" or "amend", used only to spell the corrected command back
        - allow_foreign is the caller's --allow-foreign-session-id

    Ensures:
        - returns an 8-character short session id
        - flag omitted and the bridge resolves: the seat's stable id, announced on stderr
        - flag agrees with the stable id: that id, announced on stderr
        - flag is the seat's transient id: SystemExit(12), naming both ids
        - any other value, or no bridge: SystemExit(12), since it cannot be confirmed
        - allow_foreign with a value: that value, with a loud stderr banner, except the
          seat's own transient id, which is still refused
        - allow_foreign with no value: SystemExit(12), a misuse
        - flag omitted, no bridge and no LUPIN_PERSONA_ID: SystemExit(13)
        - writes nothing; the only side effect is stderr
    """
    # The foreign escape is for another seat's fragment. Stamping your own dead id is never
    # deliberate, and was the defect measured, so it refuses even with the escape.
    persona_id = read_persona_id()
    if persona_id is not None:
        return resolve_persona_id( persona_id, passed, allow_foreign )

    stable, transient = seat_session_ids()

    if passed is None:
        if allow_foreign:
            print(  "REFUSED: --allow-foreign-session-id was passed with no --session-id.", file=sys.stderr )
            print(  "         That flag waives the bridge check on an id you supply; with no id", file=sys.stderr )
            print(  "         there is nothing to waive, and the bridge would have answered anyway.", file=sys.stderr )
            print(  "         Drop the flag, or name the id you mean.", file=sys.stderr )
            sys.exit( 12 )
        if stable:
            print( f"session id: {stable} — resolved from this seat's bridge (stable id).", file=sys.stderr )
            return stable
        if transient:
            print( f"session id: {transient} — resolved from this seat's bridge.", file=sys.stderr )
            print(  "            WARNING: the bridge carries no stable_session_id, so this is the",
                    file=sys.stderr )
            print(  "            TRANSIENT id. It will not survive a /clear.", file=sys.stderr )
            return transient
        print(  "REFUSED: no identity. LUPIN_PERSONA_ID is unset, and this seat's session bridge", file=sys.stderr )
        print(  "         could not be read.", file=sys.stderr )
        print( f"         looked for cc-<pid>.json under {bridge_sessions_dir()}", file=sys.stderr )
        print(  "         walking this process's parent and grandparent (no cwd fallback —", file=sys.stderr )
        print(  "         a cwd match selects a PEER seat's bridge, which is worse than none).", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  A guessed session id writes a memento that nothing can find, so this refuses", file=sys.stderr )
        print(  "  rather than picking one. Name the id AND say you mean it:", file=sys.stderr )
        print( f"      memento_io.py {verb} ... --session-id <id> --allow-foreign-session-id", file=sys.stderr )
        sys.exit( 13 )

    sid = short_sid( passed )

    if stable and sid == stable:
        print( f"session id: {sid} — matches this seat's bridge (stable id).", file=sys.stderr )
        return sid

    # 🔴 THE TRANSIENT REFUSAL COMES FIRST, AND --allow-foreign-session-id DOES NOT REACH IT.
    #
    # THE ESCAPE EXISTS FOR ONE PURPOSE: recording ANOTHER seat's fragment. Stamping YOUR OWN
    # dead id is never that — it is always the mistake row 2dbf9618 is about, because that id is
    # gone on the far side of the clear the memento exists to survive.
    #
    # ⇒ So the harmful case gets NO SPELLING AT ALL, rather than a spelling with a warning on
    # it. An escape that covers the legitimate case and leaves the illegitimate one UNREACHABLE
    # is worth more than a flag that makes both reachable and merely LABELS one — because a
    # discouraged spelling is still a spelling, and a seat under context pressure with a clear
    # pending is exactly who reaches for one and calls it deliberate.
    #
    # ⚠️ HOW THIS WAS CAUGHT, since it nearly shipped inverted: the first cut checked the flag
    # BEFORE the transient branch, so the flag DID waive it — while the guard written alongside
    # was named `test_the_escape_flag_does_not_rescue_the_transient_id` and asserted exit 0
    # under a "pending decision" banner. The code and the test's own NAME asserted opposite
    # things, and the test had been written to agree with whatever the code happened to do,
    # which is not a test. The name was right; the order moved. (María 🌸 reached the same
    # conclusion independently at 15:27 the same day; the change was already in when it landed,
    # so this is corroboration rather than a ruling — recorded because two people arriving
    # separately is worth more than either of us arriving alone.)
    # ⚠️ ORDER IS LOAD-BEARING: swap these two blocks and the defect is reachable again while
    # every other case stays green. `test_the_escape_flag_does_not_rescue_the_transient_id` is
    # the only thing that notices.
    if transient and sid == transient and stable and transient != stable:
        print(  "REFUSED: --session-id is this seat's TRANSIENT (harness) id, not its stable id.", file=sys.stderr )
        print( f"         you passed        : {sid}   (claude_code.session_id)", file=sys.stderr )
        print( f"         this seat's stable: {stable}   (claude_code.stable_session_id)", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  THE TRANSIENT ID DIES AT THE /clear THIS MEMENTO EXISTS TO SURVIVE. Measured", file=sys.stderr )
        print(  "  2026-09-05, one seat, same field either side of one clear: the transient id", file=sys.stderr )
        print(  "  changed and the stable id did not. A record stamped with the transient id", file=sys.stderr )
        print(  "  names a session that no longer exists afterwards, so `self_respin` — which", file=sys.stderr )
        print(  "  resolves the seat from the bridge — reports your own fresh memento as", file=sys.stderr )
        print(  "  A PRIOR HOLDER'S, and refuses to clear.", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  WHAT TO DO — omit the flag and let this resolve it:", file=sys.stderr )
        print( f"      memento_io.py {verb} ...            (no --session-id at all)", file=sys.stderr )
        print(  "  or name the stable id explicitly:", file=sys.stderr )
        print( f"      memento_io.py {verb} ... --session-id {stable}", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  --allow-foreign-session-id DOES NOT WAIVE THIS ONE, deliberately. That flag is", file=sys.stderr )
        print(  "  for recording ANOTHER seat's fragment; stamping your own dead id is never a", file=sys.stderr )
        print(  "  deliberate act, so there is no way to spell it.", file=sys.stderr )
        sys.exit( 12 )

    if allow_foreign:
        print( f"session id: {sid} — TAKEN AS GIVEN. --allow-foreign-session-id waived the "
               f"bridge check.", file=sys.stderr )
        print( f"            this seat's bridge says: stable {stable}, transient {transient}", file=sys.stderr )
        print(  "            If this record is meant to be YOURS, it is about to be written under", file=sys.stderr )
        print(  "            an id no verifier will derive for you. That is only correct when you", file=sys.stderr )
        print(  "            are recording ANOTHER seat's fragment.", file=sys.stderr )
        return sid

    if stable or transient:
        print( f"REFUSED: --session-id {sid} is not an id this seat's bridge carries.", file=sys.stderr )
        print( f"         you passed        : {sid}", file=sys.stderr )
        print( f"         this seat's stable: {stable}", file=sys.stderr )
        print( f"         its transient     : {transient}", file=sys.stderr )
    else:
        print( f"REFUSED: --session-id {sid} cannot be confirmed — this seat's bridge could not "
               f"be read.", file=sys.stderr )
        print( f"         looked for cc-<pid>.json under {bridge_sessions_dir()}", file=sys.stderr )
    print(  "", file=sys.stderr )
    print(  "  A memento is found again by the id stamped on it, and the verifier derives that", file=sys.stderr )
    print(  "  id FROM THE BRIDGE. An id the bridge cannot confirm therefore writes a record", file=sys.stderr )
    print(  "  nothing will look for — silently, at exit 0, which is how row 2dbf9618 happened.", file=sys.stderr )
    print(  "", file=sys.stderr )
    print(  "  RECORDING YOUR OWN STATE? Omit the flag entirely — the bridge resolves it:", file=sys.stderr )
    print( f"      memento_io.py {verb} ...            (no --session-id at all)", file=sys.stderr )
    print(  "", file=sys.stderr )
    print(  "  RECORDING ANOTHER SEAT'S FRAGMENT, or running with no bridge (CI, a plain", file=sys.stderr )
    print(  "  shell, a test)? Say so out loud and it proceeds:", file=sys.stderr )
    print( f"      memento_io.py {verb} ... --session-id {sid} --allow-foreign-session-id", file=sys.stderr )
    sys.exit( 12 )


def sid_of_record( rec_abs ):
    """
    Extract the session id a record's filename declares.

    Both slots put it in the filename, `<persona>-<sid>.md` (io) and
    `.claude-memento-<persona>-<sid>.md` (root), so no pointer or stamp is read.

    Requires:
        - rec_abs is a Path to a record produced by record_rel_path()

    Ensures:
        - returns the 8-character short session id in the filename
        - returns None when the name carries none (hand-made or legacy record)
    """
    m = re.search( r"-([0-9a-f]{8})$", Path( rec_abs ).stem )
    return m.group( 1 ) if m else None


def sha256_of( path ):
    """
    Return the hex sha256 of the file at a path.

    Ensures:
        - returns the hex sha256 of the file at `path`
    """
    return hashlib.sha256( Path( path ).read_bytes() ).hexdigest()


def mtime_stamp( path ):
    """
    Return a file's modification time as a stamp.

    Ensures:
        - returns the mtime as YYYY.MM.DD-HHMMSS, local time
    """
    ts = datetime.datetime.fromtimestamp( Path( path ).stat().st_mtime )
    return ts.strftime( "%Y.%m.%d-%H%M%S" )


def record_rel_path( slot, persona_slug, sid ):
    """
    Return the repo-relative record path for (slot, persona, session id).

    Raises:
        - ValueError on an unknown slot
    """
    if slot == "io":   return Path( "io/mementos" ) / f"{persona_slug}-{sid}.md"
    if slot == "root": return Path( f".claude-memento-{persona_slug}-{sid}.md" )
    if slot == "tmp":  return Path( f"{persona_slug}-{sid}.md" )   # relative to slot_base_dir(tmp)
    raise ValueError( f"unknown slot {slot!r} (expected 'io', 'root' or 'tmp')" )


def record_glob( slot, persona_slug ):
    """
    Return the reader's glob for (slot, persona), derived from the writer's naming.

    Requires:
        - slot is one of "io", "root", "tmp"
        - persona_slug is a non-empty persona slug

    Ensures:
        - returns a glob relative to slot_base_dir( repo_root, slot ) that matches exactly
          the records record_rel_path writes for that (slot, persona)
        - derived by calling record_rel_path with "*" as the session id, so it cannot drift

    Raises:
        - ValueError on an unknown slot (from record_rel_path)
    """
    # A hand-copied glob would silently find nothing if the layout moved, which reads as "no
    # record exists". The same drift already broke the other branch of newest_record, where a
    # hardcoded repo_root differed from seat_root in every linked worktree.
    return str( record_rel_path( slot, persona_slug, "*" ) )


# ── THE WRITE-SIDE SLOT CHECK (row b0f60712, Rick's ruling: validate on WRITE) ──────
#
# `slot=` was STAMPED INTO EVERY RECORD AND READ BY NOBODY. A header could claim one slot
# while the file sat somewhere else entirely, and no surface noticed — which is the row's
# whole complaint, and the same shape as the ruling I once left in a DM while its row sat
# blocked on me: a value produced in one place and never read in the other.
#
# WHY THE CHECK IS HERE AND NOT ON THE READ SIDE. Pocholo surveyed the corpus: a read-side
# warning fires on 1 true positive in 7, a 1.5% base rate, and is BLIND ON 44% of records.
# A warning wrong six times out of seven trains people to stop reading warnings — so it
# would cost more than the defect. Validating at write time kills 3 of those 7
# PROSPECTIVELY ONLY: the 3 already on disk (`slot=persona` x2, `slot=canonical`) are
# historical and a write-time check never sees them. State the population you mean —
# ~0.9% for NEW records, 1.5% across the whole corpus.
#
# BINDING CONSTRAINTS (Cheech's, adopted verbatim):
#   · NEVER A REFUSAL, always a warning, and it must NAME BOTH VALUES. A memento is written
#     at the seat's re-spin moment; a refusal there costs a seat its continuity over a
#     bookkeeping field.
#   · `slot=tmp` IS EXPLICITLY EXEMPT — it writes outside the repo by construction, so
#     declared and actual can never match, and flagging it would be the false-positive
#     engine all over again.
#   · The hand-written path must still produce a passing file.
#
# WHAT IT ACTUALLY CATCHES, since the tool derives the path FROM the slot: the two of them
# can only disagree when the BASE resolves to a tree the caller did not mean — the worktree
# collapse that produced a refused `self_respin`, a FALSE `timeout_no_memento`, and a
# `SEED_NOT_CONSUMED` in one afternoon. That write SUCCEEDED and reported "written", at a
# slot no reader reads.

PLACEMENT_UNKNOWN = "unknown"


def classify_placement( rec_abs, repo_root, seat_root ):
    """
    Name the slot a record's path represents, from the path alone.

    It ignores the declared slot: a check that reads the claim it is checking cannot
    disagree with it.

    Requires:
        - rec_abs is the absolute path the record will land at
        - repo_root is the main checkout; seat_root is the seat's own tree

    Ensures:
        - "tmp" when the path is under the ephemeral base, outside the repo
        - "io" when the path is <repo_root>/io/mementos/<file>
        - "root" when the path is a record at the seat's own tree root
        - PLACEMENT_UNKNOWN otherwise, including a root-shaped record in the main checkout
          instead of the seat's tree, which is the defect this catches
        - never raises
    """
    try:
        rec_abs = Path( rec_abs ).resolve()
    except OSError:
        return PLACEMENT_UNKNOWN

    def _under( parent ):
        """Say whether the record path lies under a parent folder."""
        if parent is None: return False
        try:
            rec_abs.relative_to( Path( parent ).resolve() )
            return True
        except ( ValueError, OSError ):
            return False

    # ORDER IS LOAD-BEARING, and I got it backwards on the first pass. Checking the tmp base
    # FIRST means that if LUPIN_MEMENTO_DIR is ever pointed at a path containing the repo, every
    # correctly-filed io record classifies as "tmp" and the guard warns on all of them — the
    # false-positive engine this design exists to avoid. The repo-relative placements are the
    # specific ones; tmp is the fallback, because tmp is defined as OUTSIDE the repo.
    # 🔴 THE io LEG ACCEPTS ONLY repo_root, AND THAT NARROWNESS IS THE POINT.
    # My first draft accepted `io/mementos` under EITHER tree. maya measured what that costs:
    # narrow the loop to repo_root and a mis-based io record WARNS; accept both and it goes
    # SILENT. `slot_base_dir` sends io to repo_root, so an io record sitting under the SEAT's
    # tree is the row af0c5700 defect — the io slot following the working tree — and a leg that
    # accepts it swallows exactly the failure this guard exists to name. A permissive branch in
    # a detector can only ever suppress; it can never raise.
    if repo_root is not None:
        try:
            if rec_abs.parent == Path( repo_root ).resolve() / "io" / "mementos":
                return "io"
        except OSError:
            pass

    if seat_root is not None:
        try:
            if rec_abs.parent == Path( seat_root ).resolve():
                return "root"
        except OSError:
            pass

    if _under( tmp_memento_base() ):
        return "tmp"

    return PLACEMENT_UNKNOWN


def slot_placement_warning( declared, rec_abs, repo_root, seat_root ):
    """
    Return a warning when the declared slot disagrees with where the file lands.

    Ensures:
        - returns None when they agree, and when declared is "tmp", which is exempt (see
          the write-side slot check comment above classify_placement)
        - otherwise returns a warning naming both values and the path
        - never refuses or raises: the caller prints it and writes anyway
    """
    if declared == "tmp":
        return None

    actual = classify_placement( rec_abs, repo_root, seat_root )
    if actual == declared:
        return None

    return ( f"WARNING: slot= will be stamped {declared!r} but this record is landing at a "
             f"{actual!r} placement — {rec_abs}\n"
             f"         The record still lands; nothing is refused. But a reader that trusts "
             f"the header will look in the wrong place.\n"
             f"         If this is a worktree, check that the seat's own tree is what "
             f"resolved, not the main checkout." )


class PointerCollision( Exception ):
    """
    A (slot, persona) whose pointer path equals some record's path.

    Its own type, not a ValueError. main() gives it its own exit code and prints
    its message verbatim. A generic error line would read as a bug in the script.
    """


def pointer_rel_path( slot, persona_slug ):
    """
    Return the repo-relative pointer path for (slot, persona), refusing a collision.

    A persona whose slug ends in `-<8 hex>` would give a pointer path that is another
    persona's record path. The pointer write is unconditional, so it would destroy that
    record silently at exit 0.

    Requires:
        - slot is "io" or "root"; persona_slug is a slugified persona

    Ensures:
        - returns the repo-relative pointer path for (slot, persona)
        - the returned path is never a valid record path
        - slot "root" gives `.claude-memento-<slug>.md`, one per persona

    Raises:
        - PointerCollision if the pointer path would be a record path, in any slot
        - ValueError on an unknown slot
    """
    # The fix lives here and not at a call site: write, amend and adopt all route through
    # sync_record, and a verb that skipped this could not be stopped by any hook, because the
    # script writes with open() through Bash, which no PreToolUse hook sees. Reproduced twice:
    # write --persona "arnold 20260721" overwrote the record of "arnold" under session 20260721.
    # io and tmp share a pointer SHAPE — a flat `<slug>.md` beside `<slug>-<sid8>.md` records —
    # so they share the F-1 collision guard: a persona slug ending in 8 hex would give the
    # pointer a record's exact path, and the pointer is rewritten unconditionally on every write.
    if slot == "io":
        _refuse_if_record_shaped_pointer( persona_slug, f"io/mementos/{persona_slug}.md" )
        return Path( "io/mementos" ) / f"{persona_slug}.md"

    if slot == "tmp":
        _refuse_if_record_shaped_pointer( persona_slug, f"{persona_slug}.md" )
        return Path( f"{persona_slug}.md" )   # relative to slot_base_dir(tmp)

    # 🔴 ROOT JOINED THE GUARD AT ROW 8f5dc4df, AND THE PER-PERSONA NAME IS WHY IT HAD TO.
    # This branch returned the fixed `.claude-memento.md` and skipped the guard for a reason
    # that was true at the time: with no persona in the name, nothing could collide. That
    # reason EXPIRES the moment the persona enters the name — so the guard call is the other
    # half of this edit, not defensive tidying. Without it, a per-persona root pointer
    # reintroduces F-1 exactly as the io slot once did, and on the WRITE side, where the
    # pointer write is unconditional and overwrites the victim record at exit 0.
    if slot == "root":
        _refuse_if_record_shaped_pointer( persona_slug, f".claude-memento-{persona_slug}.md" )
        return Path( f".claude-memento-{persona_slug}.md" )

    raise ValueError( f"unknown slot {slot!r} (expected 'io', 'root' or 'tmp')" )


def _refuse_if_record_shaped_pointer( persona_slug, pointer_display ):
    """
    Raise PointerCollision when a persona slug ends in 8 hex characters.

    Its pointer path would then be another persona's record path. All three branches of
    pointer_rel_path use this. The root slot is included because its pointer is per persona.

    Requires:
        - persona_slug is a slugified persona; pointer_display is the path to name in the error

    Ensures:
        - returns None when persona_slug does not end in a record's 8-hex suffix

    Raises:
        - PointerCollision, with guidance, when it does
    """
    # Record: store row 8f5dc4df.
    if not HEX8_SUFFIX_RE.search( persona_slug ): return
    raise PointerCollision(
        f"REFUSED: persona {persona_slug!r} would give this pointer a RECORD's path.\n"
        f"         pointer would be : {pointer_display}\n"
        f"         which IS the record path of persona "
        f"{HEX8_SUFFIX_RE.sub( '', persona_slug )!r}, session "
        f"{persona_slug[ -8: ]}.\n"
         "\n"
         "  The pointer is rewritten on EVERY write, and it is written UNCONDITIONALLY.\n"
         "  Proceeding would overwrite that record with pointer boilerplate — silently,\n"
         "  at exit 0, with a success banner. Measured 2026-07-21: 238 bytes of a dead\n"
         "  session's testimony replaced by 702 bytes of header.\n"
         "\n"
         "  YOU ALMOST CERTAINLY PUT THE SESSION ID IN THE PERSONA. It belongs in its\n"
         "  own flag, and then no collision exists:\n"
        f"      --persona \"{HEX8_SUFFIX_RE.sub( '', persona_slug ).replace( '-', ' ' )}\" "
        f"--session-id {persona_slug[ -8: ]}\n"
         "\n"
         "  Rescuing another seat's fragment? Same shape — the ORIGINAL persona name in\n"
         "  --persona, the record's OWN 8-hex id in --session-id:\n"
         "      --persona \"rescued maria\" --session-id 35446389\n"
         "\n"
         "  If this persona name is genuinely yours and genuinely ends in 8 hex\n"
         "  characters, rename it. There is no flag for this and that is deliberate:\n"
         "  every escape would be a way to spell the overwrite."
    )


def get_mirror_root( repo_root ):
    """
    Return this repository's mirror folder, read at each call.

    Ensures:
        - $LUPIN_MEMENTO_MIRROR when set and non-empty; it already names the repository
        - else ~/.claude/mementos/<repo basename>

    Raises:
        - ValueError when $LUPIN_MEMENTO_MIRROR is not an absolute path
    """
    override = os.environ.get( "LUPIN_MEMENTO_MIRROR" )
    if not override: return MIRROR_HOME / repo_root.name
    if not os.path.isabs( override ):
        raise ValueError( f"LUPIN_MEMENTO_MIRROR is not an absolute path: {override!r}" )
    return Path( override )


def write_mirror_copy( mir_abs, copy ):
    """
    Write one mirror copy, unless this is a kernel persona.

    Requires:
        - copy() writes mir_abs, whose folder it may assume exists

    Ensures:
        - returns True when the copy was written
        - returns False, with a notice on stderr and nothing written, for a kernel persona
          (LUPIN_PERSONA_ID set): only the kernel writes its mirror

    Raises:
        - OSError when the copy could not be written
    """
    if read_persona_id() is not None:
        print( "NOTICE: the mirror was not written. The record stands; the kernel copies it.",
               file=sys.stderr )
        return False
    mir_abs.parent.mkdir( parents=True, exist_ok=True )
    copy()
    return True


def mirror_path_for( repo_root, rel_path ):
    """
    Return the mirror path outside the repo, preserving the repo-relative path.

    Ensures:
        - the path is under get_mirror_root( repo_root ), so a restore is a copy back
    """
    return get_mirror_root( repo_root ) / rel_path


# ---------------------------------------------------------------- gitignore guard

def ensure_gitignored( repo_root, rel_path, apply_fix=True, verbose=True ):
    """
    Make git ignore a path, repairing .gitignore if needed.

    A memento in `git status` gets committed, and a memento that will be committed is written
    less candidly, so the writer enforces this.

    Requires:
        - repo_root is a git repo root; rel_path is repo-relative

    Ensures:
        - returns True only if git ignores rel_path after this call
        - appends any missing REQUIRED_IGNORES patterns to .gitignore when apply_fix
    """
    def is_ignored():
        """Say whether git ignores the path."""
        return run_git( repo_root, "check-ignore", "-q", str( rel_path ) ).returncode == 0

    if is_ignored(): return True
    if not apply_fix: return False

    gitignore = repo_root / ".gitignore"
    existing  = gitignore.read_text().splitlines() if gitignore.exists() else []
    missing   = [ p for p in REQUIRED_IGNORES if p not in existing ]

    if missing:
        block = [ "", "# Claude mementos (records + pointers) — NEVER commit: a memento that",
                  "# will be committed is written more carefully, and therefore less honestly." ]
        block += missing
        with gitignore.open( "a" ) as fh:
            fh.write( "\n".join( block ) + "\n" )
        if verbose: print( f"  [gitignore] repaired {gitignore} — added: {', '.join( missing )}" )

    return is_ignored()


# ---------------------------------------------------------------- header stamping

SELF_RESPIN_NONCE_PREFIX = "SELF-RESPIN-NONCE:"


def atomic_write_text( path, text ):
    """
    Write `text` to `path` so no reader ever sees a partial file.

    Requires:
        - path's parent directory exists

    Ensures:
        - a reader sees either the previous contents or the complete new contents
        - the temp file is in the target's folder, so the rename is atomic
        - the temp file is removed if anything fails before the rename
    """
    tmp = path.with_name( path.name + f".tmp.{os.getpid()}" )
    try:
        with open( tmp, "w" ) as fh:
            fh.write( text )
            fh.flush()
            os.fsync( fh.fileno() )      # durability before the rename, not after
        os.replace( tmp, path )
    finally:
        if tmp.exists():
            try:    tmp.unlink()
            except OSError: pass


def build_self_respin_nonce_line( nonce_uuid, written_at ):
    """
    Produce the freshness stamp `self_respin` reads back before it clears a seat.

    The format mirrors build_nonce_line() in lupin/src/lupin_mcp/self_respin_core.py. The
    reader (verify_memento_content) matches the literal prefix, the exact uuid and a
    parseable aware timestamp within its cycle window (300s by default).

    Requires:
        - nonce_uuid is the uuid the caller generated this cycle
        - written_at is an aware ISO-8601 string; a naive one is rejected as a stale write

    Ensures:
        - returns exactly one line: "SELF-RESPIN-NONCE: <uuid> @ <iso_ts>"
    """
    return f"{SELF_RESPIN_NONCE_PREFIX} {nonce_uuid} @ {written_at}"


def stamp_header( body, persona, sid, slot, written_at, no_post_game_reason=None,
                  correlation=None, self_respin_nonce=None ):
    """
    Give the record its own provenance: session_id and written_at.

    The machine-readable comment is always line 1, so provenance does not depend on the
    author remembering a header. It is the only identity the writer emits.

    Requires:
        - body is the memento markdown as the session wrote it

    Ensures:
        - the text begins with a `<!-- memento-record: ... -->` line carrying persona,
          session_id, written_at and slot
        - no `Written:` or `Written by:` line is added; any the author wrote survive
        - a given `correlation` goes on its own machine line (see POST_GAME_CORRELATION_STAMP)
        - a given `self_respin_nonce` goes last, after the body: the verb refuses a missing
          nonce as a partial write, so a stamp at the end proves the whole record landed. At
          the top it would survive truncation and clear a seat into half a memento
    """
    # Record: store row 547f6565.
    key     = get_stamp_key( sid )
    machine = ( f"<!-- memento-record: persona={persona} {key}={sid} "
                f"written_at={written_at} slot={slot} -->" )
    if no_post_game_reason is not None:
        machine += ( "\n<!-- post-game-waived: "
                     f"by={persona} {key}={sid} at={written_at} "
                     f"reason={no_post_game_reason!r} -->" )
    if correlation is not None:
        machine += "\n" + correlation

    lines = body.lstrip( "\n" ).splitlines()
    lines = [ l for l in lines if not l.startswith( "<!-- memento-record:" ) ]
    lines = [ l for l in lines if not l.startswith( "<!-- post-game-waived:" ) ]
    lines = [ l for l in lines if not l.startswith( POST_GAME_CORRELATION_STAMP ) ]
    # A nonce from a PREVIOUS cycle must never survive into this write — the verb
    # would find a stale uuid, and a re-stamped record carrying two nonce lines is
    # ambiguous about which cycle it proves.
    lines = [ l for l in lines if not l.strip().startswith( SELF_RESPIN_NONCE_PREFIX ) ]

    if no_post_game_reason is not None:
        lines.append( "" )
        lines.append( "---" )
        lines.append( f"**POST-GAME WAIVED** by {persona} ({sid}) at {written_at} — "
                      f"a crew ran and no retro was written. Reason given: {no_post_game_reason}" )

    # 🔨 NO BODY IDENTITY LINES ARE INJECTED ANY MORE — Rick's ruling (a), 2026-09-06, landed
    # 2026-09-11 (row 47f33bba). This used to add `**Written**: <written_at>` and
    # `**Written by**: <persona> (<sid>)` under the title. `cmd_amend` re-stamps only the
    # machine header, so the injected `**Written**` froze at first write while line 1 moved:
    # an amended memento showed a human its OLDEST timestamp first. Line 1 is now the single
    # identity. An author's OWN lines are left exactly as typed (test_memento_io_postgame).

    text = machine + "\n" + "\n".join( lines ).rstrip() + "\n"

    if self_respin_nonce:
        text += ( "\n" + build_self_respin_nonce_line( self_respin_nonce, written_at ) + "\n" )

    return text


def restamp_header_written_at( text, new_written_at ):
    """
    Move the header's `written_at` claim forward to `new_written_at`.

    Requires:
        - new_written_at is an aware ISO-8601 string (the reap verb rejects a naive one)

    Ensures:
        - only the written_at token of the first memento-record header changes
        - returns text unchanged when it has no such header or token; an orphan record is
          adopt's concern, not amend's.
    """
    # Record: store row 69c3829d.
    # The reap verb (lupin/src/lupin_mcp/reap_memento.py) parses this field to prove a memento
    # is fresh. It is a claim about the content, not the file's birthday, so an operation that
    # rewrites the body (amend) must move it, or a current memento reads as stale. Amend only
    # adds content, so stamping now never overstates freshness.
    def _sub( m ):
        """Rewrite the written_at token of one matched header."""
        return re.sub( r"(written_at=)\S+", r"\g<1>" + new_written_at, m.group( 0 ), count=1 )
    return re.sub( r"<!--\s*memento-record:.*?-->", _sub, text, count=1 )


def authored_at( repo_root, path, now ):
    """
    Return when a file was last actually written, as best git and the disk know.

    Ensures:
        - a tracked clean file: the author time of its last commit
        - an untracked or dirty file: its mtime
        - returns None when the file does not exist
    """
    # mtime alone is not enough: git rewrites it on checkout, clone, worktree add, rebase and
    # stash pop, so a retro committed weeks earlier satisfied a 24h window in a fresh worktree.
    # The author time (%at), not the committer time (%ct): rebase, reword, amend, cherry-pick
    # and squash restamp the committer date, which let a refused retro pass 20 seconds later.
    # Not tamper-proof: GIT_AUTHOR_DATE can set %at. It only survives ordinary operations.
    if not path.exists(): return None

    rel    = str( path.relative_to( repo_root ) )
    result = run_git( repo_root, "log", "-1", "--format=%at", "--", rel )
    stamp  = result.stdout.strip()

    # An empty stdout means git has no commit touching this path — untracked, or newly added
    # and never committed. Either way mtime is the honest answer, not a reason to fail.
    if result.returncode == 0 and stamp:
        # ...but if the working copy is dirty, the commit clock understates it. Prefer mtime then.
        dirty = run_git( repo_root, "status", "--porcelain", "--", rel ).stdout.strip()
        if not dirty:
            return datetime.datetime.fromtimestamp( int( stamp ), tz=now.tzinfo )

    try:
        return datetime.datetime.fromtimestamp( path.stat().st_mtime, tz=now.tzinfo )
    except OSError:
        return None


def within_window( path, now, hours=ENGAGEMENT_WINDOW_HOURS, repo_root=None ):
    """
    Say whether a file was last written no longer than `hours` before `now`.

    Ensures:
        - "written" is as authored_at defines it; git's author time for a clean tracked file
        - repo_root=None falls back to mtime, for callers with no repo
    """
    if repo_root is None:
        try:
            written = datetime.datetime.fromtimestamp( path.stat().st_mtime, tz=now.tzinfo )
        except OSError:
            return False
    else:
        written = authored_at( repo_root, path, now )
        if written is None: return False

    return ( now - written ) <= datetime.timedelta( hours=hours )


def is_substantive_post_game( path ):
    """
    Say whether an artifact holds a retrospective or merely exists.

    A gate that a zero-byte or heading-only file passes only checks existence. An
    interrupted /plan-post-game leaves exactly that. cmd_write refuses an empty body too.

    Ensures:
        - returns (bool, detail), where detail explains a rejection in the caller's words
        - True only when the file clears both the byte floor and the non-blank line floor
    """
    try:
        text = path.read_text( errors="replace" )
    except OSError as e:
        return False, f"unreadable ({e.__class__.__name__})"

    n_bytes    = len( text.encode( "utf-8" ) )
    n_nonblank = sum( 1 for line in text.splitlines() if line.strip() )

    if n_bytes < POST_GAME_MIN_BYTES or n_nonblank < POST_GAME_MIN_NONBLANK_LINES:
        return False, ( f"{n_bytes}B / {n_nonblank} non-blank lines "
                        f"(floor: {POST_GAME_MIN_BYTES}B / {POST_GAME_MIN_NONBLANK_LINES} lines)" )
    return True, f"{n_bytes}B / {n_nonblank} non-blank lines"


def crew_records( repo_root, persona_slug, now ):
    """
    List the recent io-slot records of other personas, as evidence an engagement happened.

    Requires:
        - persona_slug is the writing seat's slug; its own records never count

    Ensures:
        - returns the sorted repo-relative paths of qualifying records
        - pointers are excluded, since a pointer is not a seat
        - rescued and unknown records are excluded
        - returns [] when io/mementos/ does not exist
    """
    # A rescue stamps its own clock on an old fragment (one was 553 hours old), so neither
    # mtime nor the header tells a seat that ran tonight from a file copied tonight. Counting
    # `rescued-*` records would fire this gate on every seat forever.
    out = []
    for p in sorted( ( repo_root / "io" / "mementos" ).glob( "*.md" ) ):
        if not HEX8_SUFFIX_RE.search( p.stem ):                   continue  # pointer, not a record
        seat = HEX8_SUFFIX_RE.sub( "", p.stem )
        if seat == persona_slug:                                  continue  # my own seat
        if seat.startswith( "rescued-" ) or seat == "unknown":    continue  # an artifact, not a seat
        if not within_window( p, now, repo_root=repo_root ):      continue
        out.append( str( p.relative_to( repo_root ) ) )
    return out


def post_game_artifacts( repo_root, now ):
    """
    List the post-game artifacts that count for this engagement, and those that do not.

    Ensures:
        - returns (accepted, rejected): repo-relative paths written inside the engagement
          window that also clear the content floor, and (path, reason) pairs for files that
          matched the globs but did not qualify
        - recency is measured with authored_at, not mtime alone
        - substance is a byte and line floor, not a quality judgement; nothing reads the
          retro, so 1,000 bytes of filler passes
    """
    # The rejected list is reported so a seat with a stub, or a retro that looks stale, learns
    # which file was found and why. Otherwise the gate reads as broken and the next move is
    # the escape hatch.
    accepted, rejected = [], []
    for pattern in POST_GAME_GLOBS:
        for p in sorted( repo_root.glob( pattern ) ):
            rel = str( p.relative_to( repo_root ) )
            if p.name.lower() in POST_GAME_EXCLUDED_NAMES:
                continue                                    # the directory's furniture, not a retro
            if not within_window( p, now, repo_root=repo_root ):
                rejected.append( ( rel, "last written outside the "
                                        f"{ENGAGEMENT_WINDOW_HOURS}h window" ) )
                continue
            ok, detail = is_substantive_post_game( p )
            if not ok:
                rejected.append( ( rel, f"too thin to be a retrospective — {detail}" ) )
                continue
            accepted.append( rel )
    return sorted( set( accepted ) ), sorted( set( rejected ) )


def qualifies_for_post_game( repo_root, persona_slug, slot, now ):
    """
    Say whether this write owes a post-game.

    Requires:
        - slot is "io" or "root"

    Ensures:
        - returns (bool, evidence), where evidence is the crew records that fired it
        - slot "io" always returns (False, []): a reaped worker owes a retro deposit, and
          the post-game belongs to the surviving seat, which writes to the root slot
        - a solo run, with no other seat's record inside the window, returns (False, [])
    """
    if slot != "root": return False, []
    evidence = crew_records( repo_root, persona_slug, now )
    return bool( evidence ), evidence


# ---- H3: the content floor cannot tell a retrospective from a design doc -------------
#
# `547f6565` H3, filed by Rachel 🕊️ and reproduced by Clayton 😎 2026-07-18: the content
# floor is a LENGTH check wearing a retrospective check's clothes. A ~1.2KB design doc —
# Purpose / Background / Proposed mechanism / Open questions / Alternatives / Rollout, ZERO
# retrospective content — clears it, EXIT=0. That is the artifact class this very workstream
# produces. Disclosed in the docstring 07-18, never closed.
#
# THE OBVIOUS FIX IS REFUTED, AND IT WAS REFUTED BY MEASUREMENT, NOT BY OPINION.
# Measured 2026-07-26 (María, fae1bbc4) over this repo's whole corpus — 24 real post-games
# vs the 107 other src/rnd documents, which are exactly the design docs H3 names:
#
#   AXIS 1, retrospective VOCABULARY (retro/lesson/got-wrong/surprised/receipts/corrected,
#   9 signal families). NO THRESHOLD SEPARATES THE TWO POPULATIONS:
#       >=1 signal  ->  0/24 real retros refused, but 82/107 design docs PASS (77%)
#       >=3 signals ->  5/24 real retros REFUSED,     27/107 design docs pass
#       >=6 signals -> 24/24 real retros REFUSED,      0/107 design docs pass
#   The seats who write the retros write the design docs, in the same register. The
#   vocabulary is shared, so an instrument aimed at vocabulary is aimed at the wrong axis —
#   and its confidence is unaffected by being wrong, which is what makes it worse than a
#   weak instrument.
#
#   AXIS 2, "does it carry a session-id token" -> 88/107 design docs carry one too. ROW ids
#   and SESSION ids share the 8-hex shape. The shape does not know what it names.
#
# ⇒ WHAT IS BUILT INSTEAD, AND WHAT IT DELIBERATELY IS NOT
# The gate already holds, at fire time, the thing no content check can infer: the CONCRETE
# LIST OF CREW RECORDS that armed it. A retrospective about tonight's run names tonight's
# seats; a design doc names them only by coincidence. That is a CORRELATION check, and it is
# the one axis that is not a proxy.
#
# It is computed, STAMPED, and DISCLOSED — it is NOT a refusal, and that is a decision, not
# a shortcut:
#   · This module's stated stance is that the gate must UNDER-fire rather than block a
#     re-spin at the worst possible moment (see POST_GAME_MIN_BYTES). A new refusal whose
#     false-refusal rate I cannot bound violates that stance.
#   · I CANNOT bound it. Correlation is only testable PROSPECTIVELY: history does not record
#     which crew armed which retro, so there is no corpus to calibrate against. The proxy I
#     could measure (does a retro name any persona still on disk) refused 5 of 24 — and that
#     number is confounded, because `io/mementos/` holds 6 personas today while the corpus
#     spans months of seats whose records are long gone. An under-powered proxy is not
#     evidence of a false-refusal rate; it is evidence that I do not have one.
#   · The stamp is what makes the number obtainable. Every gated write now records whether
#     its retro correlated, on the record, the mirror and the pointer. After N engagements
#     the promote-to-refusal decision is a query instead of a guess.
#
# ⚠️ AND THE STAMP HAS A READER BY CONSTRUCTION, which is the whole reason it is a stamp and
# not a warning line. `2df66816` on this same gate: a WAIVER is written and never READ —
# nothing consumes waiver reasons. A correlation warning printed to stderr would have been
# that defect a second time, filed by the seat that catalogues it. The record is durable,
# mirrored, and read by every successor; stderr is read once, by someone in a hurry.
POST_GAME_CORRELATION_STAMP = "<!-- post-game-correlation:"


def seat_tokens( evidence ):
    """
    Return the names of the crew that armed this gate.

    Requires:
        - evidence is the list of repo-relative record paths from crew_records()

    Ensures:
        - returns (slugs, sids): the persona slugs and 8-hex session ids in those records
        - a filename without the `-<8hex>` suffix contributes nothing
    """
    slugs, sids = set(), set()
    for rel in evidence:
        stem = Path( rel ).stem
        if not HEX8_SUFFIX_RE.search( stem ): continue
        slugs.add( HEX8_SUFFIX_RE.sub( "", stem ) )
        sids.add( stem[ -8: ] )
    return slugs, sids


def post_game_correlation( repo_root, retros, evidence ):
    """
    Say whether the accepted retrospective names the seats it looks back on.

    Requires:
        - retros is the accepted list from post_game_artifacts()
        - evidence is the crew record list that armed the gate

    Ensures:
        - returns (correlated, detail); correlated is True only when an accepted retro names
          an arming seat, by persona slug or session id
        - detail lists (retro_rel, sorted matched tokens) for every accepted retro, with
          zero matches included, so a miss is visible
        - an unreadable retro contributes no match and is not an error: this observes, it
          does not gate
    """
    slugs, sids = seat_tokens( evidence )
    detail      = []
    for rel in retros:
        try:
            low = ( repo_root / rel ).read_text( errors="replace" ).lower()
        except OSError:
            detail.append( ( rel, [] ) )
            continue
        matched = { s for s in slugs if re.search( rf"\b{re.escape( s )}\b", low ) }
        matched |= { s for s in sids if s in low }
        detail.append( ( rel, sorted( matched ) ) )
    return any( m for _, m in detail ), detail


def correlation_stamp( correlated, detail ):
    """
    Return the correlation comment for the record header.

    Ensures:
        - returns the machine-readable comment, or None when no gated write happened
    """
    if not detail: return None
    named = sorted( { m for _, ms in detail for m in ms } )
    return ( f"{POST_GAME_CORRELATION_STAMP} correlated={str( correlated ).lower()} "
             f"retros={len( detail )} seats_named={','.join( named ) if named else 'none'} -->" )


def print_correlation_disclosure( correlated, detail, evidence ):
    """
    Print the correlation result to stderr, on the accept path.

    It gates nothing. It says what the gate can and cannot tell, so an uncorrelated retro
    is visible and not silently equal to a correlated one.
    """
    if not detail: return
    if correlated:
        named = sorted( { m for _, ms in detail for m in ms } )
        print( f"post-game: accepted, and it names the crew it retrospects ({', '.join( named )}).",
               file=sys.stderr )
        return
    print(  "post-game: accepted on the CONTENT FLOOR ALONE — it names none of the seats "
            "that armed this gate.", file=sys.stderr )
    print( f"           armed by {len( evidence )} record(s); accepted retro(s): "
           f"{', '.join( rel for rel, _ in detail )}", file=sys.stderr )
    print(  "           The floor separates a written retrospective from an absent one. It "
            "cannot tell", file=sys.stderr )
    print(  "           a retrospective from a design doc of similar length (547f6565 H3). "
            "Recorded, not refused.", file=sys.stderr )


POST_GAME_VERB_GERUND = { "write": "writing", "amend": "amending" }


def print_post_game_refusal( evidence, near_misses, verb ):
    """
    Print the exit-6 refusal for write and amend to stderr.

    It names any near-miss file and why it did not count. Without that, a seat holding a
    stub or a stale-looking retro reads the refusal as a broken gate and reaches for
    --no-post-game.
    """
    print(  "REFUSED: this engagement owes a POST-GAME and none exists.", file=sys.stderr )
    print( f"         {len( evidence )} other seat(s) wrote records here in the last "
           f"{ENGAGEMENT_WINDOW_HOURS}h — a crew ran, and you are "
           f"{POST_GAME_VERB_GERUND[ verb ]} the memento", file=sys.stderr )
    print(  "         that ends your context. The retro dies with it if you don't write it now.", file=sys.stderr )
    for e in evidence[ :8 ]: print( f"           - {e}", file=sys.stderr )
    if len( evidence ) > 8:  print( f"           ... and {len( evidence ) - 8} more", file=sys.stderr )

    if near_misses:
        print(  "", file=sys.stderr )
        print(  "         Post-game files WERE found, and none of them counted:", file=sys.stderr )
        for rel, why in near_misses[ :8 ]: print( f"           - {rel}\n               {why}", file=sys.stderr )
        if len( near_misses ) > 8: print( f"           ... and {len( near_misses ) - 8} more", file=sys.stderr )

    print(  "", file=sys.stderr )
    print( f"         Run /plan-post-game, then re-run this {verb}.", file=sys.stderr )
    print(  "         Or, if a retro genuinely is not owed:", file=sys.stderr )
    print(  "           --no-post-game \"<reason>\"   (the reason is RECORDED in the memento,", file=sys.stderr )
    print(  "                                        the mirror and the pointer — never silent)", file=sys.stderr )


def pointer_text( record_rel, mirror_abs, record_body, not_written=False ):
    """
    Return the pointer file's contents.

    Ensures:
        - a header names the current record and its mirror, followed by a verbatim copy of
          the record body
        - a plain reader gets the right content and a following reader gets the real path
    """
    # mirror_abs is None for the ephemeral tmp slot — it writes no mirror by design (see
    # is_ephemeral_slot). Say "none (ephemeral slot)" rather than the literal "None".
    mirror_line = f"<!-- mirror:  {mirror_abs} -->" if mirror_abs is not None \
                  else "<!-- mirror:  none (ephemeral slot — no mirror by design) -->"
    if not_written: mirror_line = f"<!-- mirror:  {MIRROR_NOT_WRITTEN} -->"
    header = [
        f"{POINTER_MARK} — NOT THE RECORD. Safe to overwrite; it destroys nothing. -->",
        f"<!-- current: {record_rel} -->",
        mirror_line,
        "<!-- regenerate: python3 $PLANNING_IS_PROMPTING_ROOT/workflow/scripts/memento_io.py regenerate-pointer --persona <p> --slot <io|root|tmp> -->",
        "",
    ]
    return "\n".join( header ) + record_body


# ---------------------------------------------------------------- commands

def cmd_write( args ):
    """
    Write a memento: record, mirror outside the repo and regenerable pointer.

    Requires:
        - cwd (or --repo) is inside a git working tree
        - --persona is given; --session-id may be omitted, so the bridge resolves the
          session's own id (memento-management.md §3.1)
        - content arrives on stdin or via --content-file

    Ensures:
        - on success all three files exist and the record bytes equal the mirror bytes
        - an existing record is never overwritten (exit 3)
        - the record path is gitignored (exit 4 if it cannot be)
        - a crewed engagement (slot root, other seats' records in the window) lands no
          memento without a post-game or a --no-post-game reason (exit 6), and the reason
          is written into the record, mirror and pointer

    Raises:
        - SystemExit (non-zero) on any failed leg; only a kernel persona's record lands unmirrored
    """
    repo_root = find_repo_root( args.repo or Path.cwd() )
    seat_root = find_seat_root( args.repo or Path.cwd() )   # the SEAT's own tree; the root slot lives here, never the main checkout (row 6c64d2f5)

    # THE ANTI-FLIP BANNER, FIRST THING AND BEFORE ANY WORK. This is the seat's re-spin moment
    # — the point of highest attention in the whole lifecycle — and it is the only surface that
    # reports the CHECKER'S SILENCE without depending on the checker's caller existing. It
    # never blocks: the write proceeds either way. See verify_staleness().
    print_verify_staleness_banner( repo_root )

    persona   = slugify( args.persona )
    sid       = resolve_session_id( args.session_id, "write", args.allow_foreign_session_id )   # row 2dbf9618
    written   = datetime.datetime.now().astimezone().isoformat( timespec="seconds" )

    body = Path( args.content_file ).read_text() if args.content_file else sys.stdin.read()
    if not body.strip():
        sys.exit( "REFUSED: memento body is empty — nothing to record." )

    ephemeral = is_ephemeral_slot( args.slot )       # tmp: outside the repo, no mirror, no gitignore
    base      = slot_base_dir( repo_root, args.slot, seat_root ) # io -> repo_root; root -> SEAT_ROOT (row 6c64d2f5); tmp -> the ephemeral base
    rec_rel = record_rel_path( args.slot, persona, sid )
    ptr_rel = pointer_rel_path( args.slot, persona )
    rec_abs = base / rec_rel
    ptr_abs = base / ptr_rel
    mir_abs = None if ephemeral else mirror_path_for( repo_root, rec_rel )

    # 1. IMMUTABILITY — the overwrite is not spellable, and not a thing to remember.
    if rec_abs.exists():
        # WHAT THIS MESSAGE USED TO SAY, and why it was the most dangerous line in the file
        # (F3, María 2026-07-21): "(Same persona, same session? Append to it by hand, or write
        # a new session's record.)". "Append by hand" IS the raw-`Write` bypass — the one path
        # that lands a record with no mirror and no pointer. The refusal an operator is most
        # likely to read was RECOMMENDING the failure mode the whole design exists to remove,
        # and it recommended it at exactly the moment they were looking for a way through.
        # A guard that names the bypass is worse than no guard; it is a guard with directions.
        print( f"REFUSED: record already exists — {rec_abs}", file=sys.stderr )
        print(  "         A record is IMMUTABLE. Nothing overwrites it, including you.", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  Same persona, same session? You want `amend` — it APPENDS under its own", file=sys.stderr )
        print(  "  stamp, then re-mirrors and re-points, in ONE call or it fails loud:", file=sys.stderr )
        print( f"      memento_io.py amend --slot {args.slot} --persona {args.persona!r} "
               f"--session-id {sid}", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  Record exists but has no mirror or a stale pointer (an ORPHAN — a record", file=sys.stderr )
        print(  "  written by a raw tool)? `adopt` — it mirrors and re-points, copy-only:", file=sys.stderr )
        print( f"      memento_io.py adopt --slot {args.slot} --persona {args.persona!r} "
               f"--session-id {sid}", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  Do NOT edit or append to the record with a raw tool. That lands your text", file=sys.stderr )
        print(  "  with a STALE mirror and a stale pointer — the two surfaces anything else", file=sys.stderr )
        print(  "  reads. It looks like it worked.", file=sys.stderr )
        sys.exit( 3 )

    # 1b. POST-GAME GATE (R-1) — refuse to end a crewed engagement with no retro.
    #     Checked BEFORE anything lands: a refusal must cost the caller nothing but a
    #     re-run, and must never leave a half-written record behind.
    #
    #     WHY THIS GATE STAYS ON THE MEMENTO WRITE EVEN THOUGH A MEMENTO IS NOW A THROWAWAY FILE
    #     (Rick's ruling 2026-08-06; kept here so nobody deletes it as dead weight). The gate
    #     never protected the memento FILE. It uses the write as a TRIPWIRE AT A MOMENT — the last
    #     instant before a session loses its context — and making the file ephemeral (the tmp
    #     slot) does not move the moment. The tempting "improvement" is to re-hang it on the
    #     history.md write; that lands too late, because sessions are re-spun all day and by the
    #     end-of-day write the run that needed harvesting is hours gone. A control guarding a
    #     disposable artifact looks like waste right up until you ask what it is timed to.
    #     (It arms only on `--slot root`; `tmp` never arms it, so the ephemeral slot is unaffected.)
    now              = datetime.datetime.now().astimezone()
    owed, evidence     = qualifies_for_post_game( repo_root, persona, args.slot, now )
    retros, near_misses = post_game_artifacts( repo_root, now ) if owed else ( [], [] )
    if owed and not retros and args.no_post_game is None:
        print_post_game_refusal( evidence, near_misses, "write" )
        sys.exit( 6 )

    # 1c. H3 CORRELATION (547f6565) — observed and RECORDED on the accept path, never a
    #     refusal. The content floor cannot tell a retrospective from a design doc; this
    #     says so on the record instead of leaving the two indistinguishable.
    correlated, corr_detail = post_game_correlation( repo_root, retros, evidence ) if retros else ( False, [] )

    rec_abs.parent.mkdir( parents=True, exist_ok=True )

    # 2. CANDOR GUARD — a record that git can see is a record someone commits.
    #    SKIPPED for the ephemeral slot: its record lives OUTSIDE the repo, so there is nothing
    #    for git to see and nothing for check-ignore to say (is_ephemeral_slot).
    #    🔴 GUARD THE TREE THE RECORD LANDS IN, WHICH IS `base` AND NOT ALWAYS `repo_root`.
    #    Once the root slot moved to the seat's own worktree (row 6c64d2f5), asking
    #    `repo_root` this question checks the MAIN checkout about a file sitting in the
    #    WORKTREE — and `check-ignore` answers about the tree you ask, so the guard passes
    #    while the record shows as `??` where it really lives. Measured on a throwaway repo
    #    while building this change. Latent in THIS repo, where the patterns are already
    #    committed and a worktree inherits them — which is why it would have shipped.
    if not ephemeral:
        if not ensure_gitignored( base, rec_rel ):
            print( f"REFUSED: {rec_rel} is NOT gitignored and .gitignore could not be repaired.", file=sys.stderr )
            sys.exit( 4 )
        ensure_gitignored( base, ptr_rel )

    # The slot claim is checked against the placement HERE, before it is stamped into a
    # record that outlives this process. Warning only, by ruling — see slot_placement_warning.
    placement_warning = slot_placement_warning( args.slot, rec_abs, repo_root, seat_root )
    if placement_warning: print( placement_warning, file=sys.stderr )

    text = stamp_header( body, persona, sid, args.slot, written,
                         no_post_game_reason=args.no_post_game if owed else None,
                         correlation=correlation_stamp( correlated, corr_detail ),
                         self_respin_nonce=args.self_respin_nonce )

    # 3. RECORD — written ATOMICALLY (temp in the same directory, then rename).
    #    A plain write_text can leave a truncated file visible under the final name if
    #    the writer dies mid-write, and `self_respin` clears a seat on the strength of
    #    what it reads here. Rename is atomic on the same filesystem, so a reader sees
    #    either the previous record or the complete new one — never half of either.
    atomic_write_text( rec_abs, text )

    # 4. MIRROR — same call, not a second step. Fails loud. Atomic for the same reason.
    #    SKIPPED for the ephemeral slot (mir_abs is None): the mirror exists to survive
    #    `git clean` — i.e. to make a memento durable — and durability is exactly what this
    #    slot is built to NOT have. Mirroring it would rebuild the clutter it deletes.
    mirrored = False
    if not ephemeral:
        def copy_record():
            """Write the mirror atomically, with the record's times."""
            atomic_write_text( mir_abs, text )
            shutil.copystat( rec_abs, mir_abs )
        mirrored = write_mirror_copy( mir_abs, copy_record )

    # 5. POINTER — safe to clobber ONLY once we have checked that what is sitting there is
    #    actually a pointer.
    #
    #    WHAT THIS USED TO ASSUME, and what it cost (María 2026-08-13, recovered from the
    #    DATA02 mirror): the old comment read "safe to clobber; it is not the record" — an
    #    assumption about the path, not a check of the file. When the slot holds LEGACY RECORD
    #    content written straight to the bare path, this line is the last thing that ever
    #    happens to it.
    #
    #    The sharper half is that `memento_record_guard.py` ALREADY detects this and refuses
    #    the raw-`Write` route — and its refusal text names THIS command as the safe way
    #    through, promising it "cannot overwrite anything". Two guards, one belief, and the
    #    one that sounded safe was the destructive one. A guard that redirects to an unguarded
    #    path is worse than no guard: it moves the operator from a route they distrust onto one
    #    they don't.
    #    preserve_bare_slot twins legacy bare-slot content and MIRRORS it — both repo-relative
    #    concepts. The ephemeral base is brand-new each boot and has no mirror, so it is skipped.
    if not ephemeral:
        preserve_bare_slot( repo_root, ptr_rel )
    unmirrored = not ephemeral and not mirrored
    ptr_abs.write_text( pointer_text( rec_rel, mir_abs, text, not_written=unmirrored ) )

    # 6. VERIFY BY EXECUTION, not by assertion. The mirror + gitignore checks are skipped for
    #    the ephemeral slot, which has neither by design (see is_ephemeral_slot).
    problems = []
    if not rec_abs.exists():                   problems.append( f"record missing: {rec_abs}" )
    if not ptr_abs.exists():                   problems.append( f"pointer missing: {ptr_abs}" )
    if mirrored:
        if not mir_abs.exists():               problems.append( f"mirror missing: {mir_abs}" )
        if not problems and sha256_of( rec_abs ) != sha256_of( mir_abs ):
            problems.append( "mirror bytes != record bytes" )
    if not ephemeral:
        # ⚠️ `base`, NOT `repo_root` — the SAME wrong-tree question as the candor guard
        # above, one step later and about the write that already happened.
        if run_git( base, "check-ignore", "-q", str( rec_rel ) ).returncode != 0:
            problems.append( f"record is NOT gitignored: {rec_rel}" )
    if problems:
        for p in problems: print( f"FAILED: {p}", file=sys.stderr )
        sys.exit( 5 )

    # THE INVARIANT, at the seam — see assert_pointer_names_newest. Asserted AFTER the surfaces
    # land and BEFORE the success banner, so a violation is never reported as a success.
    assert_pointer_names_newest( repo_root, args.slot, persona, seat_root=seat_root )

    print_correlation_disclosure( correlated, corr_detail, evidence )
    print( f"RECORD   {rec_abs}" )
    print(  "MIRROR   none (ephemeral slot — no mirror by design)" if ephemeral
            else f"MIRROR   {mir_abs}" if mirrored else f"MIRROR   {MIRROR_NOT_WRITTEN}" )
    print( f"POINTER  {ptr_abs}  -> current: {rec_rel}" )
    print( f"sha256   {sha256_of( rec_abs )}"
           + ( "  (record == mirror)" if mirrored else "" ) )
    return 0


def newest_record( repo_root, slot, persona_slug, seat_root=None ):
    """
    Return the newest record path for (slot, persona), or None.

    Used only to regenerate a lost pointer, never on the normal read path.
    """
    if slot == "io":
        # DERIVED, not hand-copied (row 2f430ee8). This line used to restate
        # `record_rel_path`'s layout as its own glob; `record_glob` now asks the writer.
        # ⚠️ IN SCOPE: the `io` branch only. `tmp` and `else` below still hand-copy their
        # patterns and could be closed the same way — deliberately NOT taken here, because
        # collapsing this conditional touches the seat_root fix documented in the `else`
        # branch and is a wider change than this row was scoped to.
        cands = sorted( repo_root.glob( record_glob( slot, persona_slug ) ) )
    elif slot == "tmp":
        cands = sorted( slot_base_dir( repo_root, slot, seat_root ).glob( f"{persona_slug}-*.md" ) )
    else:
        # 🔴 seat_root THREADED, 2026-09-04. This line used to hardcode `repo_root` while
        # `current_pointer_record` derived the same value from `seat_root` — TWO DERIVATIONS OF ONE
        # VALUE. They coincide in the main checkout and DIVERGE IN EVERY LINKED WORKTREE, so
        # `assert_pointer_names_newest` compared the seat's correct record against the main
        # checkout's older one and exited 11 on a write that was entirely correct.
        # ⇒ AND THE REMEDY IT PRINTED WAS WORSE THAN THE ALARM: `regenerate-pointer` calls this
        # same function, so it re-derived the wrong root and then raised an unhandled ValueError
        # out of `relative_to`. A guard that fails a good write and then breaks its own repair.
        # Krishna diagnosed it; reproduced here at exit 11 before the fix and green after.
        cands = sorted( slot_base_dir( repo_root, slot, seat_root ).glob( f".claude-memento-{persona_slug}-*.md" ) )
    cands = [ c for c in cands if HEX8_SUFFIX_RE.search( c.stem ) ]
    if not cands: return None
    return max( cands, key=lambda p: p.stat().st_mtime )


def resolve_record( repo_root, slot, persona_slug, quiet=False, seat_root=None ):
    """
    Resolve the current record for (slot, persona) by following the pointer.

    Ensures:
        - returns the absolute Path of the record the pointer names, when it exists
        - falls back to newest by mtime only when the pointer is missing or names a
          vanished record, and says so loudly; that fallback must never run silently
        - returns None when there is no record
    """
    base    = slot_base_dir( repo_root, slot, seat_root )
    ptr_abs = base / pointer_rel_path( slot, persona_slug )

    if ptr_abs.exists():
        for line in ptr_abs.read_text().splitlines()[ :5 ]:
            m = re.match( r"<!--\s*current:\s*(.+?)\s*-->", line )
            if m:
                target = base / m.group( 1 )
                if target.exists(): return target
                if not quiet:
                    print( f"WARNING: pointer names a missing record: {target}", file=sys.stderr )

    fallback = newest_record( repo_root, slot, persona_slug, seat_root=seat_root )
    if fallback and not quiet:
        print( f"WARNING: no usable pointer at {ptr_abs} — falling back to newest-by-mtime.", file=sys.stderr )
        print(  "         Run `regenerate-pointer` to restore the pointer.", file=sys.stderr )
    return fallback


def sync_record( repo_root, rec_abs, seat_root=None ):
    """
    Re-mirror a record and refresh the pointer that names it.

    Requires:
        - rec_abs is an existing record inside repo_root

    Ensures:
        - the mirror is byte-identical to the record; for a kernel persona it is not written
        - the pointer carries the record's current content

    Raises:
        - SystemExit(5) if the mirror does not match the record afterwards
    """
    # WHICH SLOT IS THIS RECORD IN? Decide the SLOT first, then ASK `slot_base_dir` for its
    # base — never assume one. This block hardcoded `base = repo_root` for everything that was
    # not tmp, which is the SAME two-derivations defect b8b063c fixed one function away, and
    # which that commit's own closing note asked someone to census: "the remaining exposure is
    # any OTHER caller in this file that resolves a root without seat_root".
    #
    # It failed in the OPPOSITE DIRECTION to the newest_record one, which is why the single
    # error string was seen with its two paths in both orders and read as one flaky site:
    #   newest_record  selected a MAIN-CHECKOUT record and checked it against the SEAT's base
    #   sync_record    took the SEAT's record (correctly followed from the pointer) and checked
    #                  it against the MAIN CHECKOUT
    tmp_base = slot_base_dir( repo_root, "tmp" )
    if _path_is_under( rec_abs, tmp_base ):
        slot = "tmp"
    elif _path_is_under( rec_abs, repo_root / "io" / "mementos" ):
        slot = "io"
    else:
        slot = "root"

    base = slot_base_dir( repo_root, slot, seat_root )
    if slot == "tmp":
        mir_abs = None
        rec_rel = rec_abs.relative_to( base )
        persona = HEX8_SUFFIX_RE.sub( "", rec_rel.stem )
    else:
        rec_rel = rec_abs.relative_to( base )
        mir_abs = mirror_path_for( repo_root, rec_rel )
        mirrored = write_mirror_copy( mir_abs, lambda: shutil.copy2( rec_abs, mir_abs ) )
        stem    = HEX8_SUFFIX_RE.sub( "", rec_rel.stem )
        persona = stem if slot == "io" else stem.replace( ".claude-memento-", "" )

    text    = rec_abs.read_text()
    ptr_abs = base / pointer_rel_path( slot, persona )
    unmirrored = slot != "tmp" and not mirrored
    ptr_abs.write_text( pointer_text( rec_rel, mir_abs, text, not_written=unmirrored ) )
    if unmirrored: return rec_rel, MIRROR_NOT_WRITTEN, ptr_abs

    if mir_abs is not None and sha256_of( rec_abs ) != sha256_of( mir_abs ):
        print( f"FAILED: mirror bytes != record bytes after sync: {mir_abs}", file=sys.stderr )
        sys.exit( 5 )
    return rec_rel, mir_abs, ptr_abs


def cmd_amend( args ):
    """
    Append a stamped amendment to the current record and re-sync it, or fail loudly.

    It is append-only: a correction that erased what it corrects would destroy the
    testimony. The mirror and pointer are re-synced in the same call. Editing
    with a plain tool drifted the mirror the first time its author tried it.

    Requires:
        - a record exists for (slot, persona)
        - amendment text arrives on stdin or via --content-file

    Ensures:
        - on exit 0 the record, mirror and pointer all carry the amendment
        - sha256(record) == sha256(mirror)

    Raises:
        - SystemExit (non-zero) if there is no record to amend, or any leg fails
    """
    repo_root = find_repo_root( args.repo or Path.cwd() )
    seat_root = find_seat_root( args.repo or Path.cwd() )   # the SEAT's own tree; the root slot lives here, never the main checkout (row 6c64d2f5)
    persona   = slugify( args.persona )
    sid       = resolve_session_id( args.session_id, "amend", args.allow_foreign_session_id )   # row 2dbf9618
    stamped   = datetime.datetime.now().astimezone().isoformat( timespec="seconds" )

    # POINTER-COLLISION CHECK, BEFORE THE APPEND. `sync_record` reaches this same path only
    # AFTER the amendment has been written to the record, so relying on it there would leave a
    # mutated record behind a refusal. Stated explicitly rather than left to the fact that
    # resolve_record happens to call it first. See pointer_rel_path (F-1).
    pointer_rel_path( args.slot, persona )

    # 🔴 RESOLVE BY IDENTITY, NOT BY FOLLOWING THE POINTER — store dbca4ba8, option (a),
    # Mr Radio 🦉's call. `write` has always derived its path from (slot, persona, session);
    # `amend` derived its from whatever the pointer happened to name. That asymmetry is the
    # whole defect, and its own refusal text said so: "write derives its path from YOUR
    # identity, so it cannot land on a foreign record."
    #
    # WHAT IT COST — and this describes the pointer AS IT WAS, before row 8f5dc4df made it
    # per-persona. The root pointer `.claude-memento.md` WAS persona-LESS — one file every
    # persona in the repo shares (CLAUDE.md 816e9d8b) — so whoever wrote last owned it, and
    # everyone else's `amend` resolved onto a stranger's record and was refused. Measured on
    # Mr Radio at 56% context: write said "use amend", amend said "use write", adopt said
    # "--allow-older". Three correct refusals forming a loop with no exit, at the moment a
    # seat has least room to debug tooling.
    #
    # ⚠️ AND MY FIRST FIX (76ba960, option (b)) ONLY DOCUMENTED THE WAY OUT. It taught the
    # refusal to name `regenerate-pointer`. That is a better error message attached to a
    # deadlock that still forms — and it made the caller re-point a SHARED pointer, handing
    # the same lockout to whoever came next. Deriving the path removes the deadlock instead.
    #
    # The escape hatch keeps its meaning and moves under the flag that names it: a DELIBERATE
    # cross-seat annotation still follows the pointer, because that is the only case where
    # "whatever the pointer names" is the record you actually mean.
    # 🔴 --allow-foreign-record HAS NO MEANING ON THE ROOT SLOT — refuse it AT THE DOOR.
    # Mr Radio 🦉's call, store dbca4ba8. The flag means "annotate the record the pointer
    # names, on purpose". On `io` that is a real target: the io pointer is persona-SCOPED, so
    # it names a specific seat's record.
    #
    # ⚠️ THE REFUSAL SURVIVES ROW 8f5dc4df BUT ITS REASON DOES NOT, AND SHIPPING THE OLD
    # REASON WOULD BE A FALSE EXPLANATION HANDED TO A USER AT EXIT 9. It used to read: on
    # root the pointer "names whichever persona in the repo wrote last, so the flag targets
    # nobody in particular and the target changes under you between two runs." That was
    # exactly true of the persona-LESS `.claude-memento.md` and is exactly false now — the
    # root pointer is `.claude-memento-<slug>.md` and names YOUR OWN newest record, stably.
    #
    # The flag is still meaningless here, for the opposite reason: what it points at is no
    # longer a stranger's record, it is your own — which is what `amend` writes anyway. So it
    # asks for a special case that is now indistinguishable from the default.
    #
    # It ALREADY failed here, and that is the reason to refuse early rather than leave it:
    # measured on the ORIGINAL script, it got all the way to the post-amend invariant and
    # died at exit 11 with "the pointer does not name the newest record", which blames the
    # POINTER and recommends `regenerate-pointer`. That is a true sentence about the wrong
    # thing — it sends a caller to re-point a shared file when the real answer is that this
    # flag does not apply on this slot. A late failure that misdirects is worse than an early
    # one that explains.
    if args.allow_foreign_record and args.slot == "root":
        print(  "REFUSED: --allow-foreign-record does not apply on the 'root' slot.", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  The flag means 'annotate the record the pointer names, deliberately'. The root", file=sys.stderr )
        print(  "  pointer .claude-memento-<persona>.md is YOUR OWN — so what it names is already", file=sys.stderr )
        print(  "  the record `amend` would write without the flag. There is no other seat to", file=sys.stderr )
        print(  "  reach here, so the flag asks for a special case identical to the default.", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  WHAT TO DO:", file=sys.stderr )
        print(  "    · annotating another SEAT on purpose? that is the 'io' slot, whose pointer IS", file=sys.stderr )
        print( f"      persona-scoped:  memento_io.py amend --slot io --persona <them> ... --allow-foreign-record", file=sys.stderr )
        print(  "    · meant your OWN root record? drop the flag — amend derives that path from", file=sys.stderr )
        print(  "      your identity and no longer needs the pointer at all.", file=sys.stderr )
        sys.exit( 9 )

    if args.allow_foreign_record:
        rec_abs = resolve_record( repo_root, args.slot, persona, seat_root=seat_root )
        if rec_abs is None:
            sys.exit( f"no record to amend for persona={persona} slot={args.slot} in {repo_root}" )
    else:
        rec_abs = slot_base_dir( repo_root, args.slot, seat_root ) / record_rel_path( args.slot, persona, sid )
        if not rec_abs.exists():
            # "no record to amend" is load-bearing PHRASING, not prose — the postgame suite
            # greps it as the contract for "amend is not a create path". Reworded here without
            # it, that contract silently stops being checked.
            print(  "REFUSED: no record to amend — none of YOUR OWN exists.", file=sys.stderr )
            print( f"         looked for : {rec_abs}", file=sys.stderr )
            print( f"         persona    : {persona}", file=sys.stderr )
            print( f"         session id : {sid}", file=sys.stderr )

            # DIAGNOSTIC ONLY — resolved, never amended. eda57c05 required a refusal to name
            # BOTH ids so a seat could tell what it nearly hit. Resolving by identity removes
            # the collision but would also remove that information, and "you have no record"
            # is a thinner answer than "you have no record AND the pointer names someone
            # else's". Reporting what the pointer says is not following it.
            pointed = resolve_record( repo_root, args.slot, persona, quiet=True, seat_root=seat_root )
            if pointed is not None and pointed != rec_abs:
                other_sid = sid_of_record( pointed )
                print( f"         the pointer names : {pointed.name}"
                       + ( f"  (session {other_sid})" if other_sid else "" ), file=sys.stderr )
                print(  "         `amend` no longer follows it — that is what stops an amendment", file=sys.stderr )
                print(  "         landing in a record you did not write (store eda57c05).", file=sys.stderr )
            print(  "", file=sys.stderr )
            print(  "  `amend` derives this path from YOUR identity — it no longer follows the", file=sys.stderr )
            print(  "  pointer, so it can neither land on another seat's record nor be blocked", file=sys.stderr )
            print(  "  by one. If this path does not exist, you have not written yet.", file=sys.stderr )
            print(  "", file=sys.stderr )
            print(  "  WHAT TO DO — write first. This is the fresh-record path for a re-spun seat:", file=sys.stderr )
            print( f"      memento_io.py write --slot {args.slot} --persona {persona!r} --session-id {sid}", file=sys.stderr )
            print(  "", file=sys.stderr )
            print(  "  Meaning to append to ANOTHER seat's record on purpose (a cross-seat", file=sys.stderr )
            print(  "  annotation)? That is the one case that still follows the pointer:", file=sys.stderr )
            print(  "      ... amend --allow-foreign-record", file=sys.stderr )
            sys.exit( 8 )

    # TARGETING CHECK — `amend` accepted --session-id and NEVER CONSULTED IT (2026-07-18,
    # store eda57c05). It resolves by FOLLOWING THE POINTER, so it appended to whoever wrote
    # last: a post-game waiver landed in another seat's record, EXIT 0, success banner naming
    # her file. Immutability was enforced on `write` (which derives its path from identity)
    # and bypassed on `amend` — THE PATH THAT CARRIES THE TRAFFIC, since a record existing is
    # exactly what makes every later update an amend.
    #
    # BOTH SLOTS. `io` was twice cleared as safe because two independent controls asked
    # whether an amend crosses PERSONAS — it does not. Neither asked whether it crosses
    # SESSIONS WITHIN a persona. It does: the io POINTER is persona-scoped while the io
    # RECORD is session-scoped, so a re-spun seat amends its own PREDECESSOR's record.
    # Two controls agreeing on the wrong axis is what produced the confidence to write
    # "do not widen this" into the record.
    rec_sid = sid_of_record( rec_abs )
    if rec_sid is not None and rec_sid != sid and not args.allow_foreign_record:
        print( f"REFUSED: --session-id {sid} does not own the record this would amend.", file=sys.stderr )
        print( f"         resolved record : {rec_abs}", file=sys.stderr )
        print( f"         its session id  : {rec_sid}", file=sys.stderr )
        print( f"         yours           : {sid}", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  The pointer for this (slot, persona) names another session's record, so this", file=sys.stderr )
        print(  "  amendment would land in a file you did not write — stamped correctly, and in", file=sys.stderr )
        print(  "  the wrong place. That SCATTERS your state: the record you wrote, the record", file=sys.stderr )
        print(  "  you amended, and whatever the pointer names can be three different files.", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  WHAT TO DO — write, do not amend:", file=sys.stderr )
        print(  "      memento_io.py write --slot <slot> --persona <you> --session-id <yours>", file=sys.stderr )
        print(  "  `write` derives its path from YOUR identity, so it cannot land on a foreign", file=sys.stderr )
        print(  "  record. This is the fresh-record path for a re-spun seat.", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  If you genuinely mean to append to another session's record (a deliberate", file=sys.stderr )
        print(  "  cross-seat annotation), pass --allow-foreign-record and it will proceed,", file=sys.stderr )
        print(  "  stamped with your identity.", file=sys.stderr )
        sys.exit( 7 )

    body = Path( args.content_file ).read_text() if args.content_file else sys.stdin.read()
    if not body.strip():
        sys.exit( "REFUSED: amendment body is empty — nothing to add." )

    # POST-GAME GATE (R-1) — SAME BAR AS `write`, AND THIS IS THE PATH THAT ACTUALLY CARRIES
    # THE TRAFFIC. Found by dogfooding at the moment of use (2026-07-16): the gate was built on
    # `write` only, and `write` REFUSES a same-session re-spin at the immutability guard before
    # the gate is ever consulted. So a seat re-spun in its own session amends — and sailed
    # straight past a gate that reported itself built. A gate on a door nobody walks through.
    # Its author's own object, at zero distance: the check existing is not the check working.
    now            = datetime.datetime.now().astimezone()
    owed, evidence      = qualifies_for_post_game( repo_root, persona, args.slot, now )
    retros, near_misses = post_game_artifacts( repo_root, now ) if owed else ( [], [] )
    if owed and not retros and args.no_post_game is None:
        print_post_game_refusal( evidence, near_misses, "amend" )
        sys.exit( 6 )

    # H3 CORRELATION (547f6565) — same treatment as `write`, and for the same reason this
    # gate is on `amend` at all: this is the path that carries the traffic.
    correlated, corr_detail = post_game_correlation( repo_root, retros, evidence ) if retros else ( False, [] )
    corr_stamp              = correlation_stamp( correlated, corr_detail )

    key    = get_stamp_key( sid )
    waiver = ""
    if owed and args.no_post_game is not None:
        waiver = ( f"<!-- post-game-waived: by={persona} {key}={sid} at={stamped} "
                   f"reason={args.no_post_game!r} -->\n"
                   f"**POST-GAME WAIVED** by {persona} ({sid}) at {stamped} — a crew ran and no retro "
                   f"was written. Reason given: {args.no_post_game}\n\n" )

    block = ( f"\n\n---\n\n"
              f"<!-- memento-amendment: by={persona} {key}={sid} amended_at={stamped} -->\n"
              f"**AMENDED** {stamped} — {persona} ({sid})\n\n"
              f"{waiver}"
              f"{corr_stamp + chr( 10 ) if corr_stamp else ''}"
              f"{body.strip()}\n" )

    # FRESHNESS RE-STAMP (bug 69c3829d): this append CHANGES the record's content, so the
    # machine header's written_at — a claim about the CONTENT, which the reap verb parses to
    # prove freshness — must move to now. Left unchanged, an amended-current memento read as
    # nearly two hours stale and the reap declared a good record missing. Re-stamp the whole
    # text in memory and write it ONCE, atomically, so the record can never be seen as
    # header-restamped-but-not-yet-appended (or the reverse), and sync_record mirrors a
    # byte-identical file.
    updated = restamp_header_written_at( rec_abs.read_text(), stamped ) + block
    atomic_write_text( rec_abs, updated )

    rec_rel, mir_abs, ptr_abs = sync_record( repo_root, rec_abs, seat_root=seat_root )

    assert_pointer_names_newest( repo_root, args.slot, persona, seat_root=seat_root )

    print_correlation_disclosure( correlated, corr_detail, evidence )
    print( f"RECORD   {rec_abs}  (appended; nothing overwritten)" )
    print(  "MIRROR   none (ephemeral slot — no mirror by design)" if mir_abs is None
            else f"MIRROR   {mir_abs}" if mir_abs == MIRROR_NOT_WRITTEN
            else f"MIRROR   {mir_abs}  (re-synced in the same call)" )
    print( f"POINTER  {ptr_abs}  -> current: {rec_rel}" )
    print( f"sha256   {sha256_of( rec_abs )}"
           + ( "" if mir_abs in ( None, MIRROR_NOT_WRITTEN ) else "  (record == mirror)" ) )
    return 0


def current_pointer_record( repo_root, slot, persona_slug, seat_root=None ):
    """
    Return the record the pointer for (slot, persona) names right now.

    Unlike resolve_record it never falls back to newest by mtime. A caller checking
    whether it would move the pointer backward must not have the answer repaired.

    Requires:
        - slot is "io" or "root"; persona_slug is a slugified persona

    Ensures:
        - returns the absolute Path on the pointer's `current:` line
        - returns None when there is no pointer or no `current:` line
        - the path may not exist; a dangling pointer is a real state for the caller to check
    """
    base    = slot_base_dir( repo_root, slot, seat_root )
    ptr_abs = base / pointer_rel_path( slot, persona_slug )
    if not ptr_abs.exists(): return None

    for line in ptr_abs.read_text().splitlines()[ :5 ]:
        m = re.match( r"<!--\s*current:\s*(.+?)\s*-->", line )
        if m: return base / m.group( 1 )
    return None


def assert_pointer_names_newest( repo_root, slot, persona_slug, deliberate_older=False, seat_root=None ):
    """
    Check that a persona's pointer names that persona's newest record.

    Called after any verb touches a persona's files. It catches, loudly, every route to a
    seat reading an older memento than its latest. It does not replace the guard in
    pointer_rel_path: that stops a destroying write, and this would only see it afterwards.

    Requires:
        - slot is "io" or "root"; persona_slug is a slugified persona
        - the record, mirror and pointer have all been written

    Ensures:
        - returns silently when the pointer names the newest record
        - returns silently when deliberate_older is set (the caller passed --allow-older)
        - returns silently when there is no pointer and no record to compare

    Raises:
        - SystemExit(11) naming both records when the check fails
    """
    # It does not cover the persona fork. `--persona "arnold reviewer"` is another slug with its
    # own pointer, which rightly names its own newest record, so both personas pass while
    # arnold's state is split and `resolve --persona arnold` is stale. Both the fork and the two
    # routes this does catch (a pointer path that is a record path; adopt moving a pointer back)
    # were found on one afternoon. is_record_path is False for a forked pointer name.
    if deliberate_older: return

    newest = newest_record( repo_root, slot, persona_slug, seat_root=seat_root )
    named  = current_pointer_record( repo_root, slot, persona_slug, seat_root=seat_root )
    if newest is None or named is None: return
    if named.resolve() == newest.resolve(): return

    print(  "FAILED: INVARIANT VIOLATED — the pointer does not name the newest record.", file=sys.stderr )
    print( f"        pointer names : {named.name}", file=sys.stderr )
    print( f"        newest record : {newest.name}", file=sys.stderr )
    print(  "", file=sys.stderr )
    print(  "  `resolve` and every naive reader follow the pointer, so the newer record is on", file=sys.stderr )
    print(  "  disk and UNREACHABLE — a re-spun seat would inherit the older state silently.", file=sys.stderr )
    print(  "  Nothing was destroyed; both records are intact. Repair the pointer with:", file=sys.stderr )
    print( f"      memento_io.py regenerate-pointer --slot {slot} --persona {persona_slug!r}", file=sys.stderr )
    print(  "", file=sys.stderr )
    print(  "  This check exists because THREE separate routes to this state were found on one", file=sys.stderr )
    print(  "  afternoon. If you reached it by a fourth, that is the finding — report it.", file=sys.stderr )
    sys.exit( 11 )


def cmd_adopt( args ):
    """
    Adopt an orphan record: mirror it and point at it. Copy only.

    The path comes from (slot, persona, --session-id), never from the pointer, so adopt
    cannot land on a record that identity does not name.

    Requires:
        - a record exists at the path (slot, persona, session id) derives

    Ensures:
        - the record's bytes are not touched
        - on return 0 the mirror is byte-identical and the pointer names and carries it
        - re-running is a no-op
        - the pointer only moves to a record at least as new, unless --allow-older

    Raises:
        - SystemExit(1) if no record exists at the derived path
        - SystemExit(5) if the mirror does not match the record afterwards
        - SystemExit(9) if the pointer path would collide with a record path
        - SystemExit(10) if this would move the pointer back to an older record
    """
    # Record: store row eda57c05.
    # An orphan is what a raw Write leaves behind: a record with no mirror, so `git clean -xdf`
    # takes the only copy, and no pointer, so readers still name the previous record. It is
    # gitignored, so `git status` shows nothing either.
    # There is no "repair" verb that replaces bytes, on purpose: an orphan needs a mirror and a
    # pointer, which sync_record already writes and checks by sha256. A replace leg would make
    # overwriting an immutable record possible, unseen by any PreToolUse hook.
    # The backward check exists because only the forward direction was first tested, and adopting
    # an older record silently hid the newer one at exit 0. A bulk sweep runs adopt in a loop over
    # records of unchecked age, so a re-spun seat would inherit an older memento.
    # Ordering is by mtime: io records are gitignored, so git never restamps them.
    repo_root = find_repo_root( args.repo or Path.cwd() )
    seat_root = find_seat_root( args.repo or Path.cwd() )   # the SEAT's own tree; the root slot lives here, never the main checkout (row 6c64d2f5)
    persona   = slugify( args.persona )
    sid       = short_sid( args.session_id )

    # POINTER-COLLISION CHECK, RUN EARLY AND FOR ITS SIDE EFFECT — `sync_record` computes this
    # same path AFTER it has already copied the mirror, so calling it here is what guarantees a
    # collision refusal costs the caller nothing but a re-run. See pointer_rel_path (F-1).
    pointer_rel_path( args.slot, persona )

    rec_rel = record_rel_path( args.slot, persona, sid )
    # 🔴 seat_root THREADED, row 1d40b477. This line hardcoded `repo_root` while
    # `current_pointer_record` below derives the same value from `seat_root` — TWO DERIVATIONS
    # OF ONE VALUE. They coincide in the main checkout and DIVERGE in every linked worktree, so
    # a root-slot adopt from a worktree looked in the MAIN checkout, where cd1c67d guarantees
    # the record is not, and exited 1 with "no record to adopt" naming the wrong tree.
    # ⇒ AND THE REFUSAL FIRED BEFORE THE BACKWARD-POINTER CHECK BELOW COULD RUN, so Rachel's
    # Finding-3 regression guard (2026-07-21) was structurally UNREACHABLE in every worktree.
    # Measured both directions: pre-fix a worktree adopt of an older record exits 1, not 10.
    rec_abs = slot_base_dir( repo_root, args.slot, seat_root ) / rec_rel

    if not rec_abs.exists():
        print( f"REFUSED: no record to adopt — {rec_abs}", file=sys.stderr )
        print(  "         `adopt` mirrors and re-points a record that ALREADY EXISTS. It does", file=sys.stderr )
        print(  "         not create one — nothing here writes record bytes.", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "         Creating a memento? That is `write`, and it does all three surfaces:", file=sys.stderr )
        print( f"             memento_io.py write --slot {args.slot} --persona {args.persona!r} "
               f"--session-id {sid}", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "         Adopting an orphan someone else's session wrote? Pass THAT session's", file=sys.stderr )
        print(  "         id — it is in the record's own filename, after the persona slug.", file=sys.stderr )
        sys.exit( 1 )

    # REGRESSION CHECK — refuse to move the pointer BACKWARD (Finding 3, Rachel 2026-07-21).
    currently = current_pointer_record( repo_root, args.slot, persona, seat_root=seat_root )
    if ( currently is not None and currently != rec_abs and currently.exists()
         and currently.stat().st_mtime > rec_abs.stat().st_mtime and not args.allow_older ):
        print(  "REFUSED: this adopt would move the pointer BACKWARD, to an OLDER record.", file=sys.stderr )
        print( f"         pointer names now : {currently.name}", file=sys.stderr )
        print( f"         you are adopting  : {rec_abs.name}   (older)", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  The newer record would stay on disk and STOP BEING REACHABLE: `resolve` and", file=sys.stderr )
        print(  "  every naive reader follow the pointer, so a re-spun seat would silently", file=sys.stderr )
        print(  "  inherit the older state. That is the same 'on disk and invisible to the", file=sys.stderr )
        print(  "  mechanism that reads mementos' failure this verb exists to REPAIR.", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  Sweeping a batch of orphans? Adopt them OLDEST-FIRST and this never fires —", file=sys.stderr )
        print(  "  each pointer ends on the newest record for its persona.", file=sys.stderr )
        print(  "", file=sys.stderr )
        print(  "  Genuinely mean to point at the older one (the newer record is corrupt, or a", file=sys.stderr )
        print(  "  mistake)? Say so explicitly:", file=sys.stderr )
        print( f"      memento_io.py adopt --slot {args.slot} --persona {args.persona!r} "
               f"--session-id {sid} --allow-older", file=sys.stderr )
        print(  "  Nothing is destroyed either way — a pointer is regenerable, and", file=sys.stderr )
        print(  "  `regenerate-pointer` rebuilds it from the newest record at any time.", file=sys.stderr )
        sys.exit( 10 )

    before = sha256_of( rec_abs )
    rec_rel, mir_abs, ptr_abs = sync_record( repo_root, rec_abs, seat_root=seat_root )
    after  = sha256_of( rec_abs )

    # BELT AND SUSPENDERS ON THE ONE PROPERTY THIS VERB PROMISES. `sync_record` verifies the
    # mirror; nothing verified that the RECORD came through untouched, and "copy-only" is the
    # entire claim being made here. Asserting it by execution costs one hash.
    if before != after:
        print( f"FAILED: adopt changed the record's bytes — {rec_abs}", file=sys.stderr )
        print( f"        before {before[ :12 ]}  after {after[ :12 ]}", file=sys.stderr )
        sys.exit( 5 )

    # deliberate_older: `--allow-older` makes the divergence a RECORDED CHOICE, not a defect.
    # The invariant still runs on every other adopt, including the whole bulk-sweep path.
    assert_pointer_names_newest( repo_root, args.slot, persona, deliberate_older=args.allow_older, seat_root=seat_root )

    print( f"RECORD   {rec_abs}  (UNCHANGED — adopt never writes record bytes)" )
    mirrored = mir_abs != MIRROR_NOT_WRITTEN
    print( f"MIRROR   {mir_abs}" + ( "  (written/refreshed in this call)" if mirrored else "" ) )
    print( f"POINTER  {ptr_abs}  -> current: {rec_rel}" )
    print( f"sha256   {after}" + ( "  (record == mirror)" if mirrored else "" ) )
    return 0


def cmd_resolve( args ):
    """
    Print the path of the current record for (slot, persona), following the pointer.

    Ensures:
        - prints the absolute record path on success

    Raises:
        - SystemExit(1) if no record can be found
    """
    repo_root = find_repo_root( args.repo or Path.cwd() )
    seat_root = find_seat_root( args.repo or Path.cwd() )   # the SEAT's own tree; the root slot lives here, never the main checkout (row 6c64d2f5)
    persona   = slugify( args.persona )
    rec_abs   = resolve_record( repo_root, args.slot, persona, seat_root=seat_root )
    if rec_abs is None:
        print( f"no record found for persona={persona} slot={args.slot} in {repo_root}", file=sys.stderr )
        sys.exit( 1 )
    print( rec_abs )
    return 0


def cmd_regenerate_pointer( args ):
    """
    Rebuild a pointer from the records on disk.

    Ensures:
        - the pointer names and copies the newest record, so destroying a pointer is free

    Raises:
        - SystemExit(1) if there is no record to point at
    """
    repo_root = find_repo_root( args.repo or Path.cwd() )
    seat_root = find_seat_root( args.repo or Path.cwd() )   # the SEAT's own tree; the root slot lives here, never the main checkout (row 6c64d2f5)
    persona   = slugify( args.persona )
    rec_abs   = newest_record( repo_root, args.slot, persona, seat_root=seat_root )
    if rec_abs is None:
        sys.exit( f"no record found for persona={persona} slot={args.slot} in {repo_root}" )

    base    = slot_base_dir( repo_root, args.slot, seat_root )
    rec_rel = rec_abs.relative_to( base )
    ptr_abs = base / pointer_rel_path( args.slot, persona )
    mir_abs = None if is_ephemeral_slot( args.slot ) else mirror_path_for( repo_root, rec_rel )
    unmirrored = mir_abs is not None and read_persona_id() is not None and not mir_abs.exists()
    ptr_abs.write_text( pointer_text( rec_rel, mir_abs, rec_abs.read_text(), not_written=unmirrored ) )
    print( f"POINTER  {ptr_abs}  -> current: {rec_rel}" )
    return 0


def iter_repo_mementos( repo_root ):
    """
    Yield every memento file in the repo as a repo-relative Path.

    Ensures:
        - covers everything under io/mementos/ and every root .claude-memento*.md
    """
    mem_dir = repo_root / "io" / "mementos"
    if mem_dir.is_dir():
        for p in sorted( mem_dir.rglob( "*.md" ) ):
            yield p.relative_to( repo_root )
    for p in sorted( repo_root.glob( ".claude-memento*.md" ) ):
        yield p.relative_to( repo_root )


def is_bare_slot( repo_root, rel_path ):
    """
    Say whether a path is an overwritable bare slot holding legacy record content.

    A bare slot has a stable path derivable from the persona. It has no session id or date
    in its name, and is not already a pointer.

    Ensures:
        - returns True only for such a path
    """
    # The pointer check comes first and reads the file's first line, not its path. Twinning a
    # pointer makes a junk record that is a copy of a copy, which happened once. Dated or
    # session-suffixed names are already records.
    if is_pointer_file( repo_root / rel_path ): return False

    stem = rel_path.stem
    if stem.startswith( ".claude-memento" ):
        return stem == ".claude-memento"
    if HEX8_SUFFIX_RE.search( stem ): return False
    if DATEISH_RE.search( stem ):     return False
    return True


def preserve_bare_slot( repo_root, ptr_rel ):
    """
    Copy a legacy record sitting at a pointer path, before anything overwrites it.

    Requires:
        - repo_root is a git working tree root
        - ptr_rel is the repo-relative pointer path about to be written

    Ensures:
        - returns None when the path is empty or already holds a real pointer
        - otherwise copies the content to <stem>-legacy-<YYYYMMDD-HHMMSS><suffix>, mirrors
          it and returns that path; nothing is moved or deleted
        - the name cannot collide with a session-id record name
        - a second call finds a pointer and does nothing

    Raises:
        - SystemExit when the copy lands but its mirror does not
    """
    ptr_abs = repo_root / ptr_rel
    if not ptr_abs.exists():                       return None
    if not is_bare_slot( repo_root, ptr_rel ):     return None

    stamp    = datetime.datetime.now().astimezone().strftime( "%Y%m%d-%H%M%S" )
    twin_rel = ptr_rel.with_name( f"{ptr_rel.stem}-legacy-{stamp}{ptr_rel.suffix}" )
    twin_abs = repo_root / twin_rel
    if twin_abs.exists(): return twin_rel          # already twinned this second; nothing owed

    shutil.copy2( ptr_abs, twin_abs )
    mir_abs = mirror_path_for( repo_root, twin_rel )
    if not write_mirror_copy( mir_abs, lambda: shutil.copy2( twin_abs, mir_abs ) ):
        return twin_rel

    if not mir_abs.exists() or sha256_of( twin_abs ) != sha256_of( mir_abs ):
        sys.exit( f"REFUSED: preserved {twin_rel} but could not mirror it to {mir_abs}. "
                  f"Nothing was overwritten; re-run once the mirror root is writable." )

    print( f"PRESERVED {twin_abs}", file=sys.stderr )
    print( f"          (the slot held legacy record content, not a pointer — twinned and "
           f"mirrored before the pointer write)", file=sys.stderr )
    return twin_rel


def bare_slot_twin_for( repo_root, rel_path ):
    """
    Return the surviving copy of a bare slot's content, if one exists.

    Ensures:
        - returns a `-legacy-<stamp>` sibling with identical bytes that is itself mirrored,
          else None
        - compares content, not names: a diverged twin is not this slot's twin
        - never raises
    """
    # The claim "overwriting this slot loses nothing" needs both: the in-repo copy survives the
    # pointer write and the mirror survives `git clean -xdf`.
    try:
        src_sha = sha256_of( repo_root / rel_path )
        for cand in sorted( ( repo_root / rel_path ).parent.glob( f"{rel_path.stem}-legacy-*{rel_path.suffix}" ) ):
            cand_rel = cand.relative_to( repo_root )
            if sha256_of( cand ) != src_sha:                      continue
            mir = mirror_path_for( repo_root, cand_rel )
            if not mir.exists() or sha256_of( mir ) != src_sha:    continue
            return cand_rel
    except Exception:
        return None
    return None


def cmd_migrate( args ):
    """
    Copy a repo's existing mementos into safety. It only copies and can be re-run.

    It twins every overwritable bare slot as `-legacy-<mtime>`, and it mirrors every
    memento outside the repo, which alone survives `git clean -xdf`.

    Requires:
        - --repo (or cwd) is inside a git working tree

    Ensures:
        - no file is moved, renamed or removed
        - re-running skips twins and mirrors whose bytes already match
        - without --apply nothing is written
    """
    repo_root = find_repo_root( args.repo or Path.cwd() )
    mode      = "APPLY" if args.apply else "DRY-RUN (nothing written; pass --apply)"
    print( f"=== migrate {repo_root}  [{mode}]" )

    twinned = skipped_twin = mirrored = skipped_mirror = 0

    def mirror_one( rel ):
        """
        Mirror one file outside the repo unless an identical mirror exists.

        Ensures:
            - returns True only if a new mirror was, or would be, written
            - writes none for a kernel persona
        """
        nonlocal skipped_mirror
        src     = repo_root / rel
        mir_abs = mirror_path_for( repo_root, rel )
        if mir_abs.exists() and sha256_of( mir_abs ) == sha256_of( src ):
            skipped_mirror += 1
            return False
        if read_persona_id() is not None:
            print( f"  MIRROR  {rel}  ->  {MIRROR_NOT_WRITTEN}" )
            return False
        print( f"  MIRROR  {rel}  ->  {mir_abs}" )
        if args.apply: write_mirror_copy( mir_abs, lambda: shutil.copy2( src, mir_abs ) )
        return True

    for rel in list( iter_repo_mementos( repo_root ) ):
        src      = repo_root / rel
        new_twin = None

        # A POINTER is derived — a copy of a record that is already mirrored. Twinning one
        # mints a junk "record"; mirroring one guarantees this run is never a no-op, because
        # the pointer is rewritten on every memento write. Skip both. (Identity comes from
        # the file's own first line, not from a guess about its path.)
        if is_pointer_file( src ): continue

        # (1) TWIN the overwritable bare slots.
        if is_bare_slot( repo_root, rel ):
            twin_rel = rel.with_name( f"{rel.stem}-legacy-{mtime_stamp( src )}.md" )
            twin_abs = repo_root / twin_rel
            if twin_abs.exists():
                skipped_twin += 1
            else:
                print( f"  TWIN    {rel}  ->  {twin_rel}" )
                if args.apply: shutil.copy2( src, twin_abs )
                twinned += 1
                new_twin = twin_rel

        # (2) MIRROR the file itself, and the twin we just minted — in the SAME pass,
        #     so a second run is a genuine no-op rather than a catch-up.
        if mirror_one( rel ): mirrored += 1
        if new_twin is not None and args.apply:
            if mirror_one( new_twin ): mirrored += 1

    # Make future records un-committable in this repo too (the candor guard).
    if args.apply:
        ensure_gitignored( repo_root, Path( ".claude-memento-probe-00000000.md" ) )

    print( f"--- twins: {twinned} new, {skipped_twin} already present" )
    print( f"--- mirrors: {mirrored} new, {skipped_mirror} already present" )
    print( f"--- files removed or renamed: 0  (this script only ever COPIES)" )
    return 0


def is_pointer_file( path ):
    """
    Say whether a file identifies itself as a pointer on its first line.

    Ensures:
        - identity comes from the file's own header, never from its path
    """
    try:
        with Path( path ).open() as fh:
            return fh.readline().startswith( POINTER_MARK )
    except OSError:
        return False


# BARE-SLOT EXEMPTIONS — an ALLOWLIST WITH A DATED REASON PER LINE, ruled by Mr. Radio 🦉
# 2026-07-21 (row 1dd41cde), on the precedent Rick ratified the same day for the TypeScript
# coverage gate.
#
# WHY AN ALLOWLIST AND NOT A "DOCUMENTED RESIDUE". These four slots cannot be cleared: clearing
# a bare slot requires `write --persona <p> --session-id <sid>`, and these belong to dead or
# overflow personas whose session ids would have to be INVENTED. Leaving them as permanent
# findings was the alternative, and it is worse — a checker that can never reach zero teaches
# its reader to ignore the number, which is the same alarm-fatigue failure this row exists to
# avoid. An exemption that is NAMED, DATED and REASONED is visible; a finding nobody can ever
# close is just noise that looks like rigour.
#
# ⚠️ EXEMPT IS NOT INVISIBLE. Every entry PRINTS on every run under its own heading with its
# reason attached. An exemption you cannot see is indistinguishable from a bug in the checker.
#
# ⚠️ ADDING A FIFTH ENTRY REDS THE SUITE ON PURPOSE. `test_exemptions_are_exactly_the_ruled_set`
# pins this dict, so a new exemption cannot be waved in as routine maintenance — someone has to
# change the test, which is where a human notices. The reason string must also start with an
# ISO date and name who ruled it; that is enforced, not requested.
BARE_SLOT_EXEMPTIONS = {
    "io/mementos/sam.md":
        "2026-07-21 Mr. Radio — overflow persona, no live seat. Overflow names are re-granted "
        "after a reap, so any session id written here would misdirect a future worker.",
    "io/mementos/extra-2-854fde50-persona-null.md":
        "2026-07-21 Mr. Radio — overflow slot whose persona resolved to null; the seat is gone "
        "and its session id cannot be recovered from the record.",
    "io/mementos/70cbff3e-focus-mode-prep.md":
        "2026-07-21 Mr. Radio — session-prefixed prep artifact from a dead seat; not a persona "
        "slot, so no persona/session pair exists to write it properly.",
    "io/mementos/766bb609-persona-voice-prep.md":
        "2026-07-21 Mr. Radio — session-prefixed prep artifact from a dead seat; same shape as "
        "70cbff3e above.",
}

EXEMPTION_DATE_RE = re.compile( r"^\d{4}-\d{2}-\d{2} \S" )

VERIFY_RECEIPT_NAME  = ".last-verified"
VERIFY_STALE_SECONDS = 72 * 3600              # ruled by Mr. Radio 🦉 2026-07-21 (row 1dd41cde)


def verify_receipt_path( repo_root ):
    """
    Return where `verify` records that it ran for this repo.

    Ensures:
        - the path is outside the repo, beside the mirror it audits: a receipt in the tree
          would be gitignored, would not survive a clone and would tempt a commit
    """
    return get_mirror_root( repo_root ) / VERIFY_RECEIPT_NAME


def stamp_verify_receipt( repo_root ):
    """
    Record that `verify` ran, best-effort.

    Ensures:
        - a receipt that cannot be written never fails the audit; the error is swallowed
          since the audit's answer is the product
    """
    path = verify_receipt_path( repo_root )
    try:
        path.parent.mkdir( parents=True, exist_ok=True )
        path.write_text( datetime.datetime.now().astimezone().isoformat( timespec="seconds" ) + "\n" )
    except OSError:
        pass


def verify_staleness( repo_root, now=None ):
    """
    Say how long since `verify` last ran against this repo.

    `verify` is called by a SessionStart hook in ~/.claude/settings.json, outside every
    repo and test suite. If that caller disappears the checker goes quiet and the quiet
    reads as health, so `write`, which every seat runs, reports the silence.

    Requires:
        - repo_root is a resolved repo root

    Ensures:
        - returns (is_stale, human_age); human_age is None without a usable receipt
        - returns (True, None) when the receipt is missing: never verified is the worst case
        - returns (False, None) on an unreadable or garbled receipt or clock skew, which are
          receipt bugs that should not train a reader to skip the banner
    """
    # A second caller cannot fix a vanished caller. Deleting the hook now buys a banner within
    # one re-spin, and deleting the banner reddens a test. It is not tamper-proofing: a
    # determined edit removes both. The silence once cost eight days of stale mirrors.
    path = verify_receipt_path( repo_root )
    if not path.exists(): return ( True, None )

    now = now or datetime.datetime.now().astimezone()
    try:
        stamped = datetime.datetime.fromisoformat( path.read_text().strip() )
    except ( OSError, ValueError ):
        return ( False, None )

    age = ( now - stamped ).total_seconds()
    if age < 0: return ( False, None )                       # clock skew: not a finding
    hours = int( age // 3600 )
    human = f"{hours // 24}d {hours % 24}h" if hours >= 24 else f"{hours}h"
    return ( age > VERIFY_STALE_SECONDS, human )


def print_verify_staleness_banner( repo_root ):
    """
    Print a banner to stderr when `verify` has not run recently.

    Ensures:
        - prints nothing when it has run recently
        - reports and never refuses: a memento write must always proceed, or a record is
          lost to a nag
    """
    stale, human = verify_staleness( repo_root )
    if not stale: return

    # TWO HEADLINES, BECAUSE THEY ARE TWO DIFFERENT FACTS. The first draft said "NO verify HAS
    # RUN … last run: 4d 4h ago", which contradicts itself in its own sentence — and a banner a
    # reader has to reconcile is a banner they learn to skim. Never-run and gone-stale get their
    # own words.
    headline = ( "!!! `verify` HAS NEVER RUN AGAINST THIS REPO."
                 if human is None else
                 f"!!! `verify` HAS NOT RUN AGAINST THIS REPO IN {human}." )
    print( "", file=sys.stderr )
    print( headline, file=sys.stderr )
    print(  "    The mirror-divergence checker is not being called. Findings accumulate unseen;", file=sys.stderr )
    print(  "    that is how a mirror went eight days stale with nothing reporting it (a18bfec9).", file=sys.stderr )
    print( f"    Run: memento_io.py verify --repo {repo_root}", file=sys.stderr )
    print( "", file=sys.stderr )


def linked_worktrees( repo_root ):
    """
    List this repo's linked worktrees, wherever they live.

    It asks git, not the filesystem: a walk from the repo root misses worktrees outside
    it, and two of six on lupin lived under /tmp.

    Requires:
        - repo_root is a resolved repo root

    Ensures:
        - yields absolute Paths of linked worktrees only; the main tree is the canonical slot
        - yields nothing when git is unavailable, times out or reports nothing; the caller
          states the boundary of that empty result
    """
    try:
        result = subprocess.run( [ "git", "-C", str( repo_root ), "worktree", "list", "--porcelain" ],
                                 capture_output=True, text=True, timeout=10 )
    except ( OSError, subprocess.SubprocessError ):
        return
    if result.returncode != 0: return

    for line in result.stdout.splitlines():
        if not line.startswith( "worktree " ): continue
        path = Path( line[ len( "worktree " ): ].strip() ).resolve()
        if path != repo_root.resolve(): yield path


def out_of_scope_slots( repo_root ):
    """
    List the records iter_repo_mementos does not cover, so verify can name them.

    Two populations sit outside the repo scan. One is root-slot records in linked worktrees,
    which live in the seat's own tree. The other is the `tmp` base, which is ephemeral with no
    mirror and no gitignore.

    Requires:
        - repo_root is a resolved repo root

    Ensures:
        - returns ( worktree_records, tmp_records, searched ): two lists of absolute Paths
          and a description of the space covered
        - `searched` is returned even when both lists are empty, so a null names its boundary
        - read only, and creates no findings
        - never raises: an unreadable worktree or a missing tmp base is named in `searched`
    """
    # Do not widen iter_repo_mementos to cover these; its name says it is repo-scoped. Before
    # this, a correctly placed worktree record read as an orphan mirror.
    worktree_records = []
    trees            = list( linked_worktrees( repo_root ) )
    for wt in trees:
        try:
            worktree_records.extend( sorted( wt.glob( ".claude-memento-*.md" ) ) )
        except OSError:
            continue

    tmp_base    = slot_base_dir( repo_root, "tmp" )
    tmp_records = []
    try:
        if tmp_base.is_dir():
            tmp_records = sorted( q for q in tmp_base.glob( "*.md" ) if HEX8_SUFFIX_RE.search( q.stem ) )
    except OSError:
        pass

    searched = ( f"{len( trees )} linked worktree(s) for root-slot records"
                 f" + the tmp base {tmp_base}" )
    return worktree_records, tmp_records, searched


def find_misdirected_mementos( repo_root ):
    """
    Find memento records that landed where no reader will look.

    A tree walk finds decoy `io/mementos/` folders made by a relative write from a
    subdirectory. Only `git worktree list` finds a linked worktree's slot (linked_worktrees).

    Requires:
        - repo_root is a resolved repo root

    Ensures:
        - returns (hits, searched): absolute Paths and a description of the space covered
        - the canonical slot is never a hit
        - `searched` is returned even when hits is empty, so a null names its boundary
    """
    # Record: store row af0c5700.
    canonical = ( repo_root / "io" / "mementos" ).resolve()
    hits      = []

    def is_misdirected( p ):
        """
        Say whether `p` is off the canonical slot and belongs to this repo.

        Ensures:
            - a record in a nested repo is not misdirected: it has its own git toplevel
              and that is its canonical slot
        """
        # Record: store row af0c5700.
        # Without the nested-repo exclusion the sweep was all false positives on lupin: the five
        # records in src/lupin-mobile/io/mementos/. Ask the file's own repo, not the path shape.
        if p.parent.resolve() == canonical: return False
        try:
            top = subprocess.run( [ "git", "-C", str( p.parent ), "rev-parse", "--show-toplevel" ],
                                  capture_output=True, text=True, timeout=10 )
        except ( OSError, subprocess.SubprocessError ):
            return False                                  # cannot resolve => do not accuse
        if top.returncode != 0: return False
        return Path( top.stdout.strip() ).resolve() == repo_root.resolve()

    for p in sorted( repo_root.rglob( "io/mementos/*.md" ) ):
        if is_misdirected( p ): hits.append( p )

    # Worktrees are found by ENUMERATION, not by walking, and their records are misdirected by
    # construction: a linked worktree's `io/mementos/` belongs to this repo yet is not the
    # canonical slot — and `git worktree prune` deletes it.
    worktrees = list( linked_worktrees( repo_root ) )
    for wt in worktrees:
        for p in sorted( wt.rglob( "io/mementos/*.md" ) ):
            if p.parent.resolve() != canonical and p not in hits: hits.append( p )

    searched = ( f"{repo_root}/**/io/mementos/ plus {len( worktrees )} linked worktree(s)"
                 + ( f" ({', '.join( str( w ) for w in worktrees )})" if worktrees else "" ) )
    return hits, searched


def iter_mirror_mementos( repo_root ):
    """
    Yield every mirrored memento as a path relative to the mirror root.

    Ensures:
        - the paths compare directly with iter_repo_mementos', so an orphan mirror is a
          set difference
        - yields nothing when the mirror root does not exist; naming that is the caller's job
    """
    mir_root = get_mirror_root( repo_root )
    if not mir_root.is_dir(): return
    for p in sorted( mir_root.rglob( "*.md" ) ):
        yield p.relative_to( mir_root )


WAIVER_RE = re.compile(
    r"<!--\s*post-game-waived:\s*by=(?P<by>.*?)\s+(?:session_id|persona_id)=(?P<sid>\S+)\s+"
    r"at=(?P<at>\S+)\s+reason=(?P<reason>.*?)\s*-->" )

CORRELATION_RE = re.compile(
    r"<!--\s*post-game-correlation:\s*correlated=(?P<correlated>true|false)\s+"
    r"retros=(?P<retros>\d+)\s+seats_named=(?P<seats>\S+)\s*-->" )


def unrepr( raw ):
    """
    Decode the string a `reason=` field holds as repr().

    Ensures:
        - returns the decoded string
        - returns the raw text unchanged when it does not decode, so a malformed record's
          escape is still reported
    """
    try:
        import ast
        value = ast.literal_eval( raw )
        return value if isinstance( value, str ) else raw
    except ( ValueError, SyntaxError ):
        return raw


def escapes_in( text ):
    """
    Return every recorded escape in one memento's text.

    Requires:
        - text is a memento record's full contents

    Ensures:
        - returns ( waivers, correlations ): waivers are { by, session_id, at, reason },
          correlations are { correlated: bool, retros: int, seats: str }
        - finds every occurrence: amend appends a waiver per amendment, so one record can
          hold several
        - a malformed stamp contributes nothing and raises nothing
    """
    waivers = [ { "by"         : m.group( "by" ),
                  "session_id" : m.group( "sid" ),
                  "at"         : m.group( "at" ),
                  "reason"     : unrepr( m.group( "reason" ) ) }
                for m in WAIVER_RE.finditer( text ) ]
    correlations = [ { "correlated" : m.group( "correlated" ) == "true",
                       "retros"     : int( m.group( "retros" ) ),
                       "seats"      : m.group( "seats" ) }
                     for m in CORRELATION_RE.finditer( text ) ]
    return waivers, correlations


def cmd_waivers( args ):
    """
    Print the recorded post-game escapes, so they get read.


    It is not a gate. A waiver is an authorized act, and finding one leaves the exit code
    unchanged. Judging them is a person's job.

    Requires:
        - --repo (or cwd) is inside a git working tree

    Ensures:
        - prints each `--no-post-game` waiver (by, session, at, reason) and each post-game
          stamped `correlated=false`, which named no seat that armed the gate,
          grouped per record, in-repo records first, then mirror-only ones
        - prints the scanned counts on every run
        - read only: writes, moves and deletes nothing
        - exit 0 when at least one memento file was scanned, findings included
        - exit 4 when nothing was scanned, since "no waivers" would then mean nothing
    """
    # Record: store row 2df66816.
    # It scans the mirror too: a clobbered record's only copy may be there.
    # Both waivers then on record were taken by the gate's own authors, the only people who
    # would have known where to look. The counts are printed because a wrong --repo, a fresh
    # clone or a renamed folder would otherwise print a clean-looking zero. The correlation
    # stamp was justified as having a reader, and this is that reader. The verb lives beside the
    # gate because an audit script elsewhere is one more thing to remember.
    repo_root = find_repo_root( args.repo or Path.cwd() )
    mir_root  = get_mirror_root( repo_root )

    # POINTERS ARE EXCLUDED, and this was a MEASURED defect in the first version of this verb,
    # not a precaution. A pointer is a DERIVED COPY of a record — same bytes, same waiver stamp —
    # so counting both reported "2 recorded" for ONE waiver taken once. The first test to assert
    # an exact count caught it; every earlier eyeball of the real corpus had read the inflated
    # number as correct because two live waivers happened to be in two unpointed records.
    # `cmd_verify` excludes pointers from its mirror requirement for the same reason: a derived
    # copy is not an independent fact about the repo.
    sources = [ ( rel, repo_root / rel, "repo" ) for rel in iter_repo_mementos( repo_root )
                if not is_pointer_file( repo_root / rel ) ]
    in_repo = { rel for rel, _, _ in sources }
    # Mirror-only records ONLY. A mirrored record whose in-repo copy exists is the same
    # record; listing it twice would inflate every count this command reports.
    sources += [ ( rel, mir_root / rel, "mirror-only" )
                 for rel in iter_mirror_mementos( repo_root )
                 if rel not in in_repo and not is_pointer_file( mir_root / rel ) ]

    scanned, waived, uncorrelated, unreadable = 0, [], [], []
    stamped = 0                                  # correlation stamps SEEN — the denominator
    for rel, abs_path, origin in sources:
        try:
            text = abs_path.read_text( errors="replace" )
        except OSError as e:
            unreadable.append( ( rel, origin, str( e ) ) )
            continue
        scanned += 1
        waivers, correlations = escapes_in( text )
        stamped += len( correlations )
        for w in waivers:
            waived.append( ( rel, origin, w ) )
        for c in correlations:
            if not c[ "correlated" ]:
                uncorrelated.append( ( rel, origin, c ) )

    if scanned == 0:
        print( f"SCANNED NOTHING — no memento files found.", file=sys.stderr )
        print( f"  repo   {repo_root}", file=sys.stderr )
        print( f"  mirror {mir_root}", file=sys.stderr )
        print(  "  This is NOT a clean audit. io/mementos/ is gitignored and does not survive",
                file=sys.stderr )
        print(  "  a clone; check --repo, or that the directory has not been renamed.",
                file=sys.stderr )
        return 4

    if waived:
        print( f"POST-GAME WAIVERS — {len( waived )} recorded:" )
        for rel, origin, w in sorted( waived, key=lambda t: t[ 2 ][ "at" ] ):
            print( f"  {w[ 'at' ]}  {w[ 'by' ]} ({w[ 'session_id' ]})  [{origin}] {rel}" )
            print( f"      reason: {w[ 'reason' ]}" )
    else:
        print( f"POST-GAME WAIVERS — none, across {scanned} record(s) read." )

    if uncorrelated:
        print( f"\nUNCORRELATED POST-GAMES — {len( uncorrelated )} accepted on the content floor alone:" )
        for rel, origin, c in uncorrelated:
            print( f"  retros={c[ 'retros' ]} seats_named={c[ 'seats' ]}  [{origin}] {rel}" )
        print(  "  These cleared the length/substance floor while naming none of the seats that" )
        print(  "  armed the gate (547f6565 H3). Recorded, never refused — see the module header." )
    elif stamped:
        print( f"\nUNCORRELATED POST-GAMES — none, across {stamped} correlation stamp(s) read." )
    else:
        # THE DENOMINATOR IS THE FINDING. "No uncorrelated post-games" and "no correlation
        # stamps exist yet" are opposite facts, and this command was written to close exactly
        # that gap for the waiver — printing a bare zero here would reopen it one signal over,
        # in the same run, on the same page. The stamp shipped 2026-07-26; a corpus written
        # before it carries none, and that is not evidence about correlation.
        print(  "\nUNCORRELATED POST-GAMES — NO CORRELATION STAMPS EXIST YET (0 read)." )
        print(  "  This is a DENOMINATOR OF ZERO, not a clean result: no gated write in this" )
        print(  "  corpus was made since the stamp shipped. It says nothing about correlation." )

    if unreadable:
        print( f"\nUNREADABLE — {len( unreadable )}, reported rather than skipped:" )
        for rel, origin, err in unreadable:
            print( f"  [{origin}] {rel}: {err}" )

    print( f"\nscanned {scanned} record(s)"
           f"  ({len( in_repo )} in-repo, {len( sources ) - len( in_repo )} mirror-only)"
           f"  repo={repo_root.name}" )
    return 0


def cmd_verify( args ):
    """
    Audit a repo's mementos and report every divergence.

    It ranks neither copy when repo and mirror disagree: the header dates the write, not
    the authorship, and mtime dates the last copy. It prints both digests for a person.
    Pointers need no mirror, being regenerable copies of mirrored records.

    Requires:
        - --repo (or cwd) is inside a git working tree

    Ensures:
        - prints one classified line per finding: BARE-SLOT, UNMIRRORED or drifted
        - prints orphan mirrors as a notice with a count on every run, never fatal, since
          the mirror is an archive and the only remedy would be deletion
        - prints the scanned counts always, and every clean record under --show-ok
        - read only: writes, moves and deletes nothing
        - exit 0 only when at least one memento file was scanned and nothing was found
        - exit 1 when any finding was raised
        - exit 4 when the repo's scan set was empty
    """
    # Record: store row a18bfec9.
    # A hand-written bare slot `io/mementos/<persona>.md` is a record at a pointer path with no
    # mirror update, which went unnoticed for eight days. The earlier verify had three gaps: it
    # could not name that cause (it read as an ordinary stale mirror); it never asked of the
    # mirror whether the repo record still exists, which is the sign of a clobbered record; and
    # a scan of nothing (`0/0`) exited 0. A gitignored io folder does not survive a clone.
    repo_root = find_repo_root( args.repo or Path.cwd() )
    mir_root  = get_mirror_root( repo_root )

    files    = list( iter_repo_mementos( repo_root ) )
    records  = []
    pointers = []
    for rel in files:
        ( pointers if is_pointer_file( repo_root / rel ) else records ).append( rel )

    findings = []                                        # (class, rel, [detail lines])
    ok_recs  = []
    exempted  = []                                       # bare slots ruled exempt, still printed
    preserved = []                                       # bare slots whose content has a verified in-repo twin
    for rel in records:
        src     = repo_root / rel
        mir_abs = mirror_path_for( repo_root, rel )

        # BARE-SLOT is reported INDEPENDENTLY of mirror parity, because it is a different
        # hazard: the record sits at a path the pointer writer overwrites UNCONDITIONALLY on
        # every memento write. A mirrored bare slot is still one write away from being gone
        # in-repo, so a clean mirror does not retire the finding.
        #
        # AN IN-REPO TWIN IS A DIFFERENT FACT, AND IT DOES RETIRE THE RISK (row 9317f07a). The
        # paragraph above is right and stays: a MIRROR does not answer the in-repo hazard. A
        # `-legacy-<stamp>` twin does — it sits in the repo, at a name the pointer writer cannot
        # target, so the clobber costs nothing. Two different states were printing as one alarm:
        # "this record is one write from gone" and "this slot is untidy; the content is safe at
        # two other paths". Reported identically, the second teaches the reader to discount the
        # first — and the first is the one that means data loss. So a TWINNED bare slot is now a
        # notice, an UNTWINNED one is still a finding, and the split is measured per slot rather
        # than assumed from whether a migrate was run.
        twin = bare_slot_twin_for( repo_root, rel ) if is_bare_slot( repo_root, rel ) else None
        if is_bare_slot( repo_root, rel ) and rel.as_posix() in BARE_SLOT_EXEMPTIONS:
            # RULED EXEMPT, AND STILL PRINTED. See BARE_SLOT_EXEMPTIONS for why these four
            # cannot be cleared and why a permanent unclearable finding was the worse option.
            exempted.append( rel )
        elif twin is not None:
            # PRESERVED — the content survives the next pointer write. Still printed, with the
            # clear step, because the slot IS untidy and somebody should eventually land a real
            # record here; it just is not a data-loss finding any more.
            preserved.append( ( rel, twin ) )
        elif is_bare_slot( repo_root, rel ):
            # THE REMEDY IS TWO STEPS AND THE FIRST ONE DOES NOT CLEAR THIS FINDING. Written
            # here as one line pointing at `migrate --apply`, then corrected after running it on
            # the real corpus: migrate TWINS a bare slot and never removes it, so all 7 findings
            # survived a successful migration (18 UNMIRRORED and 3 DRIFTED did clear). A remedy
            # line that does not clear the finding it is attached to trains its reader to
            # disbelieve the finding, which is worse than printing no remedy at all.
            #
            # `regenerate-pointer` is NOT the second step either — measured, it REFUSES with
            # "no record found": a `-legacy-<date>` twin is not a session-id'd record, so
            # `resolve` cannot see it. Only a real `write` restores a pointer here, and it needs
            # a session id no heuristic can supply — which is the same reason this verb reports
            # instead of repairing.
            findings.append( ( "BARE-SLOT", rel, [
                "record content sitting at a POINTER path — the next pointer write overwrites it",
                f"step 1, PRESERVE: memento_io.py migrate --repo {repo_root} --apply",
                "         twins the content immutably. THIS FINDING REMAINS — migrate never removes a bare slot.",
                "step 2, CLEAR:    memento_io.py write --slot io --persona <p> --session-id <sid>",
                "         lands a record and writes a real pointer over this path. The session id is yours to supply.",
            ] ) )

        if not mir_abs.exists():
            findings.append( ( "UNMIRRORED", rel, [
                f"no mirror at {mir_abs}",
                f"remedy: memento_io.py migrate --repo {repo_root} --apply",
            ] ) )
        elif sha256_of( mir_abs ) != sha256_of( src ):
            findings.append( ( "DRIFTED", rel, [
                f"repo   sha256 {sha256_of( src )[ :16 ]}  mtime {mtime_stamp( src )}",
                f"mirror sha256 {sha256_of( mir_abs )[ :16 ]}  mtime {mtime_stamp( mir_abs )}",
                "NOT RANKED — `Written:` is stamped at write time and mtime is copy time;"
                " neither dates the CONTENT. Read both before choosing.",
            ] ) )
        else:
            ok_recs.append( rel )

    # THE OTHER DIRECTION. Everything above walks the repo; nothing above would notice a record
    # that VANISHED from it. Pointers are excluded from this side too — a mirrored pointer whose
    # slot was later re-pointed is derived churn, not loss.
    repo_set = set( files )

    # 🔴 A LIVE SEAT'S RECORD IS NOT AN ORPHAN, AND BEFORE THIS IT READ AS ONE (Tiberius 👑,
    # 2026-09-04). Since `cd1c67d` the root slot lives in the SEAT's own tree, so a
    # correctly-placed record is absent from a REPO-scoped walk while its mirror — which is
    # repo-keyed, deliberately, and must stay so — is present. The subtraction below is by
    # FILENAME because that is exactly what `mirror_path_for` keys the mirror on.
    #
    # ⚠️ This is a SCOPE correction, not a leniency: an orphan whose name matches no live
    # worktree record is still reported. What changes is that the checker stops calling a
    # healthy seat's memento damage.
    wt_records, tmp_records, oos_searched = out_of_scope_slots( repo_root )
    live_names = { q.name for q in wt_records }

    orphans  = [ rel for rel in iter_mirror_mementos( repo_root )
                 if rel not in repo_set
                 and not is_pointer_file( mir_root / rel )
                 and rel.name not in live_names ]

    print( f"=== verify {repo_root}" )
    print( f"--- mirror root : {mir_root}" )
    print( f"--- scanned     : {len( files )} in-repo memento file(s) "
           f"= {len( records )} record(s) + {len( pointers )} pointer(s), "
           f"plus {len( orphans )} orphan mirror(s)" )

    # NAME WHAT WAS NOT SCANNED. `iter_repo_mementos` is REPO-scoped by design and stays that
    # way; this block is how a reader tells that from "the checker did not look". It prints on
    # EVERY run, including the zero case, and it raises no finding and moves no exit code.
    print( f"--- OUT OF SCOPE: {len( wt_records )} worktree root-slot record(s), "
           f"{len( tmp_records )} tmp record(s)   searched: {oos_searched}" )
    for q in wt_records:
        print( f"  WORKTREE-ROOT {q}" )
        print(  "                a live seat's own root memento — repo-scoped checks cannot see it, and it is NOT an orphan" )
    for q in tmp_records:
        print( f"  TMP-EPHEMERAL {q}" )
        print(  "                ephemeral by design — outside the repo, no mirror, no gitignore, boot-wiped" )

    # EXIT 4, AND IT IS THE POINT OF THE REWRITE. A scan set of zero has nothing to be clean
    # about, so reporting it as clean is a lie the old exit code told. Named before the findings
    # loop because there cannot BE findings here — the silence is the finding.
    #
    # The condition is the REPO's file count alone, deliberately: a repo holding nothing while
    # the mirror holds records is the WORST version of this state, not an exempt one — every
    # record is gone from the tree — so the orphan list prints here as the diagnosis rather than
    # buying an exit 0.
    if not files:
        print( "!!! NOTHING SCANNED — this is NOT a clean result." )
        print( f"    No memento files under {repo_root / 'io' / 'mementos'} and none at the repo root." )
        print( "    Likely: wrong --repo, or a fresh clone/worktree (the directory is GITIGNORED "
               "BY DESIGN and does not survive one)." )
        if orphans:
            print( f"    The mirror holds {len( orphans )} record(s) this repo does not — "
                   "it is currently the ONLY copy of them:" )
            for rel in orphans: print( f"      {mir_root / rel}" )
        return 4

    for cls, rel, details in findings:
        print( f"  {cls:<14}{rel}" )
        for line in details: print( f"                {line}" )

    # ORPHAN MIRRORS ARE A NOTICE, NOT A FINDING — and the demotion was measured, not assumed.
    # Built first as a finding, it fired 10 times on a green peer suite whose fixture shares one
    # mirror home across tests. Chasing that surfaced the real reason it cannot carry an exit
    # code: THE MIRROR IS AN ARCHIVE BY DESIGN. It exists to survive `git clean -xdf`, so a
    # record that legitimately leaves the repo — archived, moved, cleaned — leaves an orphan
    # FOREVER, and the only act that would clear it is deleting the safety copy. A finding whose
    # sole remedy is destroying the thing it protects is one people learn to ignore, or worse,
    # obey. So it prints on EVERY run, with names and a count, and never fails the build:
    # visible always, fatal never. What it is genuinely good for is answering "did something
    # vanish from the repo?" — a question a human must judge, which is why it stops at telling.
    print( f"--- ORPHAN MIRRORS (notice, not a finding — the mirror is an archive): {len( orphans )}" )
    for rel in orphans:
        print( f"  ORPHAN-MIRROR {rel}" )
        print( f"                mirrored at {mir_root / rel} with NO in-repo counterpart" )
        print(  "                deleted, renamed, or clobbered in-repo — the mirror is now the only copy" )

    # PRINT THE CLEAN CASES. Counts always; the full roster under --show-ok. A reader who cannot
    # see WHAT was checked cannot tell a clean bill of health from a checker that skipped it.
    # EXEMPT IS PRINTED, ALWAYS, WITH ITS REASON. An exemption you cannot see is
    # indistinguishable from a bug in the checker — and the whole argument for allowlisting
    # these rather than carrying them as permanent findings was that a NAMED, DATED, REASONED
    # exclusion is honest where an unclearable finding is just noise. Hiding them would give
    # back the dishonesty the exemption was meant to remove.
    # MISDIRECTED — records that landed where nobody reads. Reported as FINDINGS because,
    # unlike an orphan mirror, this one HAS a non-destructive remedy: move the content to the
    # canonical slot via `write`. The searched space prints even when the result is empty,
    # because a null that does not name its boundary reads as "nothing is wrong" when it may
    # only mean "I did not look there" — and this sweep's boundary was wrong in its first
    # design (a tree walk cannot see a worktree under /tmp).
    misdirected, searched = find_misdirected_mementos( repo_root )
    print( f"--- MISDIRECTED : {len( misdirected )}   searched: {searched}" )
    for p in misdirected:
        print( f"  MISDIRECTED   {p}" )
        print( f"                not at the canonical slot {repo_root / 'io' / 'mementos'} — nobody reads this path" )
        findings.append( ( "MISDIRECTED", p, [] ) )

    # PRESERVED — A NOTICE, AND THE DEMOTION IS EARNED PER SLOT, NOT PER MIGRATION. Each of
    # these was checked individually: an in-repo `-legacy-<stamp>` twin with IDENTICAL bytes,
    # itself mirrored. That is what makes the clobber free — not the fact that somebody ran a
    # migrate, which is a claim about an action rather than about this slot. If the twin is ever
    # edited, deleted, or loses its mirror, the slot silently returns to the FINDINGS list above,
    # because the test is re-run from the bytes on every pass.
    print( f"--- PRESERVED   (notice, not a finding — content twinned in-repo AND mirrored): {len( preserved )}" )
    for rel, twin in preserved:
        print( f"  PRESERVED     {rel}" )
        print( f"                bare slot, but the content survives at {twin} (byte-identical, mirrored)" )
        print(  "                the next pointer write costs nothing. To tidy the slot, land a real record:" )
        print(  "                memento_io.py write --slot io --persona <p> --session-id <sid>" )

    print( f"--- EXEMPT      : {len( exempted )} bare slot(s) ruled not-clearable" )
    for rel in exempted:
        print( f"  EXEMPT        {rel}" )
        print( f"                {BARE_SLOT_EXEMPTIONS[ rel.as_posix() ]}" )

    print( f"--- OK          : {len( ok_recs )}/{len( records )} record(s) byte-identical to their mirror" )
    if args.show_ok:
        for rel in ok_recs: print( f"  OK            {rel}" )
    print( f"--- FINDINGS    : {len( findings )}" )

    # THE RECEIPT IS STAMPED ON A FINDINGS RUN TOO, DELIBERATELY. It records that the CHECKER
    # RAN, not that the corpus was clean — those are different facts, and conflating them would
    # make the banner fire forever on any repo with a standing finding, which is the
    # alarm-fatigue shape this row exists to avoid.
    stamp_verify_receipt( repo_root )
    return 0 if not findings else 1


# ---------------------------------------------------------------- cli

def build_parser():
    """Return the argparse parser for every subcommand."""
    p   = argparse.ArgumentParser( prog="memento_io.py", description=__doc__,
                                   formatter_class=argparse.RawDescriptionHelpFormatter )
    sub = p.add_subparsers( dest="cmd", required=True )

    def common( sp ):
        """Add the arguments every subcommand shares."""
        sp.add_argument( "--repo", type=Path, default=None, help="repo path (default: cwd)" )
        # NO DEFAULT, BY RULING (Rick 2026-07-21, /plan-decide D4). The gate arms only on
        # `root` — BY DESIGN, since a worker owes a retro DEPOSIT, not the engagement's
        # post-game. That scoping is correct and is NOT what was wrong. What was wrong is
        # that omitting the flag SILENTLY selected the ungated slot: the un-typed direction
        # was the unprotected one, and nothing said so. Every documented call site already
        # types the slot (memento-management.md:173/189/247/307/308, plan-memento.md:37/56/60),
        # so requiring it breaks no prescribed workflow — it only stops a bare call from
        # landing ungated without anyone noticing. Making it REQUIRED is the whole fix.
        sp.add_argument( "--slot", choices=[ "io", "root", "tmp" ], required=True,
                         help="REQUIRED (no default): io = spawned-worker slot; root = self-/clear slot; "
                              "tmp = EPHEMERAL slot (outside repo, boot-wiped, no mirror/gitignore)" )

    w = sub.add_parser( "write", help="write RECORD + MIRROR + POINTER in one call" )
    common( w )
    w.add_argument( "--persona",      required=True )
    w.add_argument( "--session-id",   default=None,
                    help="OPTIONAL, and an ASSERTION rather than an override (row 2dbf9618). "
                         "OMIT IT — this resolves your seat's STABLE id from the session bridge. "
                         "ANY value the bridge cannot confirm is REFUSED at exit 12, including "
                         "claude_code.session_id (the TRANSIENT/harness id), which dies at the "
                         "/clear the memento exists to survive" )
    w.add_argument( "--allow-foreign-session-id", action="store_true",
                    help="waive the bridge check and stamp --session-id AS GIVEN. Required to "
                         "record ANOTHER seat's fragment, and required anywhere no session bridge "
                         "exists (CI, a plain shell, this directory's tests). Never needed for "
                         "your own memento — omit --session-id instead" )
    w.add_argument( "--content-file", type=Path, default=None, help="default: read stdin" )
    w.add_argument( "--self-respin-nonce", metavar="UUID", default=None,
                    help="stamp SELF-RESPIN-NONCE: <uuid> @ <ts> as the record's last line; "
                         "self_respin refuses to clear a seat without a matching fresh nonce" )
    w.add_argument( "--no-post-game", metavar="REASON", default=None,
                    help="waive the post-game gate; REASON is RECORDED in the memento, never silent" )
    w.set_defaults( func=cmd_write )

    a = sub.add_parser( "amend", help="APPEND to the current record + re-sync mirror + pointer, in ONE call" )
    common( a )
    a.add_argument( "--persona",      required=True )
    a.add_argument( "--session-id",   default=None,
                    help="OPTIONAL, and an ASSERTION rather than an override (row 2dbf9618). "
                         "OMIT IT — this resolves your seat's STABLE id from the session bridge. "
                         "ANY value the bridge cannot confirm is REFUSED at exit 12" )
    a.add_argument( "--allow-foreign-session-id", action="store_true",
                    help="waive the bridge check and stamp --session-id AS GIVEN (see `write`). "
                         "DISTINCT from --allow-foreign-record: that one is about WHOSE RECORD "
                         "you append to, this one is about WHOSE IDENTITY you stamp" )
    a.add_argument( "--content-file", type=Path, default=None, help="default: read stdin" )
    a.add_argument( "--no-post-game", metavar="REASON", default=None,
                    help="waive the post-game gate; REASON is RECORDED in the amendment, never silent" )
    a.add_argument( "--allow-foreign-record", action="store_true",
                    help="proceed even when the resolved record belongs to another SESSION "
                         "(deliberate cross-seat annotation); without this, a mismatch refuses at exit 7" )
    a.set_defaults( func=cmd_amend )

    ad = sub.add_parser( "adopt", help="ADOPT an orphan record: mirror + pointer, in ONE call (copy-only, nothing overwritten)" )
    common( ad )
    ad.add_argument( "--persona",    required=True )
    ad.add_argument( "--session-id", required=True, help="the record's OWN session id (from its filename)" )
    ad.add_argument( "--allow-older", action="store_true",
                     help="proceed even when this would move the pointer BACKWARD to an older "
                          "record; without this, a regression refuses at exit 10" )
    ad.set_defaults( func=cmd_adopt )

    r = sub.add_parser( "resolve", help="print the current record path (follows the pointer)" )
    common( r )
    r.add_argument( "--persona", required=True )
    r.set_defaults( func=cmd_resolve )

    g = sub.add_parser( "regenerate-pointer", help="rebuild a lost/clobbered pointer from the records" )
    common( g )
    g.add_argument( "--persona", required=True )
    g.set_defaults( func=cmd_regenerate_pointer )

    m = sub.add_parser( "migrate", help="twin every bare slot + mirror every memento (copy-only, idempotent)" )
    m.add_argument( "--repo",  type=Path, default=None )
    m.add_argument( "--apply", action="store_true", help="actually write (default: dry run)" )
    m.set_defaults( func=cmd_migrate )

    v = sub.add_parser( "verify", help="audit: bare slots, mirror parity, orphan mirrors (READ-ONLY)" )
    v.add_argument( "--repo",    type=Path, default=None )
    v.add_argument( "--show-ok", action="store_true",
                    help="list every clean record by name, not just the count — makes the "
                         "scanned set visible so a clean bill of health cannot be confused "
                         "with a checker that skipped it" )
    v.set_defaults( func=cmd_verify )

    # `waivers` is the READER the escape never had (2df66816). Registered next to `verify`
    # because it is the same kind of verb — READ-ONLY, exit 4 on an empty scan set — and a
    # seat looking for "how do I audit this" finds both in one --help.
    wv = sub.add_parser( "waivers",
                         help="audit: recorded post-game WAIVERS + uncorrelated post-games (READ-ONLY)" )
    wv.add_argument( "--repo", type=Path, default=None )
    wv.set_defaults( func=cmd_waivers )

    return p


def main():
    """Run the chosen subcommand and turn its refusals into exit codes."""
    args = build_parser().parse_args()
    try:
        # A verb that writes judges the mirror variable before its first byte.
        if args.func in ( cmd_write, cmd_amend, cmd_adopt, cmd_regenerate_pointer, cmd_migrate ):
            get_mirror_root( Path.cwd() )
        return args.func( args )
    except PointerCollision as e:
        # Its own exit code and its message VERBATIM — a refusal that arrives as a generic
        # "ERROR: …" line reads as a bug in the script rather than an instruction to the caller.
        print( str( e ), file=sys.stderr )
        return 9
    except ( RuntimeError, ValueError ) as e:
        print( f"ERROR: {e}", file=sys.stderr )
        return 2


if __name__ == "__main__":
    sys.exit( main() )
