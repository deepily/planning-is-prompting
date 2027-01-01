#!/usr/bin/env python3
"""
Install the context-pressure tick's crontab line at session boot, idempotently.

The tick (workflow/manager-context-monitoring.md) is durable only if a crontab line exists,
so this runs at every SessionStart, including after /clear. Lines follow the fleet roster
(~/.claude/fleet-roster.env), not the persona of whoever booted. Coverage does not depend on
a particular seat starting, and does not race persona allocation.

One shared line tagged `slot-fleet-<hex>` covers the whole fleet: the tick delivers to each
over-budget seat and its inferred manager. Old per-persona lines are orphans.

It never edits or reorders a line, and never touches a line it does not recognize as its own.

The roster is authoritative: the script adds for anyone new and removes for anyone no longer
rostered. Removal is the dangerous direction, so four guards ride with it:

    - it removes only a line ending in the "# slot-<persona>-<8 hex>" tag this script issues,
      so hand-written jobs never match.
    - at most one line goes per run: a roster typo costs one monitor, never the fleet.
    - every removal is announced, by a notify and a loud stderr line.
    - the crontab is copied to a timestamped backup first, and no backup means no write.

An empty or unreadable roster removes nothing.

Exit codes (hook mode always exits 0, see main):
    0  the crontab's tick lines match the roster.
    1  the roster or the crontab could not be read.
    2  a write was attempted and did not take.
"""
# Why this exists: laying the line down was a manual step, so on 2026-08-16 four managers had an
# entry and Rio had none. Nobody noticed, because a missing line looks like a quiet one. The
# session-start doc step (commit 2aab6b9) tells a session to check, and a written instruction is
# what failed. This needs no one to remember anything.
#
# One shared line: store row 899e9333, 2026-11-07. Old per-persona lines are swept one per run.
#
# A reversal, not an oversight (Rick, 2026-08-18). This file used to say: "Removing a manager from
# the roster does not remove their crontab line; pulling a monitor is a decision a person makes,
# not a side effect of editing a config file." Rick is that person, editing the roster is his
# decision, and he ruled that he does not want to hand-edit a crontab again. The old rule protected
# against a config edit quietly pulling a monitor; the four guards carry that protection now. His
# password-rotation and LoRA-review jobs carry no tag, so they are structurally unmatched. "I could
# not read who is rostered" must never read as "nobody is rostered", or a permissions hiccup would
# sweep the fleet one seat per boot.

import argparse
import contextlib
import datetime
import hashlib
import os
import re
import subprocess
import sys
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

# The lock is shared with last_call.py; the path is decided in ONE place, there.
sys.path.insert( 0, str( Path( __file__ ).resolve().parent ) )
from crontab_lock import crontab_lock, CrontabLockTimeout   # noqa: E402

DEFAULT_ROSTER   = Path.home() / ".claude" / "fleet-roster.env"
DEFAULT_TICK     = Path( __file__ ).resolve().parent / "context-pressure-tick.sh"
# NOT /tmp (row be2b506d). A reboot clears /tmp, and cron's `>>` recreates a missing file but not a
# missing folder, so the shell fails the redirect and never starts the tick. Measured on the test VM,
# 2026-12-05: cron fired four times after the 16:47 boot and no run was recorded. ~/.lupin/logs is where
# Rick moved the fleet's other cron logs on 2026-08-19 for the same reason (todo-archive, S172).
DEFAULT_LOG_DIR  = Path.home() / ".lupin" / "logs"
VOLATILE_ROOTS   = ( Path( "/tmp" ), Path( "/run" ), Path( "/dev/shm" ) )
ROSTER_KEY_RE    = re.compile( r"^\s*(?:export\s+)?COSA_VOICE_MANAGERS__([A-Z0-9_]+)\s*=\s*(.+?)\s*$" )
SLOT_TAG_PREFIX  = "slot-"
SHARED_KEY       = "fleet"
RUNNER_ENV       = "CONTEXT_TICK_RUNNER"      # a runner path, or empty to run the tick directly
RUNNER_JOB       = "context-tick"             # the tick's job name in Lupin's src/conf/job-registry.json

