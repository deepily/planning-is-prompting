#!/usr/bin/env python3
"""
Report work that no live seat is behind, in two categories.

It reports and never rescues.

`committed -> merged -> respawned -> cache-busted` is a delivery chain: a closed row with a
commit receipt does not mean anyone has the fix. `undelivered_column.py` reports on live
seats, keyed by `tmux_session`. A reaped seat leaves no such line, so its commits leave
every surface a manager reads. This reports what the dead left behind.

Category (i), unreachable: a detached worktree HEAD contained by no branch. The worktree
is the only anchor: `git worktree remove` or `prune` takes it away, and gc then takes the
commits. Allowed to be loud; it is normally zero.

Category (ii), abandoned: ahead of the target with no live seat behind it. Safe, but
nobody owns it, so it wants a human decision, never an alarm. It is large, so it is a list
read at session-end, ordered so the top is worth reading.

A rescue moves an item from (i) to (ii): the loss hazard becomes a delivery hazard. Say so
when reporting; a clean (i) does not mean delivered.

"Contained by no branch" is tested, not "not an ancestor of the target": the latter
reports deliberate checkouts (baselines, probes, review trees) that lose nothing.

The count is `rev-list <sha> --not --branches --remotes`, which matches an empty
`git branch --all --contains <sha>` and also gives the size. A commit anchored only by a
tag or note would be reported.

(ii) refuses to answer without a live-seat roster. An empty or missing roster would mark
every branch abandoned, and means we did not look: the seat printing this is always live.
"""
# Ruled by María 2026-09-05 21:42 EDT and scoped again at 21:45: it reports, it never rescues. Origin:
# row d2dd3ee3 (receipts f004ec9e and a38532c). The column derives a seat's worktree from tmux_session
# because name-keying misattributed two of six live seats that day.
# Measured on lupin 2026-09-05 about 21:47 EDT: 200 worktrees, 96 detached, 57 distinct detached shas.
# "Contained by no branch" gave 0 live (7 before María's 21:23 rescue); "not an ancestor of the target"
# gave 13, a superset, the extra six being *-baseline, *-probe, *-mergeprobe, *-moveprobe, *-review-*
# and a scratchpad tree, one carrying +1625 commits. Only the first has no false-positive cost.
# Widened 21:58: the first cut handed rescued work to the column, which was wrong. The column is
# seat-keyed and 0 of the 7 rescued seats had a live tmux session, so a handoff would have dropped them.
# María, 21:54: widen this tool, do not add a third, so the two partition the space.
# 23 of 31 branches fired on the earlier >=6h threshold, which is what killed the alert form of the column.

import datetime as dt
import os
import subprocess


UNKNOWN = "?"      # we could not look. NEVER rendered as "nothing to report".


def _git( repo, *args, timeout=20 ):
    """Run git in repo and return the completed process."""
    return subprocess.run( [ "git", "-C", repo, *args ],
                           capture_output=True, text=True, timeout=timeout )


def parse_worktree_list( porcelain_text ):
    """
    Return ( path, head_sha ) for the detached worktrees, in listed order.

    Requires:
        - porcelain_text is stdout of `git worktree list --porcelain`

    Ensures:
        - skips a branch-attached worktree, whose commits a branch already anchors
        - returns [] when nothing parses, so "no detached worktrees" differs from a crash
    """
    out  = []
    path = None
    head = None
    for line in porcelain_text.splitlines():
        if line.startswith( "worktree " ):
            path, head = line[ len( "worktree " ): ].strip(), None
        elif line.startswith( "HEAD " ):
            head = line[ len( "HEAD " ): ].strip()
        elif line.strip() == "detached" and path and head:
            out.append( ( path, head ) )
    return out


