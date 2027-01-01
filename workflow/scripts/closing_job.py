#!/usr/bin/env python3
"""
Start a long job, wait for it up to a deadline and stop it there (workflow/last-call.md).

It knows nothing about what the job is. The command, working directory and result files
are all arguments.

    closing_job.py start --name N --cwd DIR -- CMD...
    closing_job.py wait  --name N [--deadline ISO] [--result-dir DIR] [--result-glob GLOB]
    closing_job.py status --name N

start detaches the job in its own session, so it outlives the seat's shell. A shell wrapper
writes the job's exit code to a file, so the receipt's code is read and never guessed.

wait waits until the deadline. A job still running then is stopped. Term goes to every process in
its session, then kill after a short grace, and the receipt says `overrun` with
`stopped-at-deadline`. Without a deadline it waits for the job. It prints one receipt line,
appends one JSONL ledger line. It exits with the receipt's status code.

status prints the receipt-shaped state without waiting.

Receipt statuses and the wait exit code follow.
    - ok 0, failed 1, guard-refused 3 (job rc 3).
    - overrun 5: stopped at the deadline, or finished past it with rc 0.
    - not-started 6.
A job that fails or is refused past the deadline keeps its status and adds `past-deadline`.

Job rc mapping: 0 ok, 3 guard-refused, anything else failed. A job killed before the wrapper
wrote its code, or a blank or non-numeric rc file, is `failed` with rc `unknown`.

A job counts as running while any process in its session is alive, so killing the wrapper,
even with SIGKILL, does not end the wait. Term and hup sent to the wrapper reach the job's
whole process group.

Environment (no __file__ chains):
    LAST_CALL_STATE_DIR   state and ledger root (default ~/.claude/last-call).
    CLOSING_JOB_POLL      seconds between liveness checks in `wait` (default 2).
    CLOSING_JOB_GRACE     seconds between term and kill at the deadline (default 5).
"""
# Closing time never waits for a job: that is Rick's rule.

import argparse
import datetime
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

EXIT_FOR_STATUS = { "ok": 0, "failed": 1, "guard-refused": 3, "overrun": 5, "not-started": 6 }

# The wrapper: run the command, then record its exit code atomically. $1 is the rc file path.
# TERM and HUP aimed at the wrapper are forwarded to the job's whole process group (`kill 0`), and the wrapper keeps waiting for it, so
# the job's real exit code still gets written. KILL cannot be trapped; `is_running` covers that case.
WRAPPER = ( 'rc_file=$1; shift; "$@" & child=$!; trap \'trap "" TERM HUP; kill -TERM 0\' TERM HUP; '
            'wait "$child"; rc=$?; while kill -0 "$child" 2>/dev/null; do wait "$child"; rc=$?; done; '
            'echo "$rc" > "$rc_file.tmp" && mv "$rc_file.tmp" "$rc_file"; exit "$rc"' )


def state_dir():
    """
    Return the state and ledger root folder.

    Ensures:
        - returns LAST_CALL_STATE_DIR, else ~/.claude/last-call
    """
    override = os.environ.get( "LAST_CALL_STATE_DIR" )
    if override: return Path( override )
    return Path.home() / ".claude" / "last-call"


def job_paths( name ):
    """
    Return the state, rc and log paths of a job.

    Requires:
        - name is a non-empty string with no path separator

    Raises:
        - ValueError if the name is empty or holds a path separator
    """
    if not name or "/" in name or name in ( ".", ".." ): raise ValueError( f"bad job name: {name!r}" )
    jobs = state_dir() / "jobs"
    return { "state": jobs / f"{name}.json", "rc": jobs / f"{name}.rc", "log": jobs / f"{name}.log", "marker": jobs / f"{name}.start" }


def now_utc():
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.datetime.now( datetime.timezone.utc )


def session_alive( sid ):
    """
    Say whether any live process belongs to session `sid`.

    Ensures:
        - True if a non-zombie process in /proc/<pid>/stat has that session id
        - the job is a session leader, so its session id is the wrapper's pid, and the
          kernel does not reuse a pid a session still carries: a match is not a stranger
    """
    for entry in Path( "/proc" ).iterdir():
        if not entry.name.isdigit(): continue
        try:
            fields = ( entry / "stat" ).read_text().rsplit( ")", 1 )[1].split()
        except ( FileNotFoundError, ProcessLookupError ):
            continue
        if fields[0] != "Z" and fields[3] == str( sid ): return True
    return False


