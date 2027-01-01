#!/usr/bin/env python3
"""
Add a roster column: does this seat hold undelivered work, and how long has it been quiet?

It is a column and not an alert. An alert on every branch ahead of the target becomes a
wall its reader stops reading. A column is a field on a line the manager already reads: one
line per live seat, and a dead seat's branches are never consulted.

It never guesses ownership. It takes the `tmux_session` the caller already holds and builds
the worktree path `<repo parent>/<repo name>-wt-<tmux_session>`. It never reads a branch
name, matches a persona or infers: a persona outlives its seats.

Silence is measured in box-up hours, not wall clock: across a shutdown nobody could act.
Uptime comes from `journalctl --list-boots`, since `last -x reboot` reads a rotating `wtmp`.
A box being up is a window to act, never evidence that a person failed to.
"""
# Approved by María 2026-09-05 as a column after the alert version was measured and refused. Origin:
# section 9e of lupin's src/rnd/v0.2.1/2026.09.05-no-worker-facing-delivery-route.md.
# Measured live that day on lupin: 31 worktree branches ahead of the target, 23 silent 6 or more box-up
# hours, 20 of those silent 68 to 153 hours. Filtering on "the owning seat is alive" cut 23 only to 13,
# because it keyed on the persona name; five branches matching "rio" belonged to incarnations long gone.
# The binding constraint is María's, with live counterexamples: Rio's seat cc-author-mr-radio-1 was on
# krishna-seven-onto-live and Tiffany's cc-author-mr-radio-4 on wt-tiberius-nonce-prestamp, so name-keying
# misattributed two of the six seats resolved.

import datetime as dt
import os
import re
import subprocess


NO_WORKTREE = "-"      # this seat has no worktree — managers run in the main checkout
UNKNOWN     = "?"      # we could not look. NEVER rendered as "nothing to report"


def parse_boot_intervals( journal_text ):
    """
    Parse the boot list into intervals.

    Requires:
        - journal_text is stdout of `journalctl --list-boots --no-pager`

    Ensures:
        - returns sorted ( start_epoch, end_epoch ) pairs
        - returns [] when nothing parses, so "no boots" differs from a crash
    """
    out = []
    for line in journal_text.splitlines():
        m = re.search( r"([A-Z][a-z]{2} \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \w+—"
                       r"([A-Z][a-z]{2} \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", line )
        if not m: continue
        to_epoch = lambda s: dt.datetime.strptime( s[ 4: ], "%Y-%m-%d %H:%M:%S" ).timestamp()
        out.append( ( to_epoch( m.group( 1 ) ), to_epoch( m.group( 2 ) ) ) )
    return sorted( out )


def up_hours( intervals, start, end ):
    """
    Return the hours of [start, end] covered by any interval.

    Ensures:
        - 0.0 when end <= start or there is no overlap
    """
    if end <= start: return 0.0
    return sum( max( 0.0, min( end, e ) - max( start, s ) ) for s, e in intervals ) / 3600.0


def worktree_path_for( repo_root, tmux_session ):
    """
    Build a seat's worktree path from the session id the caller was given.

    Requires:
        - tmux_session is the sensor's `tmux_session` for the seat, or falsy

    Ensures:
        - returns the path, or None when tmux_session is falsy; never a guess
    """
    if not tmux_session: return None
    repo_root = os.path.abspath( repo_root.rstrip( "/" ) )
    return os.path.join( os.path.dirname( repo_root ),
                         f"{os.path.basename( repo_root )}-wt-{tmux_session}" )


def _git( repo, *args ):
    """Run git in repo and return the completed process."""
    return subprocess.run( [ "git", "-C", repo, *args ],
                           capture_output=True, text=True, timeout=20 )


def undelivered_for_seat( repo_root, target_branch, tmux_session, intervals, now ):
    """
    Report the commits a seat's worktree holds that the target does not.

    Ensures:
        - returns ( ahead, silent_up_hours, ref ), ref being the branch or, detached, the sha
        - returns None when the seat has no worktree or is not ahead: nothing owed
        - raises nothing; unreadable git gives ( None, None, None ), rendered as "?", since a
          failure to look and a clean result must never look the same
    """
    path = worktree_path_for( repo_root, tmux_session )
    if not path or not os.path.isdir( path ): return None
    try:
        branch = _git( path, "rev-parse", "--abbrev-ref", "HEAD" ).stdout.strip()
        # 🔴 A DETACHED WORKTREE IS NOT AN EMPTY ONE (María, 2026-09-05). She measured SEVEN
        # detached worktrees holding commits no branch contained — reachable ONLY through that
        # worktree's HEAD, and one `git worktree remove` from being collected. This function
        # originally returned None for a detached head, which renders as "owes nothing": a
        # confident wrong answer about the exact case where the work is least safe.
        #
        # No LIVE seat was detached when this was written — that is a CENSUS, not a property, and
        # nothing stops the next one being detached. So it resolves the sha instead of the name.
        if branch == "HEAD":
            branch = _git( path, "rev-parse", "HEAD" ).stdout.strip()
            if not branch: return ( None, None, None )
        if not branch or branch == target_branch: return None
        ahead_raw = _git( repo_root, "rev-list", "--count", f"{target_branch}..{branch}" ).stdout.strip()
        if not ahead_raw.isdigit(): return ( None, None, branch )
        ahead = int( ahead_raw )
        if ahead == 0: return None
        last_raw = _git( repo_root, "log", "-1", "--format=%at", branch ).stdout.strip()
        if not last_raw.isdigit(): return ( ahead, None, branch )
        return ( ahead, up_hours( intervals, int( last_raw ), now ), branch )
    except ( OSError, subprocess.SubprocessError ):
        return ( None, None, None )


def render_cell( result ):
    """
    Render the column cell.

    Ensures:
        - None gives NO_WORKTREE, "this seat owes nothing"
        - a null inside the tuple gives unknown, "I could not look", a different fact
        - otherwise e.g. "5^ 13.6h": commits ahead, then box-up hours of silence
    """
    if result is None: return NO_WORKTREE
    ahead, silent, _branch = result
    if ahead is None or silent is None: return UNKNOWN
    return f"{ahead}^{silent:5.1f}h"
