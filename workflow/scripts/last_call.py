#!/usr/bin/env python3
"""
Install, inspect, move and cancel a Last Call (workflow/last-call.md).

    python3 last_call.py set    --row <uuid> --wrap 22:45 --close 23:00 \
                                --participants "Tiffany, María, Mr. Radio" \
                                --deliverables "push, backup" [--date YYYY-MM-DD] [--filer María]

    python3 last_call.py status [--row <uuid>]
    python3 last_call.py move   --row <uuid> [--wrap HH:MM] [--close HH:MM] [--date YYYY-MM-DD]

    python3 last_call.py cancel --row <uuid>
    python3 last_call.py fire   --row <uuid> --stage wrap|close        # cron calls this, not you

Cron detects, a seat acts. The two crontab lines know only when and whom. Every judgement
(what "done" means, what is safe to commit) stays with the seat that receives the poke.
An in-session timer cannot do this: it dies at `/clear`.

The store row is the authority, not this script. Cron fires at the wall-clock time and
checks the row is still open before poking. So dropping the row cancels the Last Call even
if nobody runs `cancel`. The row need not leave the holding area: `fire` keys on "not done
and not dropped".

The state file (`--state-dir`, default ~/.claude/last-call) holds the roster and the
deliverables. It is a payload cache, never an authority: a state file without a live open
row pokes nobody.

If the server cannot be reached, `fire` pokes anyway and prints that the check did not run.
"I could not look" must never read as "cancelled": a bell silenced by a bouncing server
is the failure this prevents.

Removal matches only a line ending in the "# last-call-<8 hex>-wrap" or "-close" tag this
script issues. The crontab is backed up before any write, and no backup means no write.

Exit codes:
    0  the action completed.
    1  the crontab or the schedule could not be read.
    2  a write was attempted and did not take.
    3  the declaration was rejected (bad time, bad row id, wrap not before close).
    4  a bell fired and reached nobody.
"""
# The design is workflow/last-call.md section 5. Rick ruled on 2026-09-23 that the schedule is
# "cron + a store row". Other crontab lines, such as the context ticks and Rick's own jobs, are
# structurally unmatched by the tag.

import argparse
import contextlib
import datetime
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# The persona-key and roster contracts are shared with the context-pressure tick installer rather
# than copied. Same directory, so a plain import resolves whether this runs as a script or is
# imported by its tests.
sys.path.insert( 0, str( Path( __file__ ).resolve().parent ) )
from install_context_pressure_tick import canonical_persona_key, parse_roster   # noqa: E402
from crontab_lock import crontab_lock, CrontabLockTimeout                        # noqa: E402

