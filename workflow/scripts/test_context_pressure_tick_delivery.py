"""
Delivery tests for context-pressure-tick.sh (row 8d25f282).

Drives the real tick end to end against a local fake of the two Lupin endpoints it posts to, with a
fake LUPIN_ROOT whose stub modules stand in for read_api_key and get_api_config. Nothing here reaches
the real notification server: CONTEXT_TICK_API_BASE points at a server this file starts on 127.0.0.1.

What is pinned:
    1. an operator notify counts as sent only when /api/notify answers "delivered": true; an
       undelivered one writes no sent-state, exits 3, and the next tick retries it — without
       re-DMing the seat, which already has its warning
    2. notify_target(): a found target is used; an expected lookup failure (no config) is a failed
       delivery, exit 3; an import failure exits 4 and names the missing module
    3. a seat that recovers ends its warning episode on any delivering tick; a null reading does not
"""
import http.server
import json
import os
import subprocess
import threading
from pathlib import Path

import pytest

HERE = Path( __file__ ).resolve().parent
TICK = HERE / "context-pressure-tick.sh"

OPERATOR = "operator@example.test"

# ── /api/notify reply shapes, copied from Lupin, not written by hand ──────────────────────────────
# Source: lupin src/cosa/rest/routers/notifications.py, notify_user() (POST /api/notify), at lupin
# commit 85f8ac237 (file last changed cdc56431f, 2026-12-02). Values that vary per call are filled
# with stand-ins; every key and every constant value is as the source writes it.
#
# Offline operator, notifications.py:1481-1499 (the `if not is_connected:` reply).
REPLY_USER_NOT_AVAILABLE = {
    "status"           : "user_not_available",
    "message"          : f"User {OPERATOR} is not connected to queue UI",
    "target_user"      : OPERATOR,
    "target_system_id" : "4d1c3a0e-0000-4000-8000-000000000001",
    "connection_count" : 0,
    "delivered"        : False,
    "delivery_path"    : None,
    "notification_id"  : "6a9f2b10-0000-4000-8000-000000000002",
}
# Connected operator, notifications.py:1560-1572 (step 3, "push to FIFO queue").
REPLY_QUEUED = {
    "status"           : "queued",
    "message"          : f"Notification queued for delivery to {OPERATOR}",
    "target_user"      : OPERATOR,
    "target_system_id" : "4d1c3a0e-0000-4000-8000-000000000001",
    "connection_count" : 1,
    "delivered"        : True,
    "delivery_path"    : "queue",
    "notification_id"  : "6a9f2b10-0000-4000-8000-000000000003",
}

OVER_BUDGET = { "personas": { "alpha": { "consumption_pct_of_window": 71.4, "status": "over_budget",
                                         "liveness": "ACTIVE", "tmux_session": None } } }

STUB_TASK_STORE_CLIENT = 'def read_api_key():\n    return "test-key"\n'

# FAKE_CONFIG_MODE picks the notify_target() path: found | lookup | import.
STUB_CONFIG_LOADER = '''import os
if os.environ.get( "FAKE_CONFIG_MODE" ) == "import":
    import tick_test_module_that_is_not_installed   # the VM case: cron's python3 lacked `requests`

def get_api_config( env=None ):
    if os.environ.get( "FAKE_CONFIG_MODE" ) == "lookup":
        raise FileNotFoundError( "~/.lupin/config not found." )
    return { "api_url": "http://x", "api_key_file": "/x", "global_notification_recipient": "%s" }
''' % OPERATOR


class FakeLupin( http.server.BaseHTTPRequestHandler ):
    """Answers /api/dm/send with 201 and /api/notify with the reply the test chose; records both."""
    calls        = []
    notify_reply = REPLY_QUEUED
    dm_code      = 201
    notify_drop  = False      # True: close the connection unanswered, so the tick sees status 0

    def do_POST( self ):
        length = int( self.headers.get( "Content-Length" ) or 0 )
        body   = self.rfile.read( length ).decode() if length else ""
        FakeLupin.calls.append( ( self.path, body ) )
        if self.path.startswith( "/api/dm/send" ):
            code, reply = FakeLupin.dm_code, { "status": "sent", "message_id": "m1" }
        elif self.path.startswith( "/api/notify" ) and FakeLupin.notify_drop:
            self.close_connection = True
            return
        elif self.path.startswith( "/api/notify" ):
            code, reply = 200, FakeLupin.notify_reply
        else:
            code, reply = 404, { "detail": "not found" }
        data = json.dumps( reply ).encode()
        self.send_response( code )
        self.send_header( "Content-Type", "application/json" )
        self.send_header( "Content-Length", str( len( data ) ) )
        self.end_headers()
        self.wfile.write( data )

    def log_message( self, *args ):
        pass