def unanchored_commit_count( repo_root, sha ):
    """
    How many commits reachable from `sha` are reachable from no branch and no remote.

    Requires:  repo_root is a git repo; sha is a full or abbreviated commit id
    Ensures:
        - returns a non-negative int: 0 means some branch already contains it
        - returns None when git could not answer — a failure to look, which the caller must
          render differently from 0. An empty result and an unasked question print the same
          otherwise, and this repo has paid for that confusion more than once
    """
    try:
        res = _git( repo_root, "rev-list", sha, "--not", "--branches", "--remotes" )
    except ( OSError, subprocess.SubprocessError ):
        return None
    if res.returncode != 0: return None
    text = res.stdout.strip()
    return 0 if not text else len( text.splitlines() )


def sweep( repo_root ):
    """
    Find detached worktree heads that no branch contains.

    Requires:
        - repo_root is a git repo path, main checkout or any worktree of it

    Ensures:
        - returns ( findings, scanned ), scanned being the detached worktrees examined
        - findings are worst first: { "path", "sha", "lost", "subject" }, lost an int or None
        - a detached HEAD that some branch contains is not a finding
        - `scanned` is returned even with no findings: a zero without its denominator is
          not a measurement
        - raises nothing; an unreadable repo yields ( [], 0 )
    """
    try:
        listing = _git( repo_root, "worktree", "list", "--porcelain" )
    except ( OSError, subprocess.SubprocessError ):
        return ( [], 0 )
    if listing.returncode != 0: return ( [], 0 )

    findings = []
    detached = parse_worktree_list( listing.stdout )
    for path, sha in detached:
        lost = unanchored_commit_count( repo_root, sha )
        if lost == 0: continue
        subject = ""
        try:
            res = _git( repo_root, "log", "-1", "--format=%s", sha )
            if res.returncode == 0: subject = res.stdout.strip()
        except ( OSError, subprocess.SubprocessError ):
            pass
        findings.append( { "path": path, "sha": sha, "lost": lost, "subject": subject } )
    findings.sort( key=lambda f: ( f[ "lost" ] is not None, f[ "lost" ] or 0 ), reverse=True )
    return ( findings, len( detached ) )


def live_tmux_sessions():
    """
    Return the live tmux session names.

    Ensures:
        - returns None when tmux could not be asked: "we did not look"
        - returns [] when tmux answered and nothing runs
    """
    try:
        res = subprocess.run( [ "tmux", "list-sessions", "-F", "#{session_name}" ],
                              capture_output=True, text=True, timeout=20 )
    except ( OSError, subprocess.SubprocessError ):
        return None
    if res.returncode != 0: return None
    return [ line.strip() for line in res.stdout.splitlines() if line.strip() ]


def live_seat_worktrees( repo_root, live_sessions ):
    """
    Return the worktree paths live seats occupy.

    Requires:
        - live_sessions is a list of tmux session names, or None

    Ensures:
        - returns a set of absolute paths, or None when live_sessions is None
        - paths are `<repo parent>/<repo name>-wt-<tmux_session>`, as
          `undelivered_column.worktree_path_for` builds them: two routes to "which seat is
          this" would one day disagree and report a live seat's work as abandoned
        - it takes the roster and never guesses one: a persona outlives its seats, so a
          name match is not a seat match
    """
    if live_sessions is None: return None
    repo_root = os.path.abspath( repo_root.rstrip( "/" ) )
    parent    = os.path.dirname( repo_root )
    leaf      = os.path.basename( repo_root )
    return { os.path.join( parent, f"{leaf}-wt-{s}" ) for s in live_sessions }


def _checked_out_refs( repo_root, paths ):
    """Return the branch refs checked out in any of `paths`; an empty set for no paths."""
    out = set()
    try:
        listing = _git( repo_root, "worktree", "list", "--porcelain" )
    except ( OSError, subprocess.SubprocessError ):
        return out
    if listing.returncode != 0: return out
    path = None
    for line in listing.stdout.splitlines():
        if line.startswith( "worktree " ):
            path = line[ len( "worktree " ): ].strip()
        elif line.startswith( "branch " ) and path in paths:
            out.add( line[ len( "branch refs/heads/" ): ].strip() )
    return out


