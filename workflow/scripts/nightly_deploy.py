#!/usr/bin/env python3
"""
Ship the day's merged work to a project's remote host, only if the merge worked.

    python3 nightly_deploy.py --repo <checkout> [--config <file>] [--dry-run]

Rick's rulings follow.
    - Standing authority for the nightly deploy, "contingent on the merge working before
      pushing". A failed merge means no deploy that night, and a follow-up row is filed
      "for the next morning after the merge issues are resolved".
    - The host goes back to the state it was in. A suspended VM started for the deploy is
      suspended again.

Git deploys a branch head, not a set of commits. Managers merge to the working branch once
work is green and reviewed, so its head is what qualifies. Work in progress lives on
worktree branches and never ships. The gate refuses a head that is mid-merge, has
unresolved paths or fails the project's own GATE_CMD.

The config is per project, in `<repo>/.claude/nightly-deploy.env`, as key="value" lines.
    DEPLOY_BRANCH     required  the branch to ship; the checkout must be on it.
    DEPLOY_CMD        required  ships HEAD and restarts the remote.
    REMOTE_REF_CMD    required  prints a line starting with the sha the remote now runs.

    project, owner    required  where the follow-up row goes, and which manager owns it.
    STATE_CMD         optional  prints the host's power state (e.g. Running, suspended).
    START_CMD         optional  wakes a sleeping host.
    STOP_CMD          optional  puts it back.
    SUSPENDED_STATES  optional  comma list, default "SUSPENDED,TERMINATED,STOPPED".
    GATE_CMD          optional  extra merge gate; non-zero means the merge did not work.
    ENV_<name>        optional  exported to every command as <name>.

START_CMD and STOP_CMD run with NIGHTLY_PRIOR_STATE set to what STATE_CMD read. Waking and
restoring differ by state (GCE: `resume` and `suspend`, or `start` and `stop`). ENV_ is how
cron gets variables a login shell has.

Commands run through bash in the repo root; the config is trusted like a crontab.

Exit codes:
    0  deployed, and the remote runs the dev head (parity receipt printed).
    1  the config is missing or incomplete; nothing ran.
    3  the merge gate failed: nothing deployed, follow-up row filed.
    4  deploy or parity check failed: follow-up row filed, host state restored.
"""
# Row 6eaad077. Rick's rulings were given 2026-09-28 (an ask answered, not defaulted). Lupin's
# DEPLOY_CMD is `src/scripts/lupin-vm.sh deploy`. The ENV_ need is row d92dc473: the Last Call bell
# failed that way, every call answering 401 from cron.

import argparse
import datetime
import json
import os
import shlex
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


API_KEY_RELATIVE   = "src/conf/keys/notification-api-claude-code-dev"
REQUIRED_KEYS      = ( "DEPLOY_BRANCH", "DEPLOY_CMD", "REMOTE_REF_CMD", "PROJECT", "OWNER" )
DEFAULT_SUSPENDED  = "SUSPENDED,TERMINATED,STOPPED"


def read_config( path ):
    """
    Parse a key="value" env file.

    Ensures:
        - returns a dict of the keys found, quotes stripped; blank lines and # comments ignored
        - returns None when the file cannot be read
    """
    try:
        text = Path( path ).read_text( encoding="utf-8" )
    except OSError:
        return None
    config = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith( "#" ) or "=" not in line: continue
        key, value = line.split( "=", 1 )
        config[ key.strip() ] = value.strip().strip( "\"'" )
    return config


def missing_keys( config ):
    """
    Ensures:
        - returns the required keys that are absent or blank, in declaration order
    """
    return [ k for k in REQUIRED_KEYS if not config.get( k ) ]


def command_env( config, base=None ):
    """
    Ensures:
        - returns a copy of base (default os.environ) plus every ENV_<name> key as <name>
    """
    env = dict( os.environ if base is None else base )
    for key, value in config.items():
        if key.startswith( "ENV_" ) and len( key ) > 4: env[ key[ 4: ] ] = value
    return env


def make_runner( repo, env ):
    """
    Build the command runner.

    Ensures:
        - returns run( cmd ) -> ( returncode, stdout )
        - stderr is folded into stdout so a failure explains itself; never raises
    """
    def run( cmd ):
        """Run cmd through bash in the repo and return ( returncode, output )."""
        try:
            done = subprocess.run( [ "bash", "-c", cmd ], cwd=repo, env=env, capture_output=True, text=True )
        except OSError as e:
            return 127, str( e )
        return done.returncode, ( done.stdout + done.stderr ).strip()
    return run