@pytest.fixture
def lupin( tmp_path ):
    """
    A fake Lupin: an HTTP server on 127.0.0.1, a fake LUPIN_ROOT with stub modules, a sensor file.

    Ensures:
        - yields a dict with run( mode, reply ) -> CompletedProcess, the call log, and the state path
        - the server is shut down afterwards
    """
    root = tmp_path / "lupin"
    lib  = root / "src" / "lupin_cli" / "claude_code" / "hooks" / "lib"
    cfg  = root / "src" / "cosa" / "utils"
    lib.mkdir( parents=True )
    cfg.mkdir( parents=True )
    for pkg in ( root / "src" / "lupin_cli", root / "src" / "lupin_cli" / "claude_code",
                 root / "src" / "lupin_cli" / "claude_code" / "hooks", lib,
                 root / "src" / "cosa", cfg ):
        ( pkg / "__init__.py" ).write_text( "" )
    ( lib / "task_store_client.py" ).write_text( STUB_TASK_STORE_CLIENT )
    ( cfg / "config_loader.py" ).write_text( STUB_CONFIG_LOADER )

    sensor = tmp_path / "over.json"
    sensor.write_text( json.dumps( OVER_BUDGET ) )
    state  = tmp_path / "tick-state.json"

    FakeLupin.calls = []
    server = http.server.ThreadingHTTPServer( ( "127.0.0.1", 0 ), FakeLupin )
    thread = threading.Thread( target=server.serve_forever, daemon=True )
    thread.start()

    def run( mode="found", reply=REPLY_QUEUED, pct=71.4, dm_code=201, notify_drop=False,
             status="over_budget", others=None, deliver="1" ):
        FakeLupin.notify_reply = reply
        FakeLupin.notify_drop  = notify_drop
        FakeLupin.dm_code      = dm_code
        payload = json.loads( json.dumps( OVER_BUDGET ) )
        payload[ "personas" ][ "alpha" ][ "consumption_pct_of_window" ] = pct
        payload[ "personas" ][ "alpha" ][ "status" ] = status
        payload[ "personas" ].update( others or {} )
        sensor.write_text( json.dumps( payload ) )
        # No PYTHONPATH, as under cron: a developer's PYTHONPATH carries the real Lupin src/, whose
        # sitecustomize preloads the real `cosa` package and would shadow the stub config_loader.
        env = { k: v for k, v in os.environ.items()
                if k not in ( "LUPIN_DEV_EMAIL", "LUPIN_ENV", "PYTHONPATH" ) }
        env.update( {
            "LUPIN_ROOT"            : str( root ),
            "CONTEXT_TICK_API_BASE" : f"http://127.0.0.1:{server.server_address[ 1 ]}",
            "CONTEXT_PRESSURE_URL"  : f"file://{sensor}",
            "CONTEXT_TICK_STATE"    : str( state ),
            "CONTEXT_TICK_DELIVER"  : deliver,
            "FAKE_CONFIG_MODE"      : mode,
        } )
        return subprocess.run( [ "bash", str( TICK ) ], capture_output=True, text=True, env=env, timeout=120 )

    yield { "run": run, "calls": FakeLupin.calls, "state": state }
    server.shutdown()


def notifies( calls ):
    return [ c for c in calls if c[ 0 ].startswith( "/api/notify" ) ]


def dms( calls ):
    return [ c for c in calls if c[ 0 ].startswith( "/api/dm/send" ) ]


def notify_params( call ):
    from urllib.parse import urlsplit, parse_qs
    return { k: v[ 0 ] for k, v in parse_qs( urlsplit( call[ 0 ] ).query ).items() }


def ledger_row( state ):
    return json.loads( state.read_text() )[ "personas" ].get( "alpha" )


# ── defect 1: "delivered" decides sent-state, not the HTTP 200 ────────────────────────────────────