def abandoned_branches( repo_root, target_branch, live_sessions ):
    """
    category (ii): branches ahead of the target with no live seat behind them.

    Requires:  repo_root is a git repo; target_branch names a ref in it
    Ensures:
        - returns a list of { "ref", "ahead", "last_ts", "tip", "live" } sorted by last_ts,
          oldest first — the top of a long list is then the part most worth reading
        - one row per ref, never per tip. Two refs at one tip are two branches and a human may
          want to delete both, so deduping here would hide a stale ref. The redundancy is made
          visible by the report instead (see render_report), which is the same choice the rescue
          path makes: report the problem, leave the decision.
        - the target itself is never a finding, and neither is a branch a live seat has checked out
        - returns None when `live_sessions` is None or empty. The category is defined by the
          absence of a live seat, so a missing roster would mark every branch abandoned and print
          the most alarming wall this tool can produce, confidently and wrongly. A report is
          printed by a live seat, so at least one always exists: an empty roster means we failed
          to look, not that nothing is running
        - no silent age filter. A falling number reads as progress, and an earlier instrument on
          this exact question dropped 129 branches in eighteen minutes with nothing delivered
    """
    if not live_sessions: return None
    seats = live_seat_worktrees( repo_root, live_sessions )
    held  = _checked_out_refs( repo_root, seats )
    try:
        listing = _git( repo_root, "for-each-ref", "--format=%(refname:short)", "refs/heads/" )
    except ( OSError, subprocess.SubprocessError ):
        return None
    if listing.returncode != 0: return None

    out = []
    for ref in listing.stdout.split():
        if ref == target_branch or ref in held: continue
        ahead_raw = _git( repo_root, "rev-list", "--count", f"{target_branch}..{ref}" ).stdout.strip()
        if not ahead_raw.isdigit() or int( ahead_raw ) == 0: continue
        # `%at %H` in ONE call rather than a second rev-parse: the tip is needed for the
        # refs-vs-tips line below, and 228 branches is 228 extra processes if asked separately.
        meta    = _git( repo_root, "log", "-1", "--format=%at %H", ref ).stdout.split()
        ts_raw  = meta[ 0 ] if meta else ""
        tip     = meta[ 1 ] if len( meta ) > 1 else None
        out.append( { "ref"     : ref,
                      "ahead"   : int( ahead_raw ),
                      "last_ts" : int( ts_raw ) if ts_raw.isdigit() else None,
                      "tip"     : tip,
                      "live"    : False } )
    out.sort( key=lambda f: ( f[ "last_ts" ] is not None, f[ "last_ts" ] or 0 ) )
    return out


def rescue_command( finding ):
    """
    Return the one command a human runs to anchor this finding; it is never run here.

    A script that rescued on its own would hide the behaviour it measures. Creating a
    branch is nearly free and harmless, which argues for a human typing it.
    """
# María, 2026-09-05 21:45: "auto-rescue hides the behaviour it is measuring. Report makes the problem
# visible and the fix one command."
    leaf = os.path.basename( finding[ "path" ].rstrip( "/" ) )
    for prefix in ( "lupin-wt-", "planning-is-prompting-wt-", "wt-" ):
        if leaf.startswith( prefix ):
            leaf = leaf[ len( prefix ): ]
            break
    return f"git branch rescued/{leaf} {finding[ 'sha' ]}"