# The ONLY shape this script will delete. The tag must be the line's trailing comment and the suffix
# must be the 8 hex characters slot_for_key issues. Anything else — an unadorned cron line, a job
# with its own comment, a note that merely says "slot" — does not match this pattern at all, which
# is why Rick's password-rotation and LoRA-review jobs are safe by construction rather than by care.
SLOT_TAG_RE      = re.compile( r"#\s*" + SLOT_TAG_PREFIX + r"([a-z0-9]+)-([0-9a-f]{8})\s*$" )

# One monitor per run, deliberately. A misspelled roster entry must cost one seat, never the fleet;
# the seats it did not reach this run are named in the report and go on the next run.
MAX_REMOVALS_PER_RUN = 1

API_KEY_RELATIVE = "src/conf/keys/notification-api-claude-code-dev"


def canonical_persona_key( name ):
    """
    Fold a display persona name to the stable key used in the crontab tag.

    Requires:
        - name is a string

    Ensures:
        - returns lowercase ASCII alphanumerics only
        - accents are folded, not dropped ( "María" -> "maria" )
        - punctuation and spaces are removed ( "Mr. Radio" -> "mrradio" ), so an installed
          line is recognized however the name was spelled that day
    """
    folded = unicodedata.normalize( "NFKD", name )
    folded = "".join( c for c in folded if not unicodedata.combining( c ) )
    return "".join( c for c in folded.lower() if c.isalnum() )


def parse_roster( roster_path, project=None ):
    """
    Read the declared-manager roster.

    Requires:
        - roster_path is a Path
        - project is an uppercased project key ( "LUPIN" ), or None for every project

    Ensures:
        - returns ordered ( persona_display_name, project_key ) pairs, first spelling wins,
          duplicates by persona key removed
        - returns [] when the file is absent, as the launcher's `[[ -f ]]` guard and the
          systemd drop-in's `EnvironmentFile=-` tolerate a missing file
        - quotes around the value are stripped; multi-word names pass through verbatim
    """
    if not roster_path.exists(): return []

    found, seen = [], set()
    for line in roster_path.read_text( encoding="utf-8" ).splitlines():
        if line.lstrip().startswith( "#" ): continue
        m = ROSTER_KEY_RE.match( line )
        if not m: continue

        proj, value = m.group( 1 ), m.group( 2 ).strip()
        if project is not None and proj != project: continue
        if len( value ) >= 2 and value[ 0 ] == value[ -1 ] and value[ 0 ] in "\"'": value = value[ 1:-1 ]

        for name in value.split( "," ):
            name = name.strip()
            if not name: continue
            key = canonical_persona_key( name )
            if not key or key in seen: continue
            seen.add( key )
            found.append( ( name, proj ) )

    return found


def slot_for_key( key ):
    """
    Pick a persona's minute offset and line suffix, deterministically.

    Requires:
        - key is a non-empty canonical persona key

    Ensures:
        - returns ( offset, suffix ), offset 0-9 and suffix 8 hex chars
        - the same key always yields the same pair, so a re-run gives a byte-identical line
          and an empty crontab diff
        - the offset staggers managers across the ten-minute cycle in
          workflow/manager-context-monitoring.md
    """
    digest = hashlib.sha256( key.encode( "utf-8" ) ).hexdigest()
    return int( digest[ :8 ], 16 ) % 10, digest[ :8 ]


def taken_offsets( crontab_text ):
    """
    Return the minute offsets the crontab's tick lines occupy.

    Requires:
        - crontab_text is the crontab content

    Ensures:
        - returns ints 0-9, read from the first minute of each live tick line
        - commented lines are ignored, since cron never runs them
        - an unparseable line is skipped, so a malformed neighbour cannot stop a manager
          getting a monitor
    """
    offsets = set()
    for line in crontab_text.splitlines():
        if line.lstrip().startswith( "#" ) or SLOT_TAG_PREFIX not in line: continue
        try:
            offsets.add( int( line.split()[ 0 ].split( "," )[ 0 ] ) % 10 )
        except ( ValueError, IndexError ):
            continue
    return offsets