def session_pids( sid ):
    """Return the pids of the live, non-zombie processes in session `sid`, from /proc."""
    pids = []
    for entry in Path( "/proc" ).iterdir():
        if not entry.name.isdigit(): continue
        try:
            fields = ( entry / "stat" ).read_text().rsplit( ")", 1 )[1].split()
        except ( FileNotFoundError, ProcessLookupError ):
            continue
        if fields[0] != "Z" and fields[3] == str( sid ): pids.append( int( entry.name ) )
    return pids


def stop_job( state, grace=5.0, poll=0.05 ):
    """
    Stop every process in the job's session.

    Requires:
        - state is the dict returned by start()

    Ensures:
        - term goes to every process in the session; any alive after `grace` seconds get kill
        - returns True if the session is empty on return
    """
    for pid in session_pids( state["pid"] ):
        try: os.kill( pid, signal.SIGTERM )
        except ProcessLookupError: pass
    give_up = time.time() + grace
    while time.time() < give_up and session_alive( state["pid"] ): time.sleep( poll )
    for pid in session_pids( state["pid"] ):
        try: os.kill( pid, signal.SIGKILL )
        except ProcessLookupError: pass
    give_up = time.time() + 5
    while time.time() < give_up and session_alive( state["pid"] ): time.sleep( poll )
    return not session_alive( state["pid"] )


def is_running( state ):
    """
    Say whether the job is still running.

    Ensures:
        - True while any process in the job's session is alive, not only the wrapper: a
          wrapper killed with SIGKILL leaves the job running, and the job is what the
          closing ritual waits for
    """
    return session_alive( state["pid"] )


def read_rc( path ):
    """
    Return the job's exit code from the rc file.

    Ensures:
        - returns None if the file is absent, blank or not an integer; rc is then unknown
    """
    try:
        return int( Path( path ).read_text().strip() )
    except ( FileNotFoundError, ValueError ):
        return None


def read_state( name ):
    """Return the job's state dict, or None if it was never started."""
    path = job_paths( name )["state"]
    if not path.exists(): return None
    return json.loads( path.read_text() )


def start( name, cwd, command ):
    """
    Start a job detached.

    Requires:
        - command is a non-empty list of strings
        - cwd is an existing directory

    Ensures:
        - the job is running and its state is on disk before this returns
        - returns the state dict

    Raises:
        - ValueError if the command is empty
        - FileNotFoundError if cwd does not exist
        - FileExistsError if a job of this name is still running
    """
    if not command: raise ValueError( "no command given" )
    if not Path( cwd ).is_dir(): raise FileNotFoundError( f"cwd is not a directory: {cwd}" )
    paths = job_paths( name )
    prior = read_state( name )
    if prior is not None and is_running( prior ): raise FileExistsError( f"job {name} is already running, pid {prior['pid']}" )
    paths["state"].parent.mkdir( parents=True, exist_ok=True )
    paths["rc"].unlink( missing_ok=True )
    paths["marker"].touch()      # result files are compared with THIS file's mtime: same coarse filesystem clock, so no race
    started = now_utc()
    log = open( paths["log"], "ab" )
    proc = subprocess.Popen( [ "sh", "-c", WRAPPER, "sh", str( paths["rc"] ), *command ], cwd=cwd,
                             stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True )
    log.close()
    state = {
        "name"       : name,
        "pid"        : proc.pid,
        "started"    : started.isoformat(),
        "started_ts" : started.timestamp(),
        "cwd"        : str( cwd ),
        "command"    : command,
        "log"        : str( paths["log"] ),
    }
    paths["state"].write_text( json.dumps( state, indent=2 ) )
    return state


def classify( rc ):
    """Return the receipt status for an exit code: 0 ok, 3 guard-refused, else failed."""
    if rc == 0: return "ok"
    if rc == 3: return "guard-refused"
    return "failed"