def render_report( findings, scanned, repo_root, abandoned=None, target_branch=None ):
    """
    Return the report as a string; prints nothing.

    Ensures:
        - category (i) prints first and may be loud, since it is what gets lost
        - category (ii) is a list, oldest first, marked as wanting a decision, never an alarm
        - names refs and distinct tips when they differ and marks sharers with ≡, without
          deduplicating: two refs at one tip are two branches, and hiding one hides the
          stale one
        - a clean category names its denominator
        - `abandoned is None` renders as refused-to-look, never "none": without a roster
          every branch would print
    """
    lines = [ f"orphaned-head sweep · {repo_root}", "" ]

    lines.append( "  (i) UNREACHABLE — no branch contains it. Lost the moment the worktree goes." )
    if not findings:
        lines.append( f"      CLEAN — 0 of {scanned} detached worktrees." )
    else:
        lines.append( f"      🔴 {len( findings )} of {scanned} detached worktrees. Their only anchor"
                       " is the worktree itself." )
        for f in findings:
            lost = UNKNOWN if f[ "lost" ] is None else str( f[ "lost" ] )
            lines.append( f"        {f[ 'sha' ][ :12 ]}  {lost:>4} commits  {os.path.basename( f[ 'path' ] )}" )
            if f[ "subject" ]: lines.append( f"                      last: {f[ 'subject' ][ :68 ]}" )
            lines.append( f"                      fix:  {rescue_command( f )}" )

    lines.append( "" )
    tgt = target_branch or "the target"
    lines.append( f"  (ii) ABANDONED — ahead of {tgt}, no live seat behind it. Safe; nobody owns it." )
    if abandoned is None:
        lines.append( f"      {UNKNOWN} REFUSED — no live-seat roster, so this category cannot be" )
        lines.append(  "        computed. An empty roster is a failure to look, NOT a fleet at rest:" )
        lines.append(  "        without it EVERY branch reads as abandoned, which is a confident wall." )
    elif not abandoned:
        lines.append(  "      CLEAN — every branch ahead of the target has a live seat behind it." )
    else:
        tips   = [ f[ "tip" ] for f in abandoned if f[ "tip" ] ]
        shared = { t for t in tips if tips.count( t ) > 1 }
        n_tips = len( set( tips ) ) + sum( 1 for f in abandoned if not f[ "tip" ] )
        if shared:
            lines.append( f"      {len( abandoned )} branches across {n_tips} distinct tips — "
                          f"{len( abandoned ) - n_tips} of these rows are a SECOND NAME for work" )
            lines.append(  "      already listed. Marked ≡; they are NOT deduped, because two refs at one" )
            lines.append(  "      tip are two branches and one of them may be the stale one to delete." )
        else:
            lines.append( f"      {len( abandoned )} branches, every one a distinct tip." )
        lines.append(  "      A LIST for a human to read once — not an alarm." )
        lines.append(  "      Oldest first: the top of this is worth reading even when the bottom is not." )
        for f in abandoned:
            age = "?" if f[ "last_ts" ] is None else dt.datetime.fromtimestamp(
                f[ "last_ts" ] ).strftime( "%Y-%m-%d" )
            mark = f"  ≡{f[ 'tip' ][ :8 ]}" if f[ "tip" ] in shared else ""
            lines.append( f"        {f[ 'ahead' ]:>5}^  last {age}  {f[ 'ref' ]}{mark}" )

    lines.append( "" )
    lines.append( "  ⚠️ A rescue moves an item from (i) to (ii). It stops the loss and it does NOT" )
    lines.append( "     deliver anything — the work is still absent from the target." )
    return "\n".join( lines )


def main( argv=None ):
    """
    Print the report and return an exit code.

    Ensures:
        - 0: both categories computed, nothing found
        - 1: something found; never a failure and it must not block anything
        - 2: a category could not be computed, so part of the report is missing; surface
          it as loudly as a finding
    """
# 1 is the ordinary case: 67 abandoned branches existed the day this shipped, so a caller treating 1 as an
# error would fail for every seat and get switched off.
    import sys
    argv = sys.argv[ 1: ] if argv is None else argv
    repo_root = argv[ 0 ] if argv else os.getcwd()
    target    = argv[ 1 ] if len( argv ) > 1 else None
    findings, scanned = sweep( repo_root )
    abandoned = abandoned_branches( repo_root, target, live_tmux_sessions() ) if target else None
    print( render_report( findings, scanned, repo_root, abandoned, target ) )
    if abandoned is None or ( scanned == 0 and not findings and not os.path.isdir(
            os.path.join( repo_root, ".git" ) ) ):
        return 2
    return 1 if ( findings or abandoned ) else 0


if __name__ == "__main__":
    raise SystemExit( main() )