def pick_offset( key, taken ):
    """
    Choose a free minute offset for this persona.

    Requires:
        - key is a canonical persona key
        - taken is a set of offsets already in use

    Ensures:
        - returns the hashed offset when free, so a persona's slot is stable across runs
        - otherwise steps forward to the next free offset, wrapping at 10
        - returns the hashed offset when all ten are taken: a collision is better than no
          monitor, so an eleventh manager doubles up
    """
    start = slot_for_key( key )[ 0 ]
    for step in range( 10 ):
        candidate = ( start + step ) % 10
        if candidate not in taken: return candidate
    return start


def git_common_dir( path ):
    """
    Return the repository's shared .git directory.

    Requires:
        - path is a Path, inside a git checkout or not

    Ensures:
        - returns its absolute Path, the same for the main checkout and every worktree
        - returns None when git cannot say (not a checkout, git missing, a timeout)
    """
    try:
        out = subprocess.run( [ "git", "-C", str( path ), "rev-parse", "--path-format=absolute", "--git-common-dir" ],
                              capture_output=True, text=True, timeout=10 )
    except ( OSError, subprocess.SubprocessError ):
        return None
    return Path( out.stdout.strip() ) if out.returncode == 0 and out.stdout.strip() else None


def under_worktree( path ):
    """
    Say whether the path is inside a seat worktree.

    Ensures:
        - True when path has the components ".claude/worktrees"
        - the janitor deletes such trees, so a crontab line into one dies silently that day
    """
    parts = Path( path ).parts
    return any( parts[ i ] == ".claude" and parts[ i + 1 ] == "worktrees" for i in range( len( parts ) - 1 ) )


def default_runner( environ, common_dir=git_common_dir ):
    """
    Find the job runner the tick's line should go through, if this host has one.

    Requires:
        - environ is a mapping of environment variables
        - common_dir is a function Path -> Path or None, as git_common_dir (a test seam)

    Ensures:
        - returns Path( CONTEXT_TICK_RUNNER ) when that variable is set and non-empty
        - returns None when CONTEXT_TICK_RUNNER is set to an empty string (the opt-out)
        - otherwise, with LUPIN_ROOT set, returns <main checkout>/src/scripts/cron-job.sh
          when executable
        - the main checkout is the parent of LUPIN_ROOT's shared .git directory, or
          LUPIN_ROOT itself when git cannot say
        - otherwise returns None, and the line runs the tick directly
        - never returns a path under .claude/worktrees/ from LUPIN_ROOT (main refuses one
          from the variable or flag)
    """
# Why a runner (Rick, 2026-11-14, decision row 317d5101: "Host via job runner"): a tick run straight
# from cron writes no job summary, so the Background Jobs page shows it as "unknown". Lupin's
# cron-job.sh runs a command through job_run, which records every run.
# Why the main checkout (Cheech's review): a session may pin LUPIN_ROOT to a seat worktree. The fleet
# line outlives the session, and cron-job.sh takes its root from its own location, so a runner inside
# that tree would stop the tick the day the tree is removed.
    if RUNNER_ENV in environ:
        value = environ[ RUNNER_ENV ].strip()
        return Path( value ).expanduser() if value else None
    lupin_root = environ.get( "LUPIN_ROOT", "" ).strip()
    if not lupin_root: return None
    shared    = common_dir( Path( lupin_root ) )
    main_root = shared.parent if shared is not None else Path( lupin_root )
    candidate = main_root / "src" / "scripts" / "cron-job.sh"
    if under_worktree( candidate ): return None
    return candidate if os.access( candidate, os.X_OK ) else None


def tick_command( tick_path, runner=None ):
    """
    Return the command the crontab line runs.

    Requires:
        - tick_path is a Path to context-pressure-tick.sh
        - runner is a Path to a cron-job.sh style runner, or None

    Ensures:
        - with no runner, returns the tick path itself
        - with a runner, returns "<runner> context-tick cron -- <tick>", so job_run writes
          the context-tick job summary
    """
    if runner is None: return str( tick_path )
    return f"{runner} {RUNNER_JOB} cron -- {tick_path}"