def test_a_delivered_notify_is_recorded_and_not_resent( lupin ):
    first = lupin[ "run" ]( reply=REPLY_QUEUED )
    assert first.returncode == 0, first.stdout + first.stderr
    row = ledger_row( lupin[ "state" ] )
    assert row[ "notify_last_sent_ts" ] and row[ "notify_sends" ] == 1
    assert len( notifies( lupin[ "calls" ] ) ) == 1 and len( dms( lupin[ "calls" ] ) ) == 1

    second = lupin[ "run" ]( reply=REPLY_QUEUED )
    assert second.returncode == 0, second.stdout + second.stderr
    assert len( notifies( lupin[ "calls" ] ) ) == 1, "a delivered warning was sent again inside the quiet interval"
    assert len( dms( lupin[ "calls" ] ) ) == 1


def test_an_undelivered_notify_writes_no_sent_state_and_is_retried_next_tick( lupin ):
    first = lupin[ "run" ]( reply=REPLY_USER_NOT_AVAILABLE )
    assert first.returncode == 3, first.stdout + first.stderr
    assert "not delivered" in first.stderr
    row = ledger_row( lupin[ "state" ] )
    assert row is not None and row[ "last_sent_ts" ], "the seat DM did arrive, so its sent-state stays"
    assert not row.get( "notify_last_sent_ts" ), "an undelivered notify was recorded as sent"
    assert len( notifies( lupin[ "calls" ] ) ) == 1

    second = lupin[ "run" ]( reply=REPLY_QUEUED )
    assert second.returncode == 0, second.stdout + second.stderr
    assert len( notifies( lupin[ "calls" ] ) ) == 2, "the undelivered notify was not retried"
    assert len( dms( lupin[ "calls" ] ) ) == 1, "the seat was DMed again although its DM had arrived"
    assert ledger_row( lupin[ "state" ] )[ "notify_sends" ] == 1


def test_the_fixture_replies_are_the_shapes_lupin_writes():
    """Guard against the fixtures drifting into hand-written shapes: the keys Lupin's replies carry."""
    keys = { "status", "message", "target_user", "target_system_id", "connection_count",
             "delivered", "delivery_path", "notification_id" }
    assert set( REPLY_USER_NOT_AVAILABLE ) == keys and set( REPLY_QUEUED ) == keys
    assert REPLY_USER_NOT_AVAILABLE[ "delivered" ] is False and REPLY_QUEUED[ "delivered" ] is True


# ── defect 2: notify_target() catches only the expected lookup failures ───────────────────────────

def test_notify_target_found_routes_the_notify_to_the_configured_operator( lupin ):
    result = lupin[ "run" ]( mode="found" )
    assert result.returncode == 0, result.stdout + result.stderr
    ( path, _body ), = notifies( lupin[ "calls" ] )
    assert "target_user=operator%40example.test" in path


def test_notify_target_expected_lookup_failure_is_a_failed_delivery_not_a_crash( lupin ):
    result = lupin[ "run" ]( mode="lookup" )
    assert result.returncode == 3, result.stdout + result.stderr
    assert "no target user" in result.stderr and "FileNotFoundError" in result.stderr
    assert notifies( lupin[ "calls" ] ) == [] and len( dms( lupin[ "calls" ] ) ) == 1


def test_notify_target_import_failure_exits_non_zero_and_names_the_module( lupin ):
    result = lupin[ "run" ]( mode="import" )
    assert result.returncode == 4, result.stdout + result.stderr
    assert "tick_test_module_that_is_not_installed" in result.stderr
    assert "ModuleNotFoundError" in result.stderr
    assert "no target user" not in result.stderr, "an import failure was reported as a missing user"
    assert len( dms( lupin[ "calls" ] ) ) == 1, "the seat DM must still go out"
    assert notifies( lupin[ "calls" ] ) == []


# ── a retried notify does not pile up stored rows in Lupin (Sam's review of 93ed899) ──────────────

def test_a_retried_undelivered_notify_reuses_its_key_and_asks_lupin_not_to_store_it_again( lupin ):
    lupin[ "run" ]( reply=REPLY_USER_NOT_AVAILABLE )
    lupin[ "run" ]( reply=REPLY_USER_NOT_AVAILABLE )
    first, second = [ notify_params( c ) for c in notifies( lupin[ "calls" ] ) ]
    assert first[ "idempotency_key" ] == second[ "idempotency_key" ]
    assert "persist" not in first, "the first attempt must be stored: it is the record"
    assert second[ "persist" ] == "false"