def newest_result( result_dir, glob, since_ts ):
    """
    Return the newest result file written since the job started.

    Ensures:
        - returns the newest file matching glob in result_dir written at or after since_ts
        - since_ts is the start marker's mtime, not a wall-clock reading: both times come
          from the filesystem clock
        - returns None if there is none, or result_dir is None
    """
    if result_dir is None: return None
    fresh = [ p for p in Path( result_dir ).glob( glob ) if p.is_file() and p.stat().st_mtime >= since_ts ]
    return max( fresh, key=lambda p: p.stat().st_mtime ) if fresh else None


def read_result( path ):
    """
    Read the summary fields of a result JSON.

    Ensures:
        - returns { judge_calls, elapsed_seconds, findings, path }
        - a field the file lacks is "?"; findings is a list's length or the number given
        - an unreadable file gives "unreadable" in every field, never a guess
    """
    summary = { "judge_calls": "?", "elapsed_seconds": "?", "findings": "?", "path": str( path ) }
    try:
        data = json.loads( Path( path ).read_text() )
    except ( OSError, ValueError ):
        return { **summary, "judge_calls": "unreadable", "elapsed_seconds": "unreadable", "findings": "unreadable" }
    if not isinstance( data, dict ): return summary
    for key in ( "judge_calls", "elapsed_seconds" ):
        if key in data: summary[key] = data[key]
    if isinstance( data.get( "findings" ), list ): summary["findings"] = len( data["findings"] )
    elif isinstance( data.get( "findings" ), int ): summary["findings"] = data["findings"]
    return summary


def build_receipt( name, state, rc, finished_ts, deadline, result, stopped=False ):
    """
    Build the receipt dict of a job.

    Requires:
        - state is None only for a job that was never started

    Ensures:
        - returns name, status, rc, elapsed, past_deadline, stopped and the result summary
        - a job stopped at the deadline is always `overrun`, whatever rc the signal left
    """
    if state is None:
        return { "name": name, "status": "not-started", "rc": None, "elapsed": None, "past_deadline": False, "stopped": False, "result": None }
    status = "failed" if rc is None else classify( rc )
    past   = deadline is not None and finished_ts > deadline.timestamp()
    if stopped: status, past = "overrun", True
    elif past and status == "ok": status = "overrun"
    return { "name": name, "status": status, "rc": "unknown" if rc is None else rc, "past_deadline": past, "stopped": stopped,
             "elapsed": round( finished_ts - state["started_ts"], 1 ), "result": result }


def format_receipt( receipt ):
    """
    Return the one-line receipt.

    Ensures:
        - fields are name · status · rc · elapsed · judge_calls · elapsed_seconds ·
          findings · path
    """
    parts = [ receipt["name"], receipt["status"] ]
    if receipt["status"] == "not-started": return " · ".join( parts + [ "no job of this name was started" ] )
    parts += [ f"rc={receipt['rc']}", f"elapsed={receipt['elapsed']}s" ]
    if receipt["stopped"]: parts.append( "stopped-at-deadline" )
    elif receipt["past_deadline"] and receipt["status"] != "overrun": parts.append( "past-deadline" )
    result = receipt["result"]
    if result is None: parts.append( "result=none-written-after-start" )
    else: parts += [ f"judge_calls={result['judge_calls']}", f"elapsed_seconds={result['elapsed_seconds']}",
                     f"findings={result['findings']}", result["path"] ]
    return " · ".join( parts )


def ledger_append( receipt ):
    """Append exactly one JSON line to <state dir>/closing-job-ledger.jsonl."""
    path = state_dir() / "closing-job-ledger.jsonl"
    path.parent.mkdir( parents=True, exist_ok=True )
    entry = { "ts": now_utc().isoformat(), **{ k: v for k, v in receipt.items() if k != "result" }, "result": receipt["result"] }
    with open( path, "a" ) as handle: handle.write( json.dumps( entry ) + "\n" )