def build_line( key, tick_path, log_dir, offset=None, runner=None ):
    """
    Compose the crontab line for one persona.

    Requires:
        - key is a canonical persona key
        - tick_path is a Path to context-pressure-tick.sh
        - log_dir is a Path
        - offset is 0-9, or None for this key's hashed offset
        - runner is a Path to the job runner, or None to run the tick directly

    Ensures:
        - returns one crontab line ending in the "# slot-<key>-<suffix>" tag
        - fires six times an hour on the given offset
        - runs the tick through the runner when one is given (see tick_command)
    """
    hashed, suffix = slot_for_key( key )
    offset         = hashed if offset is None else offset
    minutes        = ",".join( str( offset + step ) for step in range( 0, 60, 10 ) )
    log_path       = log_dir / f"context-pressure-tick-{key}.log"
    return ( f"{minutes} * * * * {tick_command( tick_path, runner )} >> {log_path} 2>&1 "
             f"# {SLOT_TAG_PREFIX}{key}-{suffix}" )


def volatile_log_path( line ):
    """
    Return the line's log path if a reboot would clear it.

    Requires:
        - line is one crontab line, or None

    Ensures:
        - returns the `>>` path when it sits under /tmp, /run or /dev/shm, else None
        - returns None for None, or for a line with no `>>` redirect
    """
    if not line or ">>" not in line: return None
    target = line.split( ">>", 1 )[ 1 ].split()
    if not target: return None
    path = Path( target[ 0 ] )
    for root in VOLATILE_ROOTS:
        if path == root or root in path.parents: return path
    return None


def line_for( crontab_text, key ):
    """
    Return the persona's tick line.

    Requires:
        - crontab_text is the crontab content
        - key is a canonical persona key

    Ensures:
        - returns the first active line carrying the "# slot-<key>-" tag, or None
    """
    tag = f"# {SLOT_TAG_PREFIX}{key}-"
    for line in crontab_text.splitlines():
        if line.lstrip().startswith( "#" ): continue
        if tag in line: return line
    return None


def read_crontab( crontab_file=None ):
    """
    Read the current crontab.

    Requires:
        - crontab_file is a Path (the test seam), or None for the real crontab

    Ensures:
        - returns the crontab text, "" when there is no crontab yet
        - returns None when it could not be read: "empty" and "I could not look" never share
          a return value, as the tick script does with its sensor
    """
    if crontab_file is not None:
        return crontab_file.read_text( encoding="utf-8" ) if crontab_file.exists() else ""

    proc = subprocess.run( [ "crontab", "-l" ], capture_output=True, text=True )
    if proc.returncode == 0: return proc.stdout
    # "no crontab for <user>" is an EMPTY crontab, not an unreadable one.
    if "no crontab" in ( proc.stderr or "" ).lower(): return ""
    return None


def write_crontab( text, crontab_file=None ):
    """
    Replace the crontab with `text`.

    Requires:
        - text is the complete crontab content
        - crontab_file is a Path (the test seam), or None for the real crontab

    Ensures:
        - returns True when the write was accepted
        - returns False when refused; the caller reports it, and never claims a line it does
          not have
    """
    if crontab_file is not None:
        crontab_file.write_text( text, encoding="utf-8" )
        return True

    proc = subprocess.run( [ "crontab", "-" ], input=text, capture_output=True, text=True )
    if proc.returncode != 0:
        print( f"TICK INSTALL ERROR: crontab refused the write: {proc.stderr.strip()}", file=sys.stderr )
        return False
    return True


def has_line_for( crontab_text, key ):
    """
    Say whether a tick is already installed for this persona.

    Requires:
        - crontab_text is the crontab content
        - key is a canonical persona key

    Ensures:
        - matches the "# slot-<key>-" tag prefix, so a hand-installed line with another
          suffix still counts, and no second line is appended for that persona
        - a commented-out line does not count: cron ignores it, so it is not a monitor
    """
    tag = f"# {SLOT_TAG_PREFIX}{key}-"
    for line in crontab_text.splitlines():
        if line.lstrip().startswith( "#" ): continue
        if tag in line: return True
    return False