def git( repo, *args ):
    """
    Ensures:
        - returns ( returncode, stdout stripped ); never raises
    """
    try:
        done = subprocess.run( [ "git", "-C", str( repo ), *args ], capture_output=True, text=True )
    except OSError as e:
        return 127, str( e )
    return done.returncode, done.stdout.strip()


def merge_gate( repo, config, run, git_fn=git ):
    """
    Did the day's merge work? Rick's condition for deploying at all.

    Ensures:
        - returns ( True, "" ) when the checkout is on DEPLOY_BRANCH, not mid-merge, has no
          unresolved paths, and GATE_CMD (if configured) exits 0
        - returns ( False, <reason> ) naming the first condition that failed
    """
    branch = config[ "DEPLOY_BRANCH" ]
    rc, current = git_fn( repo, "rev-parse", "--abbrev-ref", "HEAD" )
    if rc != 0:                       return False, f"could not read the checkout's branch ({current[ :120 ]})"
    if current != branch:             return False, f"checkout is on {current}, not {branch}"
    rc, _ = git_fn( repo, "rev-parse", "-q", "--verify", "MERGE_HEAD" )
    if rc == 0:                       return False, "a merge is still in progress (MERGE_HEAD exists)"
    rc, unmerged = git_fn( repo, "diff", "--name-only", "--diff-filter=U" )
    if rc != 0:                       return False, "could not list unresolved paths"
    if unmerged:                      return False, f"unresolved merge paths: {', '.join( unmerged.split()[ :5 ] )}"
    gate = config.get( "GATE_CMD" )
    if gate:
        rc, out = run( gate )
        if rc != 0:                   return False, f"GATE_CMD exited {rc}: {out[ -200: ]}"
    return True, ""


def first_field( text ):
    """
    Return the first token of the last non-blank line, or "".

    Remote commands often print banners before the answer.
    """
    lines = [ ln for ln in ( text or "" ).splitlines() if ln.strip() ]
    return lines[ -1 ].split()[ 0 ] if lines else ""


def same_commit( a, b ):
    """
    Ensures:
        - True when both are at least 7 hex chars and one is a prefix of the other
    """
    if len( a ) < 7 or len( b ) < 7: return False
    return a.startswith( b ) or b.startswith( a )


def with_prior( state, cmd ):
    """
    Ensures:
        - returns cmd prefixed so it runs with NIGHTLY_PRIOR_STATE=<state> exported
    """
    return f"export NIGHTLY_PRIOR_STATE={shlex.quote( state )}; {cmd}"


def api_base():
    """Return NIGHTLY_DEPLOY_API_BASE, else http://localhost:7999, with no trailing slash."""
    return os.environ.get( "NIGHTLY_DEPLOY_API_BASE", "http://localhost:7999" ).rstrip( "/" )


def read_api_key():
    """
    Ensures:
        - returns the hook-lane API key, or "" when it cannot be read
    """
    override = os.environ.get( "NIGHTLY_DEPLOY_API_KEY_FILE" )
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


def file_followup( config, reason, head, today=None ):
    """
    File the next-morning row Rick asked for when a nightly deploy does not happen.

    Ensures:
        - returns ( True, <row id> ) on a 2xx, else ( False, <why> ). Never raises
    """
    today   = today or datetime.date.today().isoformat()
    project = config[ "PROJECT" ]
    payload = {
        "item_class"          : "task",
        "title"               : f"[{project.upper()}] Nightly deploy skipped {today}: fix it, then deploy",
        "project"             : project,
        "created_by"          : "nightly-deploy",
        "owner_persona"       : config[ "OWNER" ],
        "accountable_manager" : config[ "OWNER" ],
        "priority"            : "P1",
        "correlation_key"     : "epic:nightly-deploy",
        "body"                : ( f"Filed by nightly_deploy.py on {today}. Branch {config[ 'DEPLOY_BRANCH' ]} at "
                                  f"{head or '?'} was NOT deployed.\nReason: {reason}\n\nRick, 2026-09-28: the "
                                  f"deploy is contingent on the merge working; resolve this in the morning, then "
                                  f"run nightly_deploy.py by hand. Close this row with the parity receipt." ),
    }
    req = urllib.request.Request(
        f"{api_base()}/api/tasks", data=json.dumps( payload ).encode(), method="POST",
        headers={ "X-API-Key": read_api_key(), "Content-Type": "application/json" },
    )
    try:
        with urllib.request.urlopen( req, timeout=30 ) as r:
            body = json.loads( r.read().decode() or "{}" )
            return True, body.get( "id", "?" )
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}: {e.read().decode()[ :200 ]}"
    except Exception as e:                                 # noqa: BLE001 — report, never crash
        return False, str( e )


