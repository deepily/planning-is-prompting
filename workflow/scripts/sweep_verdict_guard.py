#!/usr/bin/env python3
"""
Refuse a sweep's keep verdict that cites nothing outside the row it judges.

Requires:
    - verdict_text is a str (the sweep ruling, e.g. a `task_amend` note)
    - row_body is a str (the swept item's body at sweep time)
    - repo_root is an existing directory, or None to disable resolution
    - strict_citation_resolution is a bool

Ensures:
    - returns a SweepVerdictResult and never raises on ordinary input
    - refused is True when a keep verdict has no citation-shaped token, whatever repo_root
    - a keep verdict with unresolvable citations passes, reported, unless strict
    - a non-keep verdict is never refused
    - every refusal carries a readable reason naming what was missing

Raises:
    - TypeError if verdict_text or row_body is not a str
"""
# A sweep whose method is quoting the row cannot detect that the row is wrong. The task store models
# blockers between rows but nothing about claims: a fix under one row re-tests no claim in another. So a
# sweep must re-measure, and this is its mechanical gate, since a written instruction to re-measure is
# prose the agent must remember.
#
# A verdict passes if at least one citation resolves: a commit in the repo or a path on disk. Novelty is
# not required: a re-measure that confirms a claim cites the commit the row cites, and a novelty rule
# would refuse it while passing a lazy unrelated sha. `citations_all_lifted_from_row` is reported on
# every result, never used to refuse. The hole: a sweeper can copy a sha without opening anything. The
# gate proves a citation is real, not that someone looked.
#
# The two arms differ: zero citation-shaped tokens refuse, whatever the venue, and the remedy is to cite
# what you read. Tokens that none resolve pass, loudly, in `unresolved_citations`, since a wrong repo
# looks the same as a fabricated citation. `strict_citation_resolution=True` opts into refusing the
# second, so it is never the only path.
#
# The mechanical half of Rick's 2026-07-26 ruling on row 3984b196 (option c, ask_multiple_choice,
# answered=true, default_used=false): "Build the re-measure step into the sweep ritual, with a mechanical
# gate: a keep verdict that cites only the row's own words is refused." The stated cost of that option was
# "prose again unless the ritual's own gate refuses a KEEP with no artifact citation". 76f26f9b had
# established such a rule is prose whose runtime is the agent remembering, and its author forgot it within
# 24 hours.
# The store fires blocker_terminal when a blocking row closes, and models nothing for claims.
# Five instances landed on 2026-07-26, three María's. Two cost more than time: 11461241 precondition 3, a
# nine-day-stale measurement put before Rick, who ruled on it (a hand-maintained root list with a silent
# omission mode, to fix a reach problem fixed nine days earlier); and ab721143, swept 00:18 as "KEEP. Not
# done, not overtaken" by quoting the row's last word without opening a document fixed eleven days before.
#
# Which way it lies. v1 (commit 011c32f) said "toward PASS, every ambiguous arm returns PASS", a conclusion
# about this gate stated as a universal, refuted the same day by Mr Radio testing his own code. The rule
# with its scope: for this gate, unresolvable citations most often mean a wrong venue with sound work under
# it, so refusing is crying wolf. A different gate over a different hazard will rightly answer the other
# way: lupin/src/scripts/preflight-vm.sh:586 blocks on an unreadable LUPIN_ENV, since a deploy that cannot
# read its environment may hit the wrong database. "Does not knowing make the action unsafe?" is a
# design-time question answered once by a human, not a runtime predicate; code that assesses its own safety
# gets it wrong. Mr Radio refuted his own replacement rule for that reason. A blocking arm with no override
# is the unreachable-remedy trap; his is affordable because LUPIN_SKIP_PREFLIGHT=1 exists.
#
# The measurement that forced this (row 485c0b0f, 2026-07-26T17:40Z): v1, given two real citations
# (011c32f and workflow/push-to-completion.md), gave refused=False in the correct repo and refused=true in
# lupin and in /tmp. os.path.isdir() caught only a nonexistent directory; /tmp exists, resolved nothing,
# and v1 read that as fake citations.

import os
import re
import subprocess
from dataclasses import dataclass, field