def wait( name, deadline=None, result_dir=None, result_glob="*.json", poll=None, grace=None, out=sys.stdout, err=sys.stderr ):
    """
    Wait for the job, stopping it at the deadline.

    Requires:
        - deadline is a timezone-aware datetime or None

    Ensures:
        - with no deadline, does not return while the job's process is alive
        - with a deadline, a job still alive then is stopped (stop_job) and the receipt is
          `overrun` with stopped=True
        - the wait never outlasts the deadline by more than the poll and the grace
        - prints one receipt line, appends one ledger line and returns the receipt dict
    """
    if poll is None: poll = float( os.environ.get( "CLOSING_JOB_POLL", "2" ) )
    if grace is None: grace = float( os.environ.get( "CLOSING_JOB_GRACE", "5" ) )
    state = read_state( name )
    if state is None:
        receipt = build_receipt( name, None, None, 0, deadline, None )
    else:
        paths  = job_paths( name )
        stopped = False
        while is_running( state ):
            if deadline is not None and now_utc() > deadline:
                print( f"closing_job: {name} still running at closing time; stopping it", file=err )
                if not stop_job( state, grace ): print( f"closing_job: {name} survived KILL", file=err )
                stopped = True
                break
            time.sleep( poll )
        rc = read_rc( paths["rc"] )
        finished_ts = paths["rc"].stat().st_mtime if paths["rc"].exists() else now_utc().timestamp()
        found  = newest_result( result_dir, result_glob, paths["marker"].stat().st_mtime )
        receipt = build_receipt( name, state, rc, finished_ts, deadline, read_result( found ) if found else None, stopped )
    line = format_receipt( receipt )
    print( line, file=out )
    ledger_append( receipt )
    return receipt


def status( name, out=sys.stdout ):
    """
    Print the job's state in one line.

    Ensures:
        - the line is running (pid, elapsed), finished (receipt line) or not-started
        - returns the word printed first
    """
    state = read_state( name )
    if state is None:
        print( format_receipt( build_receipt( name, None, None, 0, None, None ) ), file=out )
        return "not-started"
    if is_running( state ):
        print( f"{name} · running · pid={state['pid']} · elapsed={round( time.time() - state['started_ts'], 1 )}s", file=out )
        return "running"
    paths = job_paths( name )
    rc = read_rc( paths["rc"] )
    finished_ts = paths["rc"].stat().st_mtime if paths["rc"].exists() else now_utc().timestamp()
    print( format_receipt( build_receipt( name, state, rc, finished_ts, None, None ) ), file=out )
    return "finished"


def parse_deadline( text ):
    """
    Parse a deadline.

    Requires:
        - text is an ISO-8601 timestamp or None

    Ensures:
        - returns a timezone-aware datetime; a naive stamp is read as UTC

    Raises:
        - ValueError if text is not ISO-8601
    """
    if text is None: return None
    parsed = datetime.datetime.fromisoformat( text.replace( "Z", "+00:00" ) )
    return parsed if parsed.tzinfo else parsed.replace( tzinfo=datetime.timezone.utc )


def main( argv=None ):
    """Run the verb and return its exit code (see the module docstring)."""
    parser = argparse.ArgumentParser( description="Detach a closing job; wait for it with a receipt." )
    sub    = parser.add_subparsers( dest="verb", required=True )
    p_start = sub.add_parser( "start" )
    p_start.add_argument( "--name", required=True )
    p_start.add_argument( "--cwd", required=True )
    p_start.add_argument( "command", nargs=argparse.REMAINDER )
    p_wait = sub.add_parser( "wait" )
    p_wait.add_argument( "--name", required=True )
    p_wait.add_argument( "--deadline" )
    p_wait.add_argument( "--result-dir" )
    p_wait.add_argument( "--result-glob", default="*.json" )
    p_status = sub.add_parser( "status" )
    p_status.add_argument( "--name", required=True )
    args = parser.parse_args( argv )

    if args.verb == "start":
        command = args.command[1:] if args.command[:1] == [ "--" ] else args.command
        try:
            state = start( args.name, args.cwd, command )
        except ( ValueError, FileNotFoundError, FileExistsError ) as error:
            print( f"closing_job: not started: {error}", file=sys.stderr )
            return 2
        print( f"{args.name} · started · pid={state['pid']} · log={state['log']}" )
        return 0
    if args.verb == "wait":
        receipt = wait( args.name, parse_deadline( args.deadline ), args.result_dir, args.result_glob )
        return EXIT_FOR_STATUS[ receipt["status"] ]
    status( args.name )
    return 0


if __name__ == "__main__":
    sys.exit( main() )
