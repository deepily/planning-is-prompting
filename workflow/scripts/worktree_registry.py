#!/usr/bin/env python3
"""
Register an out-of-lane worktree.

It is a separate registry, not a task-store row.

A guard-minted row would land in the holding area, which no default query shows. A plain
file the janitor reads is visible at once and needs no approval. It gives the hook no new
privilege: the registrar must never be able to self-approve.

The file is one JSON object per line, append-only, at ~/.claude/worktree-registry.jsonl
(override with WORKTREE_REGISTRY for tests). Each line records:

    - ts: when it was registered (local ISO 8601).
    - expires: ts + ttl_days, after which the janitor reports it expired.
    - zone: "out" or "unknown" (the guard's verdict).
    - target: the extracted path, or the raw text when unresolved.
    - cwd: where the command ran.
    - session_ids: the creating session's full uuids, so an owner can be found.
    - command: the originating command, capped, so a line can be re-judged.

A malformed line is counted and skipped on reading, never fatal. Writing must fail loud:
the guard blocks a creation only when this write fails, since an unregistered out-of-lane
worktree is the orphan the mechanism prevents.
"""
# Row 14761ef1. Rick, 2026-09-23, ask_multiple_choice, a real keypress. The self-approve constraint is
# Rachel's.

import datetime
import json
import os

REGISTRY_PATH = os.environ.get(
    "WORKTREE_REGISTRY",
    os.path.join( os.path.expanduser( "~" ), ".claude", "worktree-registry.jsonl" )
)
DEFAULT_TTL_DAYS = 7
COMMAND_CAP      = 400


class RegistryWriteError( RuntimeError ):
    """Raised when a registration cannot be written. The guard turns this into a block."""


def register( zone, target, cwd, session_ids, command, ttl_days=DEFAULT_TTL_DAYS, path=None, now=None ):
    """
    Append one registration line.

    Requires:
        - zone is "out" or "unknown"
        - ttl_days is a positive int

    Ensures:
        - appends exactly one JSON line to the registry and returns the dict written
        - `expires` is `ts` plus ttl_days
        - `command` is truncated to COMMAND_CAP characters

    Raises:
        - RegistryWriteError, naming the path and the OS error, when the line cannot be written
        - ValueError for a zone other than "out"/"unknown" or a non-positive ttl
    """
    if zone not in ( "out", "unknown" ): raise ValueError( f"only out/unknown are registered, got {zone!r}" )
    if ttl_days <= 0: raise ValueError( f"ttl_days must be positive, got {ttl_days}" )
    path  = path or REGISTRY_PATH
    now   = now or datetime.datetime.now().astimezone()
    entry = {
        "ts"          : now.isoformat( timespec="seconds" ),
        "expires"     : ( now + datetime.timedelta( days=ttl_days ) ).isoformat( timespec="seconds" ),
        "zone"        : zone,
        "target"      : str( target ),
        "cwd"         : str( cwd ),
        "session_ids" : sorted( session_ids ),
        "command"     : ( command or "" )[ :COMMAND_CAP ],
    }
    try:
        os.makedirs( os.path.dirname( path ), exist_ok=True )
        with open( path, "a", encoding="utf-8" ) as fh:
            fh.write( json.dumps( entry, ensure_ascii=False ) + "\n" )
    except OSError as e:
        raise RegistryWriteError( f"could not write worktree registry {path}: {e}" ) from e
    return entry


def load( path=None ):
    """
    Read every registration.

    Ensures:
        - returns ( entries, skipped ): the parsed dicts in file order, and the count of lines
          that were not valid JSON objects
        - a missing file returns ( [], 0 )
    """
    path = path or REGISTRY_PATH
    entries, skipped = [], 0
    if not os.path.exists( path ): return entries, skipped
    with open( path, encoding="utf-8", errors="replace" ) as fh:
        for line in fh:
            if not line.strip(): continue
            try:
                obj = json.loads( line )
            except json.JSONDecodeError:
                skipped += 1
                continue
            if isinstance( obj, dict ): entries.append( obj )
            else: skipped += 1
    return entries, skipped


def is_expired( entry, now=None ):
    """
    Say whether the entry has expired.

    Ensures:
        - True when `expires` is past, False when future
        - an unparseable `expires` counts as expired, so a damaged line gets a look
    """
    now = now or datetime.datetime.now().astimezone()
    try:
        return datetime.datetime.fromisoformat( entry[ "expires" ] ) < now
    except ( KeyError, TypeError, ValueError ):
        return True