def test_a_delivered_notify_gives_the_next_send_a_fresh_key_that_is_stored( lupin ):
    lupin[ "run" ]( reply=REPLY_QUEUED, pct=71.4 )
    lupin[ "run" ]( reply=REPLY_QUEUED, pct=76.0 )       # a new 5-point band: a real resend
    first, second = [ notify_params( c ) for c in notifies( lupin[ "calls" ] ) ]
    assert first[ "idempotency_key" ] != second[ "idempotency_key" ]
    assert "persist" not in second


def test_a_failed_seat_dm_is_retried_as_a_new_episode_while_a_delivered_notify_is_not( lupin ):
    first = lupin[ "run" ]( reply=REPLY_QUEUED, dm_code=500 )
    assert first.returncode == 3, first.stdout + first.stderr
    second = lupin[ "run" ]( reply=REPLY_QUEUED, dm_code=201 )
    assert second.returncode == 0, second.stdout + second.stderr
    assert "seat DM: new episode" in second.stdout, second.stdout
    assert len( dms( lupin[ "calls" ] ) ) == 2 and len( notifies( lupin[ "calls" ] ) ) == 1


def test_a_notify_that_never_reached_lupin_is_stored_when_retried( lupin ):
    """Status 0 stored nothing in Lupin, so the retry must not ask Lupin to skip storing it."""
    first = lupin[ "run" ]( notify_drop=True )
    assert first.returncode == 3, first.stdout + first.stderr
    assert "HTTP 0" in first.stderr
    lupin[ "run" ]( reply=REPLY_USER_NOT_AVAILABLE )
    lupin[ "run" ]( reply=REPLY_USER_NOT_AVAILABLE )
    _dropped, stored, retried = [ notify_params( c ) for c in notifies( lupin[ "calls" ] ) ]
    assert "persist" not in stored, "a retry of a notify Lupin never received was sent with persist=false"
    assert retried[ "persist" ] == "false", "a retry after a stored, undelivered notify must not store again"


# ── an episode ends when the seat recovers, even on a tick with nobody over budget (row f0f8d3de) ──

RECOVERED    = { "pct": 5.5,  "status": "within_budget" }
NULL_READING = { "pct": None, "status": "unknown" }
BRAVO_OVER   = { "bravo": { "consumption_pct_of_window": 66.0, "status": "over_budget",
                            "liveness": "ACTIVE", "tmux_session": None } }


def test_a_seat_that_recovers_on_an_all_clear_tick_is_warned_again_when_it_crosses_again( lupin ):
    lupin[ "run" ]()
    clear = lupin[ "run" ]( **RECOVERED )
    assert clear.returncode == 0 and "all within budget" in clear.stdout, clear.stdout + clear.stderr
    assert ledger_row( lupin[ "state" ] ) is None, "the recovered seat's episode did not end"

    again = lupin[ "run" ]()          # same band, well inside the 60-minute quiet interval
    assert again.returncode == 0, again.stdout + again.stderr
    assert len( dms( lupin[ "calls" ] ) ) == 2, "no second seat warning: " + again.stdout
    assert len( notifies( lupin[ "calls" ] ) ) == 2, "no second operator notify: " + again.stdout


@pytest.mark.parametrize( "others", [ None, BRAVO_OVER ], ids=[ "nobody-over", "another-seat-over" ] )
def test_a_null_reading_does_not_end_the_episode( lupin, others ):
    lupin[ "run" ]()
    before = ledger_row( lupin[ "state" ] )
    lupin[ "run" ]( others=others, **NULL_READING )
    assert ledger_row( lupin[ "state" ] ) == before, "a null reading was treated as a recovery"

    sent = len( dms( lupin[ "calls" ] ) )
    lupin[ "run" ]()
    assert len( dms( lupin[ "calls" ] ) ) == sent, "the seat was warned again inside the same episode"


def test_a_print_only_tick_leaves_the_ledger_alone( lupin ):
    lupin[ "run" ]()
    before = lupin[ "state" ].read_text()
    lupin[ "run" ]( deliver="0", **RECOVERED )
    assert lupin[ "state" ].read_text() == before