def slot_key_on_line( line ):
    """
    Return whose tick line this is, if it is one of ours.

    Requires:
        - line is a single crontab line

    Ensures:
        - returns the persona key when the line is live and ends in a tag this script issues
        - returns None for anything else: an untagged job, another trailing comment, or a
          commented-out line. This is the whole safety story for removal: a hand-written line
          does not match, so there is no judgement call to get wrong
    """
    if line.lstrip().startswith( "#" ): return None
    m = SLOT_TAG_RE.search( line )
    return m.group( 1 ) if m else None


def find_orphans( crontab_text, rostered_keys ):
    """
    Return the live tick lines of personas no longer rostered.

    Requires:
        - crontab_text is the crontab content
        - rostered_keys is a set of canonical persona keys on the roster

    Ensures:
        - returns [ ( line_index, persona_key ), ... ] in crontab order, so two runs over the
          same crontab pick the same victim first
        - returns [] when every tagged line matches a rostered persona
        - a commented-out orphan is not returned: cron never runs it, and deleting it would
          be churn
    """
    orphans = []
    for index, line in enumerate( crontab_text.splitlines() ):
        key = slot_key_on_line( line )
        if key is not None and key not in rostered_keys: orphans.append( ( index, key ) )
    return orphans


def backup_crontab( text, log_dir, now=None ):
    """
    Copy the crontab aside before anything changes it.

    Requires:
        - text is the crontab content as it stands now
        - log_dir is a Path
        - now is a datetime, or None for the current time

    Ensures:
        - returns the Path written
        - returns None when the backup could not be made, and the caller then writes nothing:
          a removal that cannot be undone by copying a file back is not made
        - never raises
    """
    # Microseconds are in the name on purpose. Two runs inside the same second are ordinary — a
    # session start immediately after another — and a second-resolution name would have the second
    # run's backup overwrite the first, losing the state you would want to restore.
    stamp = ( now or datetime.datetime.now() ).strftime( "%Y%m%d-%H%M%S-%f" )
    try:
        backup_dir = log_dir / "crontab-backups"
        backup_dir.mkdir( parents=True, exist_ok=True )
        path = backup_dir / f"crontab-{stamp}.txt"
        path.write_text( text, encoding="utf-8" )
        return path
    except OSError:
        return None


def read_api_key():
    """
    Read the hook-lane API key used to announce a removal.

    Requires:
        - nothing; LUPIN_ROOT may or may not be set

    Ensures:
        - returns the stripped key, or "" when unreadable
        - an empty key gets a 401, reported as a failed announcement; never guesses or raises
    """
    root = os.environ.get( "LUPIN_ROOT", "" )
    if not root: return ""
    try:
        return Path( root, API_KEY_RELATIVE ).read_text( encoding="utf-8" ).strip()
    except OSError:
        return ""


def http_notify( key ):
    """
    Tell the operator that a monitor was pulled.

    Requires:
        - key is the canonical persona key whose line was deleted

    Ensures:
        - returns True only on HTTP 200, so a failed send never reads as delivered
        - returns False when there is no target user, or the POST did not land
        - never raises
    """
    target = os.environ.get( "LUPIN_DEV_EMAIL", "" )
    if not target: return False

    base   = os.environ.get( "CONTEXT_TICK_API_BASE", "http://localhost:7999" ).rstrip( "/" )
    params = {
        "message"     : f"Removed the context pressure monitor for {key}. That name is no longer on the fleet roster.",
        "type"        : "alert",
        "priority"    : "high",
        "target_user" : target,
        "sender_id"   : "claude.code@lupin.deepily.ai#ctx-tick-install",
        "abstract"    : ( f"**{key}** is no longer in `~/.claude/fleet-roster.env`, so their context-pressure "
                          f"crontab line was deleted.  \n"
                          f"If that was a typo, put the name back in the roster — the line returns at the next "
                          f"session start.  \n"
                          f"[Open: manager-context-monitoring.md](/app/docs?path=planning-is-prompting/workflow/manager-context-monitoring.md)" ),
    }
    req = urllib.request.Request( f"{base}/api/notify?{urllib.parse.urlencode( params )}",
                                  data    = b"",
                                  headers = { "X-API-Key": read_api_key() },
                                  method  = "POST" )
    try:
        with urllib.request.urlopen( req, timeout=15 ) as response:
            return response.status == 200
    except Exception:
        return False