STAGES        = ( "wrap", "close" )
STAGE_WORDS   = { "wrap": "last call", "close": "closing time" }
CLOSED        = ( "done", "dropped" )
ROW_ID_RE     = re.compile( r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$" )
HHMM_RE       = re.compile( r"^([01]?\d|2[0-3]):([0-5]\d)$" )

# The ONLY shape this script will delete. The tag must be the line's trailing comment and the row
# slug must be the 8 hex characters the row id starts with. A line that merely mentions "last call"
# does not match this pattern at all.
TAG_RE        = re.compile( r"#\s*last-call-([0-9a-f]{8})-(wrap|close)\s*$" )

# "all managers" and "everyone" resolve AT THE BELL, not at declaration (Rick, 2026-09-23, Q2).
# Named personas are fixed when declared and are never re-resolved.
WILDCARD_MANAGERS = ( "all managers", "managers", "all the managers" )
WILDCARD_EVERYONE = ( "everyone", "all", "everybody", "all seats" )

DEFAULT_STALE_HOURS = 24.0
API_KEY_RELATIVE    = "src/conf/keys/notification-api-claude-code-dev"

# 🔴 CRON RUNS WITH NEARLY NO ENVIRONMENT (row d92dc473). No LUPIN_ROOT means no API key, so every
# read and every poke answered 401 — and "all managers" resolved to nobody while the log said
# `"poked": true`. These are the variables the bell reads at fire time; the installer's values are
# written INTO the cron line, the same way the disk-hygiene lines carry LUPIN_ROOT inline. Every
# LAST_CALL_* override present at install travels too.
CRON_ENV_KEYS = ( "LUPIN_ROOT", "PLANNING_IS_PROMPTING_ROOT", "LUPIN_DEV_EMAIL",
                  "CRONTAB_LOCK_PATH", "CRONTAB_LOCK_TIMEOUT" )


# ── paths, every one of them from the environment (CLAUDE.md § PATH MANAGEMENT) ──────────────────

def project_root():
    """
    Return the planning-is-prompting checkout this script belongs to.

    Ensures:
        - returns PLANNING_IS_PROMPTING_ROOT as a Path

    Raises:
        - RuntimeError when unset: a cron line built from a guessed root runs the wrong file,
          or none, at the one moment it is needed
    """
    root = os.environ.get( "PLANNING_IS_PROMPTING_ROOT" )
    if not root:
        raise RuntimeError( "PLANNING_IS_PROMPTING_ROOT is not set — export it before installing a Last Call" )
    return Path( root )


def script_path():
    """Return the absolute path cron should invoke, LAST_CALL_SCRIPT when set."""
    override = os.environ.get( "LAST_CALL_SCRIPT" )
    if override: return Path( override )
    return project_root() / "workflow" / "scripts" / "last_call.py"


def state_dir():
    """Return LAST_CALL_STATE_DIR, else ~/.claude/last-call."""
    override = os.environ.get( "LAST_CALL_STATE_DIR" )
    if override: return Path( override )
    return Path.home() / ".claude" / "last-call"


def log_dir():
    """Return LAST_CALL_LOG_DIR, else <TMPDIR>/claude-<uid>/last-call."""
    override = os.environ.get( "LAST_CALL_LOG_DIR" )
    if override: return Path( override )
    return Path( os.environ.get( "TMPDIR", "/tmp" ) ) / f"claude-{os.getuid()}" / "last-call"


def last_fire( slug, logs=None ):
    """
    Return what the fire log recorded the last time cron ran this row's line.

    Requires:
        - slug is a row's 8-hex slug

    Ensures:
        - returns None when the log is absent or empty: cron has not fired, which must not
          print the same as "fired and said nothing"
        - returns { "line": <last non-blank line>, "failed": bool }
        - `failed` is True when the last line is a "Permission denied", "not found" or
          "command not found", or when `fire` said the bell reached nobody
    """
# Why status() reads this (row 8a838de5): the bell fired twice into a "Permission denied" while
# `status` printed live, because liveness came from the crontab and the store row alone. A schedule
# that is installed and one that works are different claims.
    logs = logs or log_dir()
    path = Path( logs ) / f"last-call-{slug}.log"
    try:
        text = path.read_text( encoding="utf-8", errors="replace" )
    except OSError:
        return None

    lines = [ ln.strip() for ln in text.splitlines() if ln.strip() ]
    if not lines: return None

    last    = lines[ -1 ]
    lowered = last.lower()
    return {
        "line"   : last,
        "failed" : any( m in lowered for m in ( "permission denied", "not found", "reached nobody" ) ),
    }


def roster_path():
    """
    Return LAST_CALL_ROSTER, else ~/.claude/fleet-roster.env.

    The launcher, the arbiter drop-in and the context tick read the same file.
    """
    override = os.environ.get( "LAST_CALL_ROSTER" )
    if override: return Path( override )
    return Path.home() / ".claude" / "fleet-roster.env"


def api_base():
    """Return LAST_CALL_API_BASE, else http://localhost:7999, with no trailing slash."""
    return os.environ.get( "LAST_CALL_API_BASE", "http://localhost:7999" ).rstrip( "/" )


def read_api_key():
    """
    Read the hook-lane API key for the store read and the pokes.

    Ensures:
        - returns the key text, or "" when it cannot be read
        - a missing key gives an empty X-API-Key header and a 401, which `fire` reports as
          an unread check and pokes anyway, rather than reading it as a cancellation
    """
    override = os.environ.get( "LAST_CALL_API_KEY_FILE" )
    if override:
        candidate = Path( override )
    else:
        lupin = os.environ.get( "LUPIN_ROOT" )
        if not lupin: return ""
        candidate = Path( lupin ) / API_KEY_RELATIVE
    try:
        return candidate.read_text( encoding="utf-8" ).strip()
    except OSError:
        return ""


# ── declaration parsing ──────────────────────────────────────────────────────────────────────────

def row_slug( row_id ):
    """
    Return the 8-character tag suffix of a store row.

    Requires:
        - row_id is a canonical lowercase UUID string

    Ensures:
        - returns its first 8 characters, which is how a crontab line names its row

    Raises:
        - ValueError for a non-UUID: a mistyped id would install a line `cancel` can never find
    """
    if not ROW_ID_RE.match( row_id or "" ):
        raise ValueError( f"not a task-store row id: {row_id!r}" )
    return row_id[ :8 ]


def parse_hhmm( text ):
    """
    Parse a time.

    Requires:
        - text is a 24-hour "HH:MM"

    Ensures:
        - returns ( hour, minute )

    Raises:
        - ValueError otherwise; turning "11 o'clock" into 23:00 is the skill's job
    """
    m = HHMM_RE.match( ( text or "" ).strip() )
    if not m:
        raise ValueError( f"not a 24-hour HH:MM time: {text!r}" )
    return int( m.group( 1 ) ), int( m.group( 2 ) )


def resolve_window( wrap, close, date=None, today=None ):
    """
    Turn the two declared times into datetimes.

    Requires:
        - wrap and close are "HH:MM"
        - date is "YYYY-MM-DD", or None for today
        - today is a date (the test seam), or None

    Ensures:
        - returns ( wrap_dt, close_dt )
        - a close at or before the wrap rolls to the next day, so 23:50 then 00:15 works

    Raises:
        - ValueError on an unparseable time or date
    """
    base = datetime.date.fromisoformat( date ) if date else ( today or datetime.date.today() )
    wh, wm   = parse_hhmm( wrap )
    ch, cm   = parse_hhmm( close )
    wrap_dt  = datetime.datetime.combine( base, datetime.time( wh, wm ) )
    close_dt = datetime.datetime.combine( base, datetime.time( ch, cm ) )
    if close_dt <= wrap_dt:
        close_dt += datetime.timedelta( days=1 )
    return wrap_dt, close_dt


def split_list( text ):
    """
    Split a comma-separated string.

    Requires:
        - text is a comma-separated string, or None

    Ensures:
        - returns the trimmed non-empty items in order, duplicates removed
    """
    out, seen = [], set()
    for item in ( text or "" ).split( "," ):
        item = item.strip()
        if not item or item.lower() in seen: continue
        seen.add( item.lower() )
        out.append( item )
    return out


# ── the crontab, with the installer's safety contract ────────────────────────────────────────────

# 🔴 THE CRON LINE NAMES ITS INTERPRETER, AND THE BELL NEVER RANG BECAUSE IT DID NOT (row 8a838de5).
# The line used to start with the script path alone. `last_call.py` is mode 100644 — as is every
# other .py in this directory; only the .sh files carry +x — so /bin/sh answered
# "Permission denied" and cron logged it where nobody was looking. Two stages fired on 2026-09-23,
# 22:45 wrap and 23:00 close, and NO SEAT WAS PAGED.
#
# ⚠️ THE ROW SUGGESTED COPYING THE CONTEXT-PRESSURE TICK, WHICH WRITES A BARE PATH. That works
# there for a reason that does not transfer: its target is `context-pressure-tick.sh`, mode 100755.
# Copying its SHAPE would have reproduced this defect. Naming the interpreter is what makes the
# line independent of a mode bit that a fresh clone, a umask or a `git checkout` can change —
# and it keeps this file consistent with every other .py here rather than making one the exception.
CRON_INTERPRETER = "python3"


def cron_env( environ=None ):
    """
    Capture the environment the bell needs at fire time from the installer's.

    Ensures:
        - returns [ ( name, value ), … ] in stable order for every set, non-empty
          CRON_ENV_KEYS entry and LAST_CALL_* variable

    Raises:
        - ValueError when a value holds a newline, which no crontab quoting survives
    """
    environ = os.environ if environ is None else environ
    names   = list( CRON_ENV_KEYS ) + sorted( k for k in environ if k.startswith( "LAST_CALL_" ) )
    pairs   = [ ( k, environ[ k ] ) for k in names if environ.get( k ) ]
    for k, v in pairs:
        if "\n" in v or "\r" in v: raise ValueError( f"{k} contains a newline and cannot go in a cron line" )
    return pairs


def build_line( row_id, stage, when, script, log, env=() ):
    """
    Compose one crontab line.

    Requires:
        - stage is "wrap" or "close"
        - when is a datetime
        - script and log are Paths
        - env is a sequence of ( name, value ) pairs, normally `cron_env()`

    Ensures:
        - returns a line firing once, on that date and minute, ending in the row's tag
        - prefixes `NAME=value` for every env pair, quoted only when needed, because cron
          supplies almost no environment
        - carries only the row id and stage; the payload is read from the state file at fire
          time, so the line stays short in `crontab -l`
    """
# The environment prefix is row d92dc473.
    slug   = row_slug( row_id )
    # cron turns an unescaped % into a newline, so it is escaped after the shell quoting
    values = [ ( k, shlex.quote( v ).replace( "%", "\\%" ) ) for k, v in env ]
    prefix = "".join( f"{k}={v} " for k, v in values )
    # The shell opens the `>> log` redirect BEFORE python starts. If the log folder is gone (a /tmp
    # sweep, a reboot) the redirect fails, python never runs, and the orphan sweep in fire() never
    # gets the chance — 2026-09-29 lines survived that way. mkdir -p first keeps the folder alive.
    return ( f"{when.minute} {when.hour} {when.day} {when.month} * "
             f"mkdir -p {shlex.quote( str( Path( log ).parent ) )} && "
             f"{prefix}{CRON_INTERPRETER} {script} fire --row {row_id} --stage {stage} >> {log} 2>&1 "
             f"# last-call-{slug}-{stage}" )


def read_crontab( crontab_file=None ):
    """
    Read the crontab.

    Requires:
        - crontab_file is a Path (the test seam), or None for the real crontab

    Ensures:
        - returns the text, "" when there is no crontab yet
        - returns None when unreadable: "empty" and "I could not look" never share a value
    """
    if crontab_file is not None:
        return crontab_file.read_text( encoding="utf-8" ) if crontab_file.exists() else ""

    proc = subprocess.run( [ "crontab", "-l" ], capture_output=True, text=True )
    if proc.returncode == 0: return proc.stdout
    if "no crontab" in ( proc.stderr or "" ).lower(): return ""
    return None


def write_crontab( text, crontab_file=None ):
    """
    Write the crontab.

    Requires:
        - text is the complete crontab content

    Ensures:
        - returns True when the write was accepted, False when refused
    """
    if crontab_file is not None:
        crontab_file.write_text( text, encoding="utf-8" )
        return True

    proc = subprocess.run( [ "crontab", "-" ], input=text, capture_output=True, text=True )
    if proc.returncode != 0:
        print( f"LAST CALL ERROR: crontab refused the write: {proc.stderr.strip()}", file=sys.stderr )
        return False
    return True


def backup_crontab( text, directory, now=None ):
    """
    Copy the crontab aside before anything changes it.

    Ensures:
        - returns the Path written, or None when the backup failed, and the caller then
          writes nothing
        - never raises
    """
    stamp = ( now or datetime.datetime.now() ).strftime( "%Y%m%d-%H%M%S-%f" )
    try:
        directory.mkdir( parents=True, exist_ok=True )
        path = directory / f"crontab-{stamp}.txt"
        path.write_text( text, encoding="utf-8" )
        return path
    except OSError:
        return None


def tagged_lines( crontab_text ):
    """
    Return every live Last Call line in the crontab.

    Ensures:
        - returns [ ( line, slug, stage ) ] for lines ending in the tag
        - a commented-out line is skipped, since cron never runs it
    """
    found = []
    for line in crontab_text.splitlines():
        if line.lstrip().startswith( "#" ): continue
        m = TAG_RE.search( line )
        if m: found.append( ( line, m.group( 1 ), m.group( 2 ) ) )
    return found


def strip_row( crontab_text, slug ):
    """
    Remove this row's lines and only this row's.

    Requires:
        - slug is an 8-character row slug

    Ensures:
        - returns ( new_text, removed_lines )
        - a line tagged for a different row survives untouched
    """
    kept, removed = [], []
    for line in crontab_text.splitlines():
        m = TAG_RE.search( line ) if not line.lstrip().startswith( "#" ) else None
        if m and m.group( 1 ) == slug:
            removed.append( line )
            continue
        kept.append( line )
    text = "\n".join( kept )
    if text and not text.endswith( "\n" ): text += "\n"
    return text, removed


def apply_crontab( new_text, old_text, crontab_file=None ):
    """
    Back up, then write.

    Ensures:
        - returns True only when the backup was made and the write accepted
        - prints the reason on stderr otherwise
    """
    backup = backup_crontab( old_text, log_dir() / "crontab-backups" )
    if backup is None:
        print( "LAST CALL ERROR: could not write a crontab backup — refusing to change the crontab",
               file=sys.stderr )
        return False
    return write_crontab( new_text, crontab_file )


def lock_for( crontab_file, owner="" ):
    """
    Return the lock for a read-modify-write, a no-op on the test seam.

    Requires:
        - crontab_file is the Path a test acts on, or None for the real crontab

    Ensures:
        - for the real crontab returns the shared `crontab_lock`, also used by
          install_context_pressure_tick.py, which is the whole reason for it
        - for a `--crontab-file` returns a no-op: it has no second writer, and locking it
          would serialize the tests on one global lock file

    Raises:
        - nothing here; CrontabLockTimeout comes from the context manager on entry
    """
    if crontab_file is not None: return contextlib.nullcontext()
    return crontab_lock( owner=owner )


# ── the payload cache ────────────────────────────────────────────────────────────────────────────

def schedule_path( row_id ):
    """Return the state file of this row."""
    return state_dir() / f"{row_slug( row_id )}.json"


def write_schedule( record ):
    """
    Write the state file.

    Requires:
        - record carries row, wrap, close, participants, deliverables

    Ensures:
        - the file is replaced atomically
        - returns the Path written
    """
    path = schedule_path( record[ "row" ] )
    path.parent.mkdir( parents=True, exist_ok=True )
    tmp = path.with_suffix( ".tmp" )
    tmp.write_text( json.dumps( record, indent=2, ensure_ascii=False ) + "\n", encoding="utf-8" )
    os.replace( tmp, path )
    return path


def read_schedule( row_id ):
    """Return the record dict, or None when the file is absent or unreadable."""
    try:
        return json.loads( schedule_path( row_id ).read_text( encoding="utf-8" ) )
    except ( OSError, ValueError ):
        return None


def delete_schedule( row_id ):
    """Remove the state file; one already absent is not an error."""
    try:
        schedule_path( row_id ).unlink()
    except OSError:
        pass


# ── the store row, and the two delivery calls ────────────────────────────────────────────────────

def _get_json( path, timeout=15 ):
    """
    GET a URL as JSON.

    Ensures:
        - returns ( status_code, parsed-or-None ); never raises
        - a transport failure is ( 0, None )
    """
    req = urllib.request.Request( f"{api_base()}{path}", headers={ "X-API-Key": read_api_key() } )
    try:
        with urllib.request.urlopen( req, timeout=timeout ) as r:
            return r.status, json.loads( r.read().decode() )
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:                                      # noqa: BLE001 — a bell never crashes
        return 0, None


def row_status( row_id, reader=None ):
    """
    Read the row's live status.

    Requires:
        - reader takes the row id (the test seam), or None for the real store

    Ensures:
        - returns the status string ("not_approved", "in_progress", "done", …)
        - returns None when unreadable, which the caller must treat as "I could not look",
          never as "cancelled"
        - returns "missing" on a 404: a deleted row is a cancellation
    """
    if reader is not None: return reader( row_id )
    status, body = _get_json( f"/api/tasks/{row_id}" )
    if status == 404: return "missing"
    if status != 200 or not isinstance( body, dict ): return None
    return body.get( "status" )


def active_personas( reader=None ):
    """
    Return every persona with a live session.

    Ensures:
        - returns display names in the server's order
        - returns [] when the session roster could not be read; the caller says so rather
          than reporting an empty fleet
    """
    if reader is not None: return reader()
    status, body = _get_json( "/api/commons/active-sessions" )
    if status != 200 or not isinstance( body, dict ): return []
    return [ s.get( "persona_name" ) for s in body.get( "sessions", [] ) if s.get( "persona_name" ) ]


def resolve_participants( declared, active_reader=None, roster=None ):
    """
    Turn the declared roster into the seats to poke.

    Requires:
        - declared is the list as the operator said it

    Ensures:
        - a named persona passes through verbatim; a seat not named is never bound later
        - "all managers" means live sessions whose persona is on the fleet roster
        - "everyone" means every live session
        - returns ( names, notes ), notes explaining each wildcard expansion, so the summary
          card says who the bell reached
    """
# "Named means named" is Rick's ruling, 2026-09-23, question 2.
    names, notes, seen = [], [], set()

    def add( name ):
        """Add a seat once, by canonical persona key."""
        key = canonical_persona_key( name )
        if not key or key in seen: return
        seen.add( key )
        names.append( name )

    wildcard_used = any( d.lower() in WILDCARD_MANAGERS + WILDCARD_EVERYONE for d in declared )
    live = active_personas( active_reader ) if wildcard_used else []

    for item in declared:
        low = item.lower()
        if low in WILDCARD_EVERYONE:
            for name in live: add( name )
            notes.append( f'"{item}" → {len( live )} live seat(s)' if live
                          else f'"{item}" → NO live seats could be read — nobody was poked for it' )
        elif low in WILDCARD_MANAGERS:
            rostered = { canonical_persona_key( n ) for n, _proj in
                         parse_roster( roster if roster is not None else roster_path() ) }
            hits = [ n for n in live if canonical_persona_key( n ) in rostered ]
            for name in hits: add( name )
            notes.append( f'"{item}" → {len( hits )} rostered manager(s) live' if hits
                          else f'"{item}" → NO rostered manager is live — nobody was poked for it' )
        else:
            add( item )
    return names, notes


def _post( path, payload=None, params=None, timeout=30 ):
    """Return ( status_code, body_text ) of a POST; never raises."""
    url     = f"{api_base()}{path}"
    headers = { "X-API-Key": read_api_key() }
    data    = b""
    if params is not None:
        url += "?" + urllib.parse.urlencode( params )
    if payload is not None:
        data = json.dumps( payload ).encode()
        headers[ "Content-Type" ] = "application/json"
    req = urllib.request.Request( url, data=data, headers=headers, method="POST" )
    try:
        with urllib.request.urlopen( req, timeout=timeout ) as r:
            return r.status, r.read().decode()[ :400 ]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[ :400 ]
    except Exception as e:                                 # noqa: BLE001 — a bell never crashes
        return 0, str( e )


def dm( recipient, body ):
    """
    Send a DM through /api/dm/send.

    Ensures:
        - returns ( status_code, detail ); never raises
        - `sender_project` is required by the server and never guessed
        - `sender_session_id` is synthetic, because the bell is a cron process
    """
    return _post( "/api/dm/send", payload={
        "sender_session_id" : "last-call",
        "sender_persona"    : "last call",
        "sender_icon"       : "🔔",
        "sender_project"    : os.environ.get( "LAST_CALL_PROJECT", "plan" ),
        "recipient_persona" : recipient,
        "body"              : body,
    } )


def operator_target():
    """Return the operator's user id, or "" when none is configured."""
    return os.environ.get( "LAST_CALL_OPERATOR" ) or os.environ.get( "LUPIN_DEV_EMAIL" ) or ""


def notify_operator( message, abstract, priority="high" ):
    """
    Notify the operator.

    Ensures:
        - returns ( status_code, detail ); never raises
        - ( 0, "no target user" ) with no recipient, a reported failure and not a silent skip
    """
    target = operator_target()
    if not target: return 0, "no target user (set LAST_CALL_OPERATOR or LUPIN_DEV_EMAIL)"
    return _post( "/api/notify", params={
        "message"     : message,
        "type"        : "alert",
        "priority"    : priority,
        "target_user" : target,
        "sender_id"   : f"claude.code@{os.environ.get( 'LAST_CALL_PROJECT', 'plan' )}.deepily.ai#last-call",
        "abstract"    : abstract,
    } )


# ── the bodies the bell delivers ─────────────────────────────────────────────────────────────────

def ack_address( record ):
    """
    Return the sentence telling a seat where to send its reply.

    Ensures:
        - with a filer on the record, names the filer and a literal dm_send line to it
        - otherwise points at the row's owner via task_get
    """
# The bell's sender name ("last call") is not a session, so the harness reply hint bounces with
# recipient_unresolved. The server has no reply-target field, so the body carries the address.
    filer = record.get( "filer" )
    if filer:
        return ( f"**{filer}** filed this Last Call. Do NOT use the reply hint above — \"last call\" is a "
                 f"bell, not a session, and a reply to it bounces. Reply with "
                 f"`dm_send( recipient=\"{canonical_persona_key( filer )}\", body=\"<your reply>\" )`." )
    return ( f"No filer is recorded. Do NOT use the reply hint above — \"last call\" is a bell, not a "
             f"session, and a reply to it bounces. Read the row's `owner_persona` with "
             f"`task_get( \"{record[ 'row' ]}\" )` and `dm_send` your reply to that persona." )


def wrap_body( record ):
    """Return the last-call DM: stop starting, start finishing, and acknowledge."""
    return (
        f"🔔 **LAST CALL — {record[ 'wrap' ]}.** Closing time is {record[ 'close' ]}.\n\n"
        "Stop starting, start finishing. Finish the step in flight, reach a safe checkpoint, write "
        "or amend your memento if a re-spin is near, and surface anything that needs the operator "
        "**while he is still here**. Do not start a new investigation and do not spawn.\n\n"
        f"**Your declared deliverables at closing time**: {', '.join( record[ 'deliverables' ] )}.\n\n"
        "🔴 **ACK this in one line, to the filer** — the ACK is the liveness check, not politeness. "
        "A seat that has wedged looks exactly like a seat that is quietly working, and the point of "
        "the warning is to find that out while there is still time to act on it.\n\n"
        f"↳ {ack_address( record )}\n\n"
        f"Row `{record[ 'row' ][ :8 ]}` · workflow: planning-is-prompting → workflow/last-call.md"
    )


def rollup_day( record ):
    """
    Return the working day the close's roll-up covers, as "YYYY-MM-DD".

    Ensures:
        - uses the day last call rang (`wrap_at`), so a close after midnight still counts
          the day the work was done
        - falls back to the day of `close_at`, then None when neither can be read
    """
    for key in ( "wrap_at", "close_at" ):
        try:
            return datetime.datetime.fromisoformat( record[ key ] ).date().isoformat()
        except ( KeyError, TypeError, ValueError ):
            continue
    return None


def rollup_step( record ):
    """
    Return the closing-time paragraph for the standing cross-repo LoC roll-up.

    Ensures:
        - it runs once per close, by the filer, after every push and before the summary
          card, over the whole working day
        - it uses --no-confirm because the operator may already be away
        - names the filer when recorded, otherwise the row's owner
        - carries the literal command, so nobody has to remember it
    """
# Rick ordered this by voice (2026-11-10, row 21f59130). It is not a declared deliverable: it runs on
# every close, and only the filer runs it, so three managers closing together produce one roll-up.
    day     = rollup_day( record ) or "<the working day, YYYY-MM-DD>"
    who     = f"**{record[ 'filer' ]}** (the filer)" if record.get( "filer" ) else "the row's owner"
    command = f'/plan-loc-delta-global --no-confirm --since "{day} 00:00:00" --until "{day} 23:59:59"'
    return (
        f"📊 **Standing step, filer only: the cross-repo LoC roll-up.** {who} runs it once, after "
        f"every push has reported and before the summary card:\n"
        f"`{command}`\n"
        "Other seats do not run it. Report it like a deliverable: one line with the output path, "
        "or the reason it did not run."
    )


def close_body( record ):
    """
    Return the closing-time DM: run each declared deliverable, one receipted line each.

    It always carries the filer's roll-up step (rollup_step), whatever was declared.
    """
    items = "\n".join( f"  {i}. {d}" for i, d in enumerate( record[ "deliverables" ], start=1 ) )
    return (
        f"🔔 **CLOSING TIME — {record[ 'close' ]}.** Run your declared deliverables now, in order:\n"
        f"{items}\n\n"
        "For each one: run it, produce a **receipt** (a sha, a test-run id, a path, an exit code — "
        "not a claim), and report one line: deliverable · done/not-done · receipt or reason.\n\n"
        "🔴 **Every declared deliverable gets a line, including the ones you could not do.** An "
        "unmet deliverable is reported and carried, never blocked on — but an omission and a "
        "failure look identical from the operator's side, which is the defect this exists to "
        "prevent.\n\n"
        f"{rollup_step( record )}\n\n"
        f"↳ Report to: {ack_address( record )}\n\n"
        "⚠️ The ritual runs what was **declared** and invents no scope. A deliverable named here "
        "carries its own authorization for that item only — nothing else in the standing gate list "
        "moves.\n\n"
        f"Row `{record[ 'row' ][ :8 ]}` · workflow: planning-is-prompting → workflow/last-call.md"
    )


# ── actions ──────────────────────────────────────────────────────────────────────────────────────

def install( row_id, wrap, close, participants, deliverables, date=None, filer=None,
             crontab_file=None, now=None, today=None ):
    """
    Install or replace the crontab lines and payload cache of one Last Call.

    Requires:
        - row_id is a task-store row id
        - wrap and close are "HH:MM"
        - participants and deliverables are non-empty lists

    Ensures:
        - exactly two crontab lines are tagged for this row
        - re-running with the same arguments is byte-identical; `move` is the same path
        - returns { installed, lines, schedule, wrap_at, close_at }
        - writes nothing when the crontab could not be read or backed up

    Raises:
        - ValueError on a bad row id, a bad time, or an empty roster or deliverable list
        - ValueError when the API key cannot be read or no operator is configured: the bell
          would ring into 401s, and install time is when a human is watching
    """
    slug = row_slug( row_id )
    if not participants:  raise ValueError( "a Last Call with no participants binds nobody" )
    if not deliverables:  raise ValueError( "a Last Call with no deliverables is a reminder to close, "
                                            "which is the failure it exists to prevent" )
    if not read_api_key():
        raise ValueError( "the API key cannot be read (set LUPIN_ROOT or LAST_CALL_API_KEY_FILE) — "
                          "every poke would answer 401 and reach nobody" )
    if not operator_target():
        raise ValueError( "no operator to alert (set LAST_CALL_OPERATOR or LUPIN_DEV_EMAIL) — "
                          "a bell that fails would fail silently" )
    wrap_dt, close_dt = resolve_window( wrap, close, date, today )

    logs = log_dir()
    try:
        logs.mkdir( parents=True, exist_ok=True )
    except OSError:
        pass
    log = logs / f"last-call-{slug}.log"

    # 🔴 THE LOCK SPANS THE READ AND THE WRITE, NOT THE WRITE ALONE. A lock taken only around
    # `apply_crontab` would still lose lines: by the time this process asked for it, `current`
    # would already be a snapshot from before the other writer's commit.
    try:
        with lock_for( crontab_file, owner=f"last_call set {slug}" ):
            current = read_crontab( crontab_file )
            if current is None:
                return { "installed": False, "error": "the crontab could not be read" }

            stripped, _removed = strip_row( current, slug )
            env   = cron_env()
            lines = [ build_line( row_id, "wrap",  wrap_dt,  script_path(), log, env ),
                      build_line( row_id, "close", close_dt, script_path(), log, env ) ]
            new_text = stripped + "\n".join( lines ) + "\n"

            if not apply_crontab( new_text, current, crontab_file ):
                return { "installed": False, "error": "the crontab write was refused" }
    except CrontabLockTimeout as e:
        return { "installed": False, "error": f"the crontab lock was not free: {e}" }

    record = {
        "row"          : row_id,
        "wrap"         : wrap,
        "close"        : close,
        "wrap_at"      : wrap_dt.isoformat( timespec="minutes" ),
        "close_at"     : close_dt.isoformat( timespec="minutes" ),
        "participants" : participants,
        "deliverables" : deliverables,
        "filer"        : filer,
        "declared_ts"  : ( now or datetime.datetime.now() ).isoformat( timespec="seconds" ),
    }
    path = write_schedule( record )
    return { "installed": True, "lines": lines, "schedule": str( path ),
             "wrap_at": record[ "wrap_at" ], "close_at": record[ "close_at" ] }


def close_row( row_id, closer=None ):
    """
    Close the store row, which cancels the Last Call for the whole fleet.

    Requires:
        - closer( row_id ) is the test seam returning ( ok, detail ); None for the real store

    Ensures:
        - returns ( True, detail ) when the row is closed
        - returns ( False, detail ) otherwise, and the caller reports it rather than claim
          cancellation; a worker seat gets a 403 and must ask its manager
        - the `reason` says the Last Call was cancelled, so a `done` row does not claim a
          close that never ran
        - the attestation value is a placeholder the server replaces with the manager
          identity; only `reason` is stored
        - never raises
    """
# Close, not drop, and that is measured (Mr. Radio, reviewing feeec70, 2026-09-23). The unpromoted row
# sits in `not_approved`, and task_approval_settings.requested_move treats not_approved -> dropped as an
# admission. Against the live gate a manager seat is refused 403 on ->dropped and allowed on ->done;
# only Rick's account can drop it. A promoted row differs (queued -> dropped passes no gate), so the
# old "drop the row" advice was right for exactly the case the ruling says not to create.
    if closer is not None: return closer( row_id )
    status, body = _post( f"/api/tasks/{row_id}/transition", payload={
        "to_status"    : "done",
        "actor"        : os.environ.get( "LAST_CALL_ACTOR", "last-call" ),
        "reason"       : "Last Call CANCELLED by the operator — the schedule was called off, not run. "
                         "Closed rather than dropped because a held row cannot be dropped by a seat.",
        "receipt_refs" : { "manager_attestation": "cancelled by the operator's word" },
    } )
    if status == 200: return True, "row closed"
    if status == 403:
        return False, ( f"the store refused the close (HTTP 403): {body[ :200 ]} — a manager seat "
                        f"closes a held row; a worker cannot. Ask your manager, or have Rick drop it" )

    # 🔴 ALREADY CLOSED IS NOT A REFUSED CLOSE (measured 2026-09-25, cancelling row 3d741e8b, which
    # had been `done` for a day). The store answers 422 "item is terminal ('done')" when the row is
    # ALREADY in the state this verb is reaching for. Reading that as a refusal made `cancel` print
    # "the ROW IS STILL OPEN — a line on another machine would still ring" over a closed row, and
    # exit 2. That is the same defect class as row 8a838de5 itself: the report and the world
    # disagree, and the reader is sent to chase something that is not there.
    if status == 422 and "is terminal" in body.lower():
        return True, "row was already terminal — nothing to close"

    return False, f"the store refused the close (HTTP {status}): {body[ :200 ]}"


def cancel( row_id, crontab_file=None, close=False, closer=None ):
    """
    Remove this row's lines and payload cache, and optionally close the row.

    Requires:
        - close is True for an operator cancellation, False for an internal sweep

    Ensures:
        - returns { cancelled, removed, row_closed, row_detail }
        - a row with no lines is reported as already cancelled, not as an error
        - every sweep `fire` performs passes `close=False`: an expiry sweep runs from cron
          with no manager seat, so a close would 403, and a sweep for an already closed row
          must not close it again
        - the crontab read and write happen under the shared lock; a timeout aborts rather
          than overwrite another writer's changes
    """
    slug = row_slug( row_id )

    try:
        with lock_for( crontab_file, owner=f"last_call cancel {slug}" ):
            current = read_crontab( crontab_file )
            if current is None:
                return { "cancelled": False, "error": "the crontab could not be read" }

            new_text, removed = strip_row( current, slug )
            if removed and not apply_crontab( new_text, current, crontab_file ):
                return { "cancelled": False, "error": "the crontab write was refused" }
    except CrontabLockTimeout as e:
        return { "cancelled": False, "error": f"the crontab lock was not free: {e}" }

    delete_schedule( row_id )

    row_closed, row_detail = ( None, "not attempted — internal sweep" )
    if close:
        row_closed, row_detail = close_row( row_id, closer )

    return { "cancelled": True, "removed": removed,
             "row_closed": row_closed, "row_detail": row_detail }


def status( row_id=None, crontab_file=None, reader=None, logs=None ):
    """
    Report which Last Calls are installed and whether each is live.

    Requires:
        - row_id narrows to one row, or None for every installed one

    Ensures:
        - returns [ { row, slug, stages, schedule, row_status, live } ]
        - an unreadable store gives `row_status` None and `live` True, since it will ring
        - `last_fire` is the fire log's last record, or None when cron has not run
        - `fire_failed` is True when that line was the shell refusing the command
    """
    current = read_crontab( crontab_file )
    if current is None: return None

    by_slug = {}
    for line, slug, stage in tagged_lines( current ):
        by_slug.setdefault( slug, { "slug": slug, "stages": {} } )[ "stages" ][ stage ] = line

    out = []
    for slug, entry in sorted( by_slug.items() ):
        record = None
        for candidate in sorted( state_dir().glob( f"{slug}.json" ) ):
            try:
                record = json.loads( candidate.read_text( encoding="utf-8" ) )
            except ( OSError, ValueError ):
                record = None
        full = record.get( "row" ) if record else None
        if row_id and slug != row_slug( row_id ): continue
        state = row_status( full, reader ) if full else None
        fired = last_fire( slug, logs )
        out.append( {
            "row"        : full,
            "slug"       : slug,
            "stages"     : entry[ "stages" ],
            "schedule"   : record,
            "row_status" : state,
            "live"       : state not in CLOSED and state != "missing",
            # row 8a838de5: installed is not the same as working. `last_fire` is None until cron
            # has run the line at all, and carries failed=True when the shell refused it.
            "last_fire"  : fired,
            "fire_failed": bool( fired and fired[ "failed" ] ),
        } )
    return out


def fire( row_id, stage, crontab_file=None, reader=None, sender=None, notifier=None,
          active_reader=None, now=None, stale_hours=DEFAULT_STALE_HOURS, closer=None ):
    """
    Check the row, poke the seats and clean up after the close (cron runs this).

    Requires:
        - stage is "wrap" or "close"
        - sender( recipient, body ) and notifier( message, abstract, priority ) deliver

    Ensures:
        - an absent payload cache removes the orphaned lines and pokes nobody
        - a done, dropped or missing row removes its lines and pokes nobody, which is how
          dropping the row cancels the schedule
        - an unreadable row pokes anyway and says the check did not run
        - delivery to no seat returns `poked: False, reached_nobody: True` and tells the
          operator at urgent priority; never `poked: true` over no recipients
        - a schedule more than `stale_hours` past close is swept, so the day-of-month line
          cannot ring again a year later
        - after the close stage fires, the row's lines and payload cache are removed
        - returns a result dict; never raises
    """
    now    = now or datetime.datetime.now()
    slug   = row_slug( row_id )
    send   = sender   or dm
    tell   = notifier or notify_operator
    record = read_schedule( row_id )

    if record is None:
        cancel( row_id, crontab_file, close=False, closer=closer )
        print( f"LAST CALL: no schedule for row {slug} — removed the orphaned crontab lines.",
               file=sys.stderr )
        return { "poked": False, "reason": "no schedule on disk", "swept": True }

    try:
        close_at = datetime.datetime.fromisoformat( record[ "close_at" ] )
    except ( KeyError, ValueError ):
        close_at = None
    if close_at is not None and ( now - close_at ).total_seconds() > stale_hours * 3600:
        cancel( row_id, crontab_file, close=False, closer=closer )
        return { "poked": False, "reason": f"schedule expired at {record[ 'close_at' ]}", "swept": True }

    state = row_status( row_id, reader )
    if state in CLOSED or state == "missing":
        cancel( row_id, crontab_file, close=False, closer=closer )
        return { "poked": False, "reason": f"row is {state} — the Last Call was cancelled", "swept": True }

    unread = state is None
    names, notes = resolve_participants( record[ "participants" ], active_reader )
    body = ( wrap_body if stage == "wrap" else close_body )( record )
    if unread:
        body = ( "⚠️ *The store row could not be read at fire time, so this bell rang without its "
                 "cancellation check. If this Last Call was called off, ignore it.*\n\n" ) + body

    results = []
    for name in names:
        code, detail = send( name, body )
        results.append( { "persona": name, "status": code, "detail": detail } )

    # Any 2xx is a delivery: /api/dm/send answers 201 Created. Counting only 200 made the
    # 2026-09-27 22:15 bell reach all three seats and still report "reached nobody".
    delivered = [ r for r in results if 200 <= r[ "status" ] < 300 ]
    failed    = [ r for r in results if not 200 <= r[ "status" ] < 300 ]
    word      = STAGE_WORDS[ stage ]
    spoken    = ( f"{word.capitalize()}: {len( delivered )} of {len( results )} seats reached."
                  if results else f"{word.capitalize()} rang, but it resolved to no seats." )
    abstract  = (
        f"🔔 **{word.upper()}** — row `{slug}`  \n"
        f"last call {record[ 'wrap' ]} · closing time {record[ 'close' ]}  \n"
        f"deliverables: {', '.join( record[ 'deliverables' ] )}  \n"
        f"declared roster: {', '.join( record[ 'participants' ] )}  \n"
        + ( "resolved: " + "; ".join( notes ) + "  \n" if notes else "" )
        + ( "⚠️ row status UNREAD — rang without the cancellation check  \n" if unread else
            f"row status: {state}  \n" )
        + f"delivered: {len( delivered )}/{len( results )}"
        + ( "  \n🔴 FAILED: " + ", ".join( f"{r[ 'persona' ]} (HTTP {r[ 'status' ]})" for r in failed )
            if failed else "" )
        + "  \n[Open: last-call.md](/app/docs?path=planning-is-prompting/workflow/last-call.md)"
    )
    # 🔴 A BELL THAT REACHED NOBODY DID NOT RING (row d92dc473). It used to report `poked: true`
    # with an empty recipient list. Now it is urgent to the operator and false in the result.
    reached_nobody = not delivered
    if reached_nobody:
        spoken   = f"{word.capitalize()} FAILED: the bell reached nobody. Close out by hand."
        abstract = "🔴 **REACHED NOBODY**  \n" + abstract
    tell_code, _tell_detail = tell( spoken, abstract, "urgent" if reached_nobody else "high" )

    swept = False
    if stage == "close":
        cancel( row_id, crontab_file, close=False, closer=closer )
        swept = True

    return { "poked": not reached_nobody, "reached_nobody": reached_nobody, "stage": stage,
             "row_status": state, "unread": unread, "recipients": results, "notes": notes,
             "operator_notify": tell_code, "swept": swept }


# ── CLI ──────────────────────────────────────────────────────────────────────────────────────────

def _print_install( result ):
    """Print the result of an install."""
    if not result.get( "installed" ):
        print( f"LAST CALL: NOT installed — {result.get( 'error' )}", file=sys.stderr )
        return 2
    print( f"last call  {result[ 'wrap_at' ]}" )
    print( f"closing    {result[ 'close_at' ]}" )
    print( f"schedule   {result[ 'schedule' ]}" )
    for line in result[ "lines" ]: print( f"  {line}" )
    return 0


def main( argv=None ):
    """Parse the arguments, run the verb and return its exit code."""
    parser = argparse.ArgumentParser( description="Install, inspect, move or cancel a Last Call." )
    sub    = parser.add_subparsers( dest="action", required=True )

    def common( p ):
        """Add the arguments every verb shares."""
        p.add_argument( "--row", required=True, help="the task-store row id that makes this visible" )
        p.add_argument( "--crontab-file", default=None, help="act on this file instead of the real crontab" )

    p_set = sub.add_parser( "set", help="declare a Last Call" )
    common( p_set )
    p_set.add_argument( "--wrap",  required=True, help="last call, HH:MM" )
    p_set.add_argument( "--close", required=True, help="closing time, HH:MM" )
    p_set.add_argument( "--participants", required=True, help='comma-separated, or "all managers" / "everyone"' )
    p_set.add_argument( "--deliverables", required=True, help="comma-separated, e.g. 'push, backup'" )
    p_set.add_argument( "--date",  default=None, help="YYYY-MM-DD; today when omitted" )
    p_set.add_argument( "--filer", default=None, help="the manager who filed it" )

    p_move = sub.add_parser( "move", help="change the times of an installed Last Call" )
    common( p_move )
    p_move.add_argument( "--wrap",  default=None )
    p_move.add_argument( "--close", default=None )
    p_move.add_argument( "--date",  default=None )

    p_cancel = sub.add_parser( "cancel", help="remove an installed Last Call" )
    common( p_cancel )

    p_status = sub.add_parser( "status", help="what is installed, and is it still live" )
    p_status.add_argument( "--row", default=None )
    p_status.add_argument( "--crontab-file", default=None )

    p_fire = sub.add_parser( "fire", help="cron calls this — check the row, then poke" )
    common( p_fire )
    p_fire.add_argument( "--stage", required=True, choices=list( STAGES ) )

    args     = parser.parse_args( argv )
    crontab  = Path( args.crontab_file ) if getattr( args, "crontab_file", None ) else None

    try:
        if args.action == "set":
            return _print_install( install(
                args.row, args.wrap, args.close,
                split_list( args.participants ), split_list( args.deliverables ),
                date=args.date, filer=args.filer, crontab_file=crontab ) )

        if args.action == "move":
            record = read_schedule( args.row )
            if record is None:
                print( f"LAST CALL: no schedule on disk for row {args.row[ :8 ]} — declare it with `set`.",
                       file=sys.stderr )
                return 1
            return _print_install( install(
                args.row, args.wrap or record[ "wrap" ], args.close or record[ "close" ],
                record[ "participants" ], record[ "deliverables" ],
                date=args.date, filer=record.get( "filer" ), crontab_file=crontab ) )

        if args.action == "cancel":
            result = cancel( args.row, crontab, close=True )
            if not result.get( "cancelled" ):
                print( f"LAST CALL: NOT cancelled — {result.get( 'error' )}", file=sys.stderr )
                return 2
            for line in result[ "removed" ]: print( f"removed  {line}" )
            if not result[ "removed" ]: print( f"no Last Call installed for row {args.row[ :8 ]}" )
            if result[ "row_closed" ]:
                print( f"row      CLOSED — {result[ 'row_detail' ]}. The bell is now off for the "
                       f"whole fleet, on every machine, because `fire` reads the row before it pokes." )
                return 0
            # 🔴 SAY IT LOUDLY. The local lines are gone on THIS machine; a live line elsewhere will
            # still ring, because the row is what every other machine checks.
            print( f"row      NOT CLOSED — {result[ 'row_detail' ]}", file=sys.stderr )
            print( "⚠️  the local crontab lines are gone, but the ROW IS STILL OPEN — a line on "
                   "another machine would still ring. Ask a manager seat to close it, or Rick to "
                   "drop it.", file=sys.stderr )
            return 2

        if args.action == "status":
            rows = status( args.row, crontab )
            if rows is None:
                print( "LAST CALL: the crontab could not be read", file=sys.stderr )
                return 1
            if not rows:
                print( "no Last Call installed" )
                return 0
            for entry in rows:
                record = entry[ "schedule" ] or {}
                state  = entry[ "row_status" ] or "UNREAD (the store could not be reached)"
                fired  = entry[ "last_fire" ]
                # row 8a838de5: LIVE on its own was the defect. The bell had already rung twice
                # into a "Permission denied" and this line still printed LIVE, because liveness
                # was read from the crontab and the store and never from whether cron's command
                # ran. A failed fire now qualifies the word in the headline, not a footnote.
                verdict = "LIVE" if entry[ "live" ] else "cancelled — the bell will not ring"
                if entry[ "fire_failed" ]: verdict += " · 🔴 BUT THE LAST FIRE FAILED"
                print( f"row {entry[ 'row' ] or entry[ 'slug' ]} · {state} · {verdict}" )
                print( f"  last call {record.get( 'wrap_at', '?' )} · closing {record.get( 'close_at', '?' )}" )
                print( f"  participants: {', '.join( record.get( 'participants', [] ) ) or '?'}" )
                print( f"  deliverables: {', '.join( record.get( 'deliverables', [] ) ) or '?'}" )
                if fired is None:
                    print( "  last fire: cron has not run this line yet" )
                elif fired[ "failed" ]:
                    print( f"  last fire: FAILED — the shell refused the command: {fired[ 'line' ]}" )
                else:
                    print( f"  last fire: {fired[ 'line' ]}" )
                for stage in STAGES:
                    if stage in entry[ "stages" ]: print( f"  {entry[ 'stages' ][ stage ]}" )
            return 0

        if args.action == "fire":
            result = fire( args.row, args.stage, crontab )
            print( json.dumps( result, indent=2, ensure_ascii=False ), flush=True )
            if result.get( "reached_nobody" ):
                # The log's LAST line is what `status` reads, so the failure has to be last.
                print( f"LAST CALL: FAILED — the {args.stage} bell reached nobody", file=sys.stderr )
                return 4
            return 0

    except ValueError as e:
        print( f"LAST CALL: refused — {e}", file=sys.stderr )
        return 3
    except RuntimeError as e:
        print( f"LAST CALL: {e}", file=sys.stderr )
        return 1

    return 0


if __name__ == "__main__":
    sys.exit( main() )