# ── The verdicts this gate governs ────────────────────────────────────────────────────────────
#
# A sweep produces three outcomes. Only ONE of them is a claim about the world that can silently
# rot, and it is the only one gated here:
#
#   done     -> already receipt-enforced server-side (`->done` REQUIRES receipt_refs). Covered.
#   dropped  -> requires a reason, and dropping is VISIBLE. Covered.
#   KEEP     -> "still open, still real, not overtaken" — an ASSERTION ABOUT AN ARTIFACT, made
#               by a human reading a row, with nothing anywhere that re-tests it. Uncovered.
#
# That asymmetry is why the gate exists here and not on the other two.

KEEP_VERDICT_MARKERS = (
    "keep",
    "not done",
    "not overtaken",
    "still open",
    "still stands",
    "survivor",
    "carry forward",
)

# A verdict that explicitly closes or drops is out of scope — the store already gates those.
TERMINAL_VERDICT_MARKERS = (
    "->done",
    "-> done",
    "closing with receipt",
    "->dropped",
    "-> dropped",
)

# ── Citation forms ────────────────────────────────────────────────────────────────────────────
#
# Deliberately NARROW. A form this gate does not recognize produces PASS-with-a-note, never a
# refusal — see "WHICH WAY THIS INSTRUMENT LIES" above. Widening the vocabulary is safe; the
# failure direction of a missing form is under-firing, which is the status quo.

_SHA_RE  = re.compile( r"\b([0-9a-f]{7,40})\b" )
_PATH_RE = re.compile( r"\b([\w./-]+\.(?:py|md|ya?ml|json|tsv|csv|sh|toml|ini|txt|jsonl))\b" )


@dataclass
class SweepVerdictResult:
    """
    The gate's answer: `refused` is the verdict.

    The other fields let a reader argue with it without re-running.
    """

    refused                        : bool
    is_keep_verdict                : bool
    resolved_citations             : list        = field( default_factory=list )
    unresolved_citations           : list        = field( default_factory=list )
    citations_all_lifted_from_row  : bool        = False
    reason                         : str         = ""
    notes                          : list        = field( default_factory=list )

    def render( self ):
        """
        Return a multi-line string for a terminal or a denial message.

        When refused, it names what was missing.
        """
        head = "REFUSED" if self.refused else "PASS"
        out  = [ f"[sweep-verdict-guard] {head}" ]
        if self.reason: out.append( f"  reason: {self.reason}" )
        if self.resolved_citations:
            out.append( f"  resolved citations ({len( self.resolved_citations )}): " +
                        ", ".join( self.resolved_citations ) )
        if self.unresolved_citations:
            out.append( f"  UNRESOLVED ({len( self.unresolved_citations )}): " +
                        ", ".join( self.unresolved_citations ) )
        if self.citations_all_lifted_from_row:
            out.append( "  ⚠️  every citation also appears verbatim in the row body — this gate "
                        "cannot tell a re-measure that CONFIRMED the row from a sha copied out "
                        "of it. Read the verdict." )
        for note in self.notes: out.append( f"  note: {note}" )
        return "\n".join( out )


def _looks_like_keep_verdict( verdict_text ):
    """
    Requires:
        - verdict_text is a str

    Ensures:
        - returns True when the text asserts a KEEP-class (survivor) outcome
        - returns False when the text asserts a terminal outcome, even if a keep word appears
          incidentally — a verdict saying "closing with receipt, keeping the note" is terminal
    """
    lowered = verdict_text.lower()
    if any( marker in lowered for marker in TERMINAL_VERDICT_MARKERS ): return False
    return any( marker in lowered for marker in KEEP_VERDICT_MARKERS )


def _commit_exists( sha, repo_root ):
    """
    Requires:
        - sha is a str of 7..40 hex chars
        - repo_root is an existing directory path

    Ensures:
        - returns True iff git resolves sha to an object in repo_root
        - returns False on any git failure — a repo that cannot answer is not evidence
    """
    try:
        completed = subprocess.run(
            [ "git", "-C", repo_root, "cat-file", "-e", f"{sha}^{{commit}}" ],
            capture_output=True, timeout=10
        )
        return completed.returncode == 0
    except ( OSError, subprocess.SubprocessError ):
        return False


