#!/usr/bin/env python3
"""
Say whether a scheduled close is near enough that a context re-spin is pointless.

A seat that re-spins shortly before closing time spends the rest of the session rebuilding
what it already knew. The re-spin paths (the manager tick and lupin's self_respin guard)
ask one question. Is there a Last Call whose closing time is within the window, with its
row still open? If so, they skip the re-spin and close out on the current context.

It is keyed on close_at, not wrap_at: the re-spin is wasted when the session ends soon.
The window is 60 minutes by default, and one flag changes it.

The schedule lives in ~/.claude/last-call/<row>.json, written by last_call.py. The store
row decides whether the close is still on: done, dropped or missing means cancelled.

    python3 last_call_window.py check [--within MINUTES] [--json]

Exit codes follow.
    0  a close is within the window: skip the re-spin.
    1  no close within the window: re-spin as usual.
    2  could not look, because a row in the window could not be read.


On exit 2 the caller decides and says so. The re-spin paths treat it as 1. Re-spinning is
what the 50% rule already does, and an unreadable store must not freeze a seat at 90%.
"""
# Store row 6380199b. Measured cases behind the 60 minutes: 29 minutes before close, skip (Rick
# called that re-spin pointless); 78 minutes before, re-spin. María ruled the window while Rick
# was away, and it goes to Rick in the blockers walkthrough. See workflow/manager-context-monitoring.md.

import argparse
import datetime
import json
import sys
from pathlib import Path

sys.path.insert( 0, str( Path( __file__ ).resolve().parent ) )

import last_call

DEFAULT_WINDOW_MINUTES = 60
CANCELLED_STATUSES     = ( "done", "dropped", "missing" )


def scheduled_closes( directory=None ):
    """
    Return every Last Call schedule on disk.

    Ensures:
        - returns records with a parseable close_at, each with close_dt added
        - skips unreadable or malformed files; never raises
    """
    directory = Path( directory ) if directory is not None else last_call.state_dir()
    records   = [ ]
    try:
        paths = sorted( directory.glob( "*.json" ) )
    except OSError:
        return records
    for path in paths:
        try:
            record = json.loads( path.read_text( encoding="utf-8" ) )
            close_dt = datetime.datetime.fromisoformat( record[ "close_at" ] )
            # last_call.py writes naive local time. An offset-bearing value (hand-edited, or a
            # future writer) is converted to naive local rather than skipped: comparing it raw
            # against naive `now` raises TypeError, and skipping it could miss a real close
            # (Sam's review, 2026-09-29).
            if close_dt.tzinfo is not None: close_dt = close_dt.astimezone().replace( tzinfo=None )
            record[ "close_dt" ] = close_dt
        except ( OSError, ValueError, KeyError, TypeError ):
            continue
        records.append( record )
    return records


def check( within_minutes=DEFAULT_WINDOW_MINUTES, now=None, reader=None, directory=None ):
    """
    Say whether a live close is within the window.

    Requires:
        - within_minutes is a positive number
        - now is a naive local datetime (last_call.py writes close_at that way), or None
        - reader is last_call.row_status's test seam, or None for the real store

    Ensures:
        - returns { verdict, within_minutes, row, close_at, minutes_left, unread }
        - "skip" when a close in [now, now + window] has an open row; row, close_at and
          minutes_left describe the nearest
        - "unknown" when none was found but a close in the window has an unreadable row;
          unread lists those rows
        - "proceed" otherwise; a close already past has fired and is not pending
        - never raises
    """
    now    = now if now is not None else datetime.datetime.now()
    limit  = now + datetime.timedelta( minutes=within_minutes )
    result = { "verdict": "proceed", "within_minutes": within_minutes, "row": None,
               "close_at": None, "minutes_left": None, "unread": [ ] }

    in_window = sorted( ( r for r in scheduled_closes( directory ) if now <= r[ "close_dt" ] <= limit ),
                        key=lambda r: r[ "close_dt" ] )
    for record in in_window:
        status = last_call.row_status( record[ "row" ], reader=reader )
        if status is None:
            result[ "unread" ].append( record[ "row" ] )
            continue
        if status in CANCELLED_STATUSES:
            continue
        result.update( verdict="skip", row=record[ "row" ], close_at=record[ "close_at" ],
                       minutes_left=round( ( record[ "close_dt" ] - now ).total_seconds() / 60, 1 ) )
        return result

    if result[ "unread" ]: result[ "verdict" ] = "unknown"
    return result


EXIT_CODES = { "skip": 0, "proceed": 1, "unknown": 2 }


def main( argv=None ):
    """Run the check verb and return its exit code (see the module docstring)."""
    parser = argparse.ArgumentParser( description="Is a Last Call close near enough to skip a context re-spin?" )
    parser.add_argument( "command", choices=[ "check" ] )
    parser.add_argument( "--within", type=float, default=DEFAULT_WINDOW_MINUTES,
                         help=f"window in minutes before closing time (default {DEFAULT_WINDOW_MINUTES})" )
    parser.add_argument( "--json", action="store_true" )
    args = parser.parse_args( argv )
    if args.within <= 0: parser.error( "--within must be positive" )

    result = check( within_minutes=args.within )
    if args.json:
        print( json.dumps( result, indent=2 ) )
    elif result[ "verdict" ] == "skip":
        print( f"SKIP the re-spin: closing time {result[ 'close_at' ]} is {result[ 'minutes_left' ]} min away "
               f"(row {result[ 'row' ]}, window {args.within:g} min)" )
    elif result[ "verdict" ] == "unknown":
        print( f"COULD NOT LOOK: rows in the window unreadable: {', '.join( result[ 'unread' ] )}" )
    else:
        print( f"no close within {args.within:g} min: re-spin as usual" )
    return EXIT_CODES[ result[ "verdict" ] ]


if __name__ == "__main__":
    sys.exit( main() )