def announce_removal( key, notifier=None ):
    """
    Announce one removal without ever breaking the caller.

    Requires:
        - key is the canonical persona key whose line was deleted
        - notifier takes the key and returns truthy on delivery, or None for the real HTTP one

    Ensures:
        - returns True iff the announcement was delivered
        - never raises: a down, slow or misconfigured notification server must not stop a
          session booting, or the report line that says the same thing
    """
    notifier = http_notify if notifier is None else notifier
    try:
        return bool( notifier( key ) )
    except Exception as e:
        print( f"TICK INSTALL ERROR: could not announce the removal of {key}: {e}", file=sys.stderr )
        return False


def reconcile( roster_path, tick_path, log_dir, crontab_file=None, project=None, dry_run=False,
               notifier=None, now=None, announce=True, runner=None ):
    """
    Make the crontab's tick lines match the roster.

    Requires:
        - roster_path, tick_path and log_dir are Paths
        - crontab_file is a Path (test seam) or None
        - project is an uppercase project key, or None for every project
        - notifier is the removal-announcement seam, or None for the real one
        - now is a datetime for the backup stamp, or None
        - announce is False to send no notification (--no-announce)
        - runner is the job runner Path for a new line, or None to run the tick directly

    Ensures:
        - returns ( exit_code, report_lines )
        - a crontab that already matches is not written, so it comes back byte-identical
        - lines that are not this script's tagged tick lines are never touched
        - at most MAX_REMOVALS_PER_RUN lines are removed; the rest are named for next run
        - every removal is in the report, and announced unless announce is False
        - an empty or unreadable roster removes nothing
        - dry_run reports what it would add and remove, and writes nothing
    """
# announce=False exists for an acceptance run, which drives this script against a copy of the
# crontab: a copy must not page the operator about a removal that never happened to the real one.
    report = []
    try:
        managers = parse_roster( roster_path, project=project )
    except OSError as e:
        report.append( f"TICK INSTALL ERROR: could not read the roster {roster_path}: {e} — changing "
                       f"nothing. An unreadable roster must never be mistaken for an empty one." )
        return 1, report

    if not managers:
        report.append( f"context tick: no managers declared in {roster_path} — nothing to install" )
        return 0, report

    # 🔴 THE SHARED CRONTAB LOCK (Mr. Radio 🦉, reviewing feeec70, 2026-09-23). This function's
    # read-modify-write races `last_call.py`, which writes the same crontab on its own schedule.
    # The lock is acquired HERE, before the read, and held past the write-and-verify below —
    # locking only the write would leave the loser holding a snapshot taken before the winner's
    # commit, which is the race with extra steps. See crontab_lock.py for why the lock file's
    # path is chosen once, in one module, rather than twice.
    try:
        with _crontab_lock_for( crontab_file, owner="context tick reconcile" ):
            return _reconcile_locked( report, managers, tick_path, log_dir, crontab_file,
                                      dry_run, notifier, now, announce, runner )
    except CrontabLockTimeout as e:
        report.append( f"TICK INSTALL ERROR: {e}. Changing nothing — another crontab writer is "
                       f"mid-edit, and writing over it would delete its lines silently." )
        return 2, report


def _crontab_lock_for( crontab_file, owner="" ):
    """
    Return the lock guarding the crontab.

    Ensures:
        - the shared lock for the real crontab
        - a no-op for a `--crontab-file` test seam, which has no second writer
    """
    if crontab_file is not None: return contextlib.nullcontext()
    return crontab_lock( owner=owner )