def deploy( repo, config, run, git_fn=git, filer=file_followup, dry_run=False ):
    """
    The whole nightly step: gate, wake, deploy, prove parity, restore, and file on failure.

    Requires:
        - config holds every REQUIRED_KEYS entry

    Ensures:
        - returns ( exit_code, [ report lines ] ) per the module's exit codes
        - a host this call woke is put back to sleep on every path after the wake, success or not
        - on exit 3 or 4 a follow-up row is filed (not in dry-run), and the report says whether
          the filing itself worked
    """
    lines    = []
    _, head  = git_fn( repo, "rev-parse", "HEAD" )
    ok, why  = merge_gate( repo, config, run, git_fn )

    def fail( code, reason ):
        """Report the failure, file the follow-up row unless dry-run, and return code."""
        lines.append( f"NIGHTLY DEPLOY SKIPPED: {reason}" if code == 3 else f"NIGHTLY DEPLOY FAILED: {reason}" )
        if dry_run:
            lines.append( "(dry-run) a follow-up row would be filed" )
        else:
            filed, detail = filer( config, reason, head )
            lines.append( f"Follow-up row filed: {detail}" if filed else f"🔴 FOLLOW-UP ROW NOT FILED: {detail}" )
        return code, lines

    if not ok: return fail( 3, why )
    if dry_run:
        lines.append( f"(dry-run) merge gate passed; would deploy {config[ 'DEPLOY_BRANCH' ]} at {head[ :12 ]}" )
        return 0, lines

    suspended_states = { s.strip().upper() for s in config.get( "SUSPENDED_STATES", DEFAULT_SUSPENDED ).split( "," ) }
    woke, state      = False, "unknown"
    if config.get( "STATE_CMD" ):
        rc, out = run( config[ "STATE_CMD" ] )
        state   = first_field( out ).upper() if rc == 0 else "unknown"
        if state in suspended_states:
            if not config.get( "START_CMD" ): return fail( 4, f"host is {state} and no START_CMD is configured" )
            rc, out = run( with_prior( state, config[ "START_CMD" ] ) )
            if rc != 0: return fail( 4, f"START_CMD exited {rc}: {out[ -200: ]}" )
            woke = True

    try:
        rc, out = run( config[ "DEPLOY_CMD" ] )
        if rc != 0: return fail( 4, f"DEPLOY_CMD exited {rc}: {out[ -300: ]}" )
        rc, out = run( config[ "REMOTE_REF_CMD" ] )
        remote  = first_field( out ) if rc == 0 else ""
        if not same_commit( remote, head ):
            return fail( 4, f"parity check failed: remote runs {remote or '<unreadable>'}, dev head is {head[ :12 ]}" )
        lines.append( f"VM parity: remote runs {remote[ :12 ]} == dev {head[ :12 ]} on {config[ 'DEPLOY_BRANCH' ]}" )
        return 0, lines
    finally:
        if woke:
            if not config.get( "STOP_CMD" ):
                lines.append( f"⚠️ host was {state} before the deploy and no STOP_CMD is configured; it is left running" )
            else:
                rc, out = run( with_prior( state, config[ "STOP_CMD" ] ) )
                lines.append( f"Host restored to {state}" if rc == 0 else f"🔴 STOP_CMD exited {rc}; the host is still running: {out[ -200: ]}" )


def main( argv=None ):
    """Parse the arguments, run the command and return its exit code."""
    parser = argparse.ArgumentParser( description="Nightly deploy, gated on the merge; files a row when it cannot run." )
    parser.add_argument( "--repo",    required=True, help="the checkout to deploy from" )
    parser.add_argument( "--config",  help="default: <repo>/.claude/nightly-deploy.env" )
    parser.add_argument( "--dry-run", action="store_true", help="run the merge gate only; deploy and file nothing" )
    args = parser.parse_args( argv )

    repo   = Path( args.repo ).resolve()
    path   = Path( args.config ) if args.config else repo / ".claude" / "nightly-deploy.env"
    config = read_config( path )
    if config is None:
        print( f"NIGHTLY DEPLOY DID NOT RUN: no config at {path}", file=sys.stderr )
        return 1
    missing = missing_keys( config )
    if missing:
        print( f"NIGHTLY DEPLOY DID NOT RUN: {path} is missing {', '.join( missing )}", file=sys.stderr )
        return 1

    code, lines = deploy( repo, config, make_runner( repo, command_env( config ) ), dry_run=args.dry_run )
    print( "\n".join( lines ) )
    return code


if __name__ == "__main__":
    sys.exit( main() )