NO_CITATION_REASON = (
    "KEEP verdict carries NO artifact citation at all. A verdict whose only evidence is "
    "the row's own words cannot detect that the row is wrong — that is the exact failure "
    "this gate was ruled into existence for (row 3984b196, Rick 2026-07-26). Re-measure, "
    "then cite the commit you read or the file you opened."
)


def check_sweep_verdict( verdict_text, row_body, repo_root=None,
                         strict_citation_resolution=False ):
    """
    Judge one sweep verdict; see the module docstring for the design.

    Requires:
        - verdict_text is a str
        - row_body is a str
        - repo_root is None, or an existing directory
        - strict_citation_resolution is a bool

    Ensures:
        - returns a SweepVerdictResult and never raises on ordinary input
        - refuses a keep verdict with no citation-shaped token, whatever the venue
        - a keep verdict with unresolvable citations passes, reported, unless strict
        - never refuses a non-keep verdict

    Raises:
        - TypeError if verdict_text or row_body is not a str
    """
    if not isinstance( verdict_text, str ): raise TypeError( "verdict_text must be a str" )
    if not isinstance( row_body, str ):     raise TypeError( "row_body must be a str" )

    result = SweepVerdictResult( refused=False, is_keep_verdict=False )

    result.is_keep_verdict = _looks_like_keep_verdict( verdict_text )
    if not result.is_keep_verdict:
        result.reason = "not a KEEP-class verdict — this gate governs survivors only"
        return result

    # ── Arm 1: venue-INDEPENDENT. Whether the verdict names anything at all is a question no
    #    `repo_root` can mis-answer, so it is asked BEFORE the resolver is consulted. This is the
    #    arm the historical fixture trips, and it trips it everywhere.
    shas  = list( dict.fromkeys( _SHA_RE.findall( verdict_text ) ) )
    paths = list( dict.fromkeys( _PATH_RE.findall( verdict_text ) ) )

    if not shas and not paths:
        result.refused = True
        result.reason  = NO_CITATION_REASON
        return result

    # ── Arm 2: venue-DEPENDENT, and therefore biased toward PASS.
    if repo_root is None or not os.path.isdir( repo_root or "" ):
        result.unresolved_citations = shas + paths
        result.notes.append( "no resolvable repo_root — citation resolution disabled. The verdict "
                             "names artifacts; whether they exist was NOT checked." )
        return result

    lifted = []

    for sha in shas:
        if _commit_exists( sha, repo_root ):
            result.resolved_citations.append( sha )
            if sha in row_body: lifted.append( sha )
        else:
            result.unresolved_citations.append( sha )

    for path in paths:
        candidate = path if os.path.isabs( path ) else os.path.join( repo_root, path )
        if os.path.exists( candidate ):
            result.resolved_citations.append( path )
            if path in row_body: lifted.append( path )
        else:
            result.unresolved_citations.append( path )

    if result.resolved_citations:
        result.citations_all_lifted_from_row = len( lifted ) == len( result.resolved_citations )
        return result

    # Citations named, none resolved. This gate CANNOT tell a fabricated citation from a correct
    # one read against the wrong repo — see the module docstring's measurement. The inherited
    # answer resolves that tie toward PASS; the strict arm is opt-in so it is never the only path.
    unresolvable_reason = (
        f"KEEP verdict names {len( result.unresolved_citations )} citation(s), none of which "
        f"resolve in {repo_root!r}. This may mean the citations are fabricated — or that this "
        "gate was pointed at the wrong repo. It cannot tell the two apart, so it does not refuse: "
        "read the UNRESOLVED list and confirm the venue."
    )
    if strict_citation_resolution:
        result.refused = True
        result.reason  = unresolvable_reason + " [strict_citation_resolution=True]"
    else:
        result.notes.append( unresolvable_reason )
    return result


if __name__ == "__main__":  # pragma: no cover - manual smoke, the suite is the real check
    import sys
    here = os.path.dirname( os.path.dirname( os.path.dirname( os.path.abspath( __file__ ) ) ) )
    demo = check_sweep_verdict( "KEEP. Not done, not overtaken.", "some row body", repo_root=here )
    print( demo.render() )
    sys.exit( 1 if demo.refused else 0 )