def _reconcile_locked( report, managers, tick_path, log_dir, crontab_file,
                       dry_run, notifier, now, announce, runner=None ):
    """
    Run `reconcile` from the crontab read onward, with the lock already held.

    It is split out so the lock wraps the whole read-modify-write in one statement. Its
    contract is `reconcile`'s.
    """
    current = read_crontab( crontab_file )
    if current is None:
        report.append( "TICK INSTALL ERROR: could not read the crontab — cannot tell whether the "
                       "tick is installed, so changing nothing." )
        return 1, report

    # Offsets already spoken for — both by lines in the crontab and by the ones assigned in this
    # same batch. Without the second half, two managers whose names happen to hash to the same
    # minute get installed on top of each other in a single run, which is what the first live
    # dry-run showed (Sam and Tiffany both landed on minute 6).
    taken   = taken_offsets( current )
    missing = []

    # ONE SHARED TICK, NOT ONE PER MANAGER (row 899e9333). The sensor read is fleet-wide and the tick
    # already DMs each over-budget seat and its inferred manager, with one shared send ledger, so a
    # line per manager ran the same whole-fleet check five times. A non-empty roster means "the
    # fleet has managers, so it needs the tick"; the roster no longer decides how many lines exist.
    if managers:
        if has_line_for( current, SHARED_KEY ):
            report.append( "context tick: shared fleet tick already installed" )
            # The line is never edited (see the module docstring), so a line from before the job
            # runner stays as it is. Say so, and say how to switch, instead of rewriting it.
            installed = line_for( current, SHARED_KEY )
            volatile  = volatile_log_path( installed )
            if volatile is not None:
                report.append( f"context tick: the installed line logs to {volatile}, which a reboot deletes, so the "
                               f"tick stops after the next boot. To fix, delete the line tagged "
                               f"'# {SLOT_TAG_PREFIX}{SHARED_KEY}-'; the next session start adds it back logging to "
                               f"{log_dir}." )
            if runner is not None and f"{runner} {RUNNER_JOB} cron -- " not in installed:
                report.append( f"context tick: the installed line does not run through the job runner {runner}, so the "
                               f"Background Jobs page cannot see its runs. To switch, delete the line tagged "
                               f"'# {SLOT_TAG_PREFIX}{SHARED_KEY}-'; the next session start adds it back through the runner." )
        else:
            offset = pick_offset( SHARED_KEY, taken )
            taken.add( offset )
            missing.append( ( "the fleet", SHARED_KEY, offset ) )

    rostered = { SHARED_KEY } if managers else set()
    orphans  = find_orphans( current, rostered )
    doomed   = orphans[ :MAX_REMOVALS_PER_RUN ]
    for _index, key in orphans[ MAX_REMOVALS_PER_RUN: ]:
        report.append( f"context tick: {key} is also off the roster, but only "
                       f"{MAX_REMOVALS_PER_RUN} line comes out per run — theirs goes next run" )

    # Nothing to add and nothing to remove means we do not write AT ALL. Rewriting a crontab that
    # already says the right thing would churn its mtime and risk reordering for no gain.
    if not missing and not doomed: return 0, report

    if dry_run:
        for name, key, offset in missing:
            report.append( f"context tick: WOULD add for {name} -> "
                           f"{build_line( key, tick_path, log_dir, offset, runner )}" )
        for _index, key in doomed:
            report.append( f"context tick: WOULD remove the tick line for {key} — not on the roster" )
        return 0, report

    log_dir.mkdir( parents=True, exist_ok=True )

    backup = backup_crontab( current, log_dir, now=now )
    if backup is None:
        report.append( "TICK INSTALL ERROR: could not write the crontab backup — refusing to touch "
                       "the crontab. No backup, no write." )
        return 2, report
    report.append( f"context tick: crontab backed up to {backup}" )

    condemned = { index for index, _key in doomed }
    kept      = [ line for index, line in enumerate( current.splitlines() ) if index not in condemned ]
    body      = "".join( line + "\n" for line in kept )
    appended  = "".join( build_line( key, tick_path, log_dir, offset, runner ) + "\n"
                         for _name, key, offset in missing )

    if not write_crontab( body + appended, crontab_file ):
        return 2, report + [ "TICK INSTALL ERROR: the write was refused; the crontab is unchanged." ]

    verify = read_crontab( crontab_file )
    if verify is None:
        report.append( "TICK INSTALL ERROR: wrote the crontab and then could not read it back." )
        return 2, report

    for name, key, _offset in missing:
        if has_line_for( verify, key ):
            report.append( f"context tick: INSTALLED for {name}" )
        else:
            report.append( f"TICK INSTALL ERROR: wrote a line for {name} and it is not there." )
            return 2, report

    for _index, key in doomed:
        if has_line_for( verify, key ):
            report.append( f"TICK INSTALL ERROR: tried to remove the line for {key} and it is still there." )
            return 2, report
        # Announced only AFTER the removal is confirmed gone, and said out loud here whether or not
        # the notification server took it — this line is the record that survives a dead server.
        if not announce:
            outcome = "The announcement was suppressed by --no-announce."
        elif announce_removal( key, notifier=notifier ):
            outcome = "The operator was notified."
        else:
            outcome = "THE NOTIFICATION DID NOT GO OUT — this line is the only record."
        report.append( f"TICK INSTALL REMOVED: {key} is no longer on the roster, so their tick line "
                       f"was deleted. Backup: {backup}. " + outcome )

    return 0, report


def main( argv=None ):
    """
    Run the installer.

    Requires:
        - argv is a list of arguments or None

    Ensures:
        - in hook mode (the default) always exits 0, so the installer never stops a session
          booting; trouble goes to stderr, where session start shows it
        - an unexpected exception is caught for the same reason and named on stderr
        - --strict returns the real exit code, which the tests assert on
    """
    parser = argparse.ArgumentParser( description="Reconcile the context-pressure tick lines against the fleet roster." )
    parser.add_argument( "--roster",       default=str( DEFAULT_ROSTER ) )
    parser.add_argument( "--tick",         default=str( DEFAULT_TICK ) )
    parser.add_argument( "--log-dir",      default=str( DEFAULT_LOG_DIR ) )
    parser.add_argument( "--crontab-file", default=os.environ.get( "CONTEXT_TICK_CRONTAB_FILE" ),
                         help="read/write this file instead of the real crontab (tests)" )
    parser.add_argument( "--project",      default=None, help="only this project's managers (e.g. LUPIN)" )
    parser.add_argument( "--dry-run",      action="store_true" )
    parser.add_argument( "--no-announce",  action="store_true",
                         help="remove without paging the operator. For driving this script against a "
                              "COPY of the crontab: a rehearsal must not be able to send a real alarm" )
    parser.add_argument( "--strict",       action="store_true", help="exit with the real code instead of 0" )
    parser.add_argument( "--runner",       default=None,
                         help=f"run a new tick line through this job runner (default: ${RUNNER_ENV}, else $LUPIN_ROOT/src/scripts/cron-job.sh when executable)" )
    parser.add_argument( "--no-runner",    action="store_true", help="run a new tick line directly, with no job runner" )
    args = parser.parse_args( argv )

    if args.no_runner:     runner = None
    elif args.runner:      runner = Path( args.runner ).expanduser()
    else:                  runner = default_runner( os.environ )
    if runner is not None and under_worktree( runner ):
        print( f"TICK INSTALL ERROR: refusing the runner {runner}: it is inside a seat worktree, which is deleted "
               f"later and would stop the tick. A new line runs the tick directly instead.", file=sys.stderr )
        runner = None

    try:
        code, report = reconcile(
            roster_path  = Path( args.roster ).expanduser(),
            tick_path    = Path( args.tick ).expanduser(),
            log_dir      = Path( args.log_dir ).expanduser(),
            crontab_file = Path( args.crontab_file ).expanduser() if args.crontab_file else None,
            project      = args.project,
            dry_run      = args.dry_run,
            announce     = not args.no_announce,
            runner       = runner,
        )
    except Exception as e:
        print( f"TICK INSTALL ERROR: the reconcile raised and was contained here: {e}", file=sys.stderr )
        return 1 if args.strict else 0

    for line in report:
        loud = line.startswith( "TICK INSTALL ERROR" ) or line.startswith( "TICK INSTALL REMOVED" )
        print( line, file=sys.stderr if loud else sys.stdout )

    return code if args.strict else 0


if __name__ == "__main__":   # pragma: no cover - module entry point, exercised by running the file
    sys.exit( main() )
