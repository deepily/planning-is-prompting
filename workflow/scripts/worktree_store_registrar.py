#!/usr/bin/env python3
"""
Write the store row a worktree creation guard would need, over an authed call.

    A guard that cannot write the row cannot demand one. This is the half that writes it.

The rule is allow-but-register. An out-of-sandbox worktree is allowed, and a row naming its
owner and TTL lets the janitor find it. The creation guard does not import this module; it
registers to worktree_registry.py.

It fails loud, unlike the guard, which fails open so a broken classifier is no outage. Every
failure raises `RegistrationError` and nothing degrades to a falsy return. The rule is
"allow on success, else deny", and a quiet failure would manufacture the orphan while
reporting success. The caller must catch it and turn it into a readable denial, or the
harness shows a traceback.

Authentication, preferred first:

    1. X-API-Key, read from $LUPIN_ROOT/src/conf/keys/notification-api-claude-code-dev.
    2. only when no key is readable, a JWT login with LUPIN_TEST_INTERACTIVE_MOCK_JOBS_EMAIL
       and _PASSWORD, via POST {LUPIN_API_URL:-http://localhost:7999}/auth/login, sent as a
       Bearer token from tokens.access_token. The `mock_token_*` path is not used.

Those test-harness variable names are the live service's login identity: docker-compose.yml
requires them. Renaming them is a lupin change, not a tidy-up here.

The account's low privilege is right: a hook that mints janitorial rows must not be able to
approve them. The answer to "the row lands `not_approved`" is never more privilege.

The client is reimplemented in stdlib lines rather than imported from lupin, because this
runs where lupin is not installed. No credential value leaves this module in an exception,
repr or log line; `_scrub` enforces it and tests cover every failure path.

`status` is omitted by default, so the row lands `not_approved`, which `task_query` hides
unless a status filter is given. The store picks the default at call time, so turning the
holding area off needs no edit here. Minting P0 to clear the create door is not the default.
"""
# History and reasoning.
# Rick's 2026-07-15 ruling set the guard's scope to allow-but-register. This module shipped inert: the
# guard stayed LOG_ONLY, did not import it, and flipping mode was a separate Rick-gated act with the hook
# install. test_worktree_store_registrar.py asserts the inertness, so wiring it in makes a test say so.
# A guard that sometimes registers is one nobody can reason about. Rick later chose a separate registry
# file (2026-09-23, see worktree_registry.py) and the guard now runs in ENFORCE with that.
#
# Auth: the pattern Rick authorized 2026-07-15, store item fc83b711. Canonical: lupin
# src/tests/AUTH-TESTING-GUIDE.md. The names (raised by María, 2026-09-22; searched repo-wide across lupin,
# all file types): of every LUPIN_*EMAIL|PASSWORD|ACCOUNT|USER spelling, this pair is the only one both
# documented for /auth/login and used (377 + 273 occurrences). docker-compose.yml injects it with
# `:?must be set in shell env`, so the container will not start without it. LUPIN_OWNER_EMAIL/_PASSWORD
# occur only in two May-2026 design documents as an option not adopted. LUPIN_DEV_EMAIL is a TTS
# recipient ("notify target-user" in src/scripts/lupin-vm.sh), not a login. María caught that the LUPIN_
# anchor was itself a blindness: unanchored, OPERATOR_EMAIL (96), APPROVER_EMAIL (22), ADMIN_EMAIL (14),
# RICK_EMAIL (11) and OWNER_EMAIL (9) appear, all identity or allowlist constants without a usable
# password. The only non-LUPIN_ pair with both halves is ADMIN_EMAIL/ADMIN_PASSWORD in
# src/tests/test_admin_snapshots_endpoints.sh, a test script whose email derives from LUPIN_DEV_EMAIL.
# So there is no non-test login identity in lupin. If one is minted it is the better fallback, and that is
# Rick's call, carried on the row.
#
# The privilege argument once cited evidence that does not exist (María, 2026-09-22; lupin row b504f50c).
# Comments in src/scripts/create_admin_test_account.py:5-8 and
# src/tests/lupin_smoke/test_queue_filtering_smoke.py:15-18 say promoting the shared account would gut
# test_regular_user_wildcard_blocked and test_regular_user_other_user_blocked. It would not: at :206 and
# :219 each registers its own throwaway user with create_user( "smoke_wildcard@test.com" ). A comment was
# quoted as a primary source when the test is one, and the second copy of the same sentence looked like
# confirmation. The principle stands on its own reasoning; the stale comments are lupin's to fix.
#
# Transport (María, 2026-09-22): /api/tasks accepts X-API-Key or Bearer (require_api_key_or_jwt,
# routers/tasks.py:907). The API key is one round trip with no credentials in the hook's environment, as the
# PreToolUse lane already does (task_store_client.py:81, :104). Importing task_store_client would make a
# global hook fail to load wherever lupin is absent, taking the user's tool call down; CLAUDE.md requires
# workflow/ to stay portable. Neither mechanism clears the create door: caller_is_operator is False for an
# API-key caller (task_priority_firewall.py:129), and the JWT is a test account. The choice is about cost,
# not privilege.
#
# The create door (Rick, 2026-09-08, landed 09-11, row 2d786391): a create may name a live status only for
# a P0 or from the operator's validated login (refusal_for_live_mint in lupin task_approval_settings.py);
# default_mint_status() (line 947) is read at call time. The guard's header once promised "a visible
# non-terminal store row": non-terminal holds and visible only conditionally. `status` is a parameter so
# whoever gets a ruling changes one call site. Minting P0 would launder a janitorial row onto the P0 board.
#
# Stdlib only: a PreToolUse hook that imports `requests` dies on a machine without it.

import datetime
import hashlib
import json
import os
import urllib.error
import urllib.request

# The auth surface. NAMES only — these are public, printed in lupin's own AUTH-TESTING-GUIDE.md.
# The VALUES are read from the environment at call time and never stored, logged or raised.
EMAIL_ENV_VAR    = "LUPIN_TEST_INTERACTIVE_MOCK_JOBS_EMAIL"
PASSWORD_ENV_VAR = "LUPIN_TEST_INTERACTIVE_MOCK_JOBS_PASSWORD"
API_URL_ENV_VAR  = "LUPIN_API_URL"

# The PREFERRED mechanism. The PATH is copied from lupin's hook-lane client
# (task_store_client.py:32); the CODE is not imported, for the portability reason in the module
# docstring. If that file ever moves, this constant is the one place to follow it — and the
# fallback below is what keeps a moved key from being an outage rather than a slower path.
LUPIN_ROOT_ENV_VAR = "LUPIN_ROOT"
KEY_FILE_RELATIVE  = os.path.join( "src", "conf", "keys", "notification-api-claude-code-dev" )

DEFAULT_API_URL = "http://localhost:7999"

# A PreToolUse hook sits in front of a human waiting on a tool call, so the budget is small and
# BOUNDED — an unbounded write would convert a slow store into a hung session. This is larger
# than the hook lane's 1.0s owed-query budget because a write is not a glance, and because this
# path pays TWO round-trips (login, then create).
DEFAULT_TIMEOUT_SECONDS = 5.0
TIMEOUT_ENV_VAR         = "WORKTREE_REGISTRAR_TIMEOUT_SECONDS"

# The TTL after which the janitor may consider the registered worktree stale. 48 hours is NOT
# invented here: it is the default `worktree_hygiene_report.py` already applies (--stale-hours,
# line 129), and a registrar that stamped a different number would give the fleet two answers to
# one question. If this needs to change, change it THERE first.
DEFAULT_TTL_HOURS = 48

# The zones that get a row. Rick ruled 2026-09-19 (ask_multiple_choice, clean keypress) that
# `unknown` is handled IDENTICALLY to `out` — and `unknown` is the MAJORITY case, 61 of 121
# in-window census lines, larger than `in`. So this is the hot path, not an edge case, and the
# two names sit in one tuple rather than in an `out`-plus-a-special-case shape that would invite
# someone to treat the majority as an exception.
REGISTERED_ZONES = ( "out", "unknown" )

# The zones that get NO row: `in` is the sanctioned sandbox the reaper already covers, `scratch`
# dies with the session. Held separately rather than inferred as "not registered", so an
# UNRECOGNISED zone hits neither tuple and RAISES instead of silently taking one side — the same
# posture as the guard's own `enforce_action`, which raises UnruledZoneError rather than default.
UNREGISTERED_ZONES = ( "in", "scratch" )

ITEM_CLASS = "task"

# Marker lines in the row body. MACHINE-GREPPABLE ON PURPOSE: the janitor's job is to match a
# directory on disk against a registration row, and a row whose path is only prose is a row it
# has to parse English out of. Prefixes are fixed strings so a grep is exact.
BODY_PATH_PREFIX   = "worktree-path: "
BODY_EXPIRY_PREFIX = "worktree-ttl-expires: "
BODY_ZONE_PREFIX   = "worktree-zone: "


class RegistrationError( Exception ):
    """
    Base for every failure of this module.

    Catch it to convert a failed registration into a denial. The subclasses let a caller tell
    "never configured" from "the store said no" without parsing a message.
    """


class CredentialsUnavailable( RegistrationError ):
    """The credential environment variables are unset or blank. Names the vars, never a value."""


class AuthFailed( RegistrationError ):
    """The login round-trip did not yield a usable access token."""


class StoreWriteFailed( RegistrationError ):
    """The row could not be written: the orphan-making failure, which must never be quiet."""


class UnknownZoneError( RegistrationError ):
    """A zone string belonging to neither the registered nor the unregistered tuple."""


class TransportError( RegistrationError ):
    """The request never reached a verdict: refused, timed out, DNS, unreadable response."""


def _scrub( text, environ=None, extra=() ):
    """
    Replace any credential value in `text` with a redaction marker.

    Requires:
        - text is a string
        - environ is a Mapping or None (None means os.environ)
        - extra is an iterable of other secrets to redact, such as the API key, which lives in
          a file and cannot be found in the environment

    Ensures:
        - returns text with every non-blank credential value replaced by "<redacted>"
        - returns text unchanged when none occurs
        - never raises, even with an unreadable environment or absent values

    It is a backstop: no code path should put a secret in a message. A server echoing the
    submitted body in a 422 detail is the message nobody wrote. A blank value is skipped,
    since replacing the empty string would redact every character.
    """
    if environ is None: environ = os.environ
    out     = str( text )
    secrets = [ environ.get( var ) or "" for var in ( PASSWORD_ENV_VAR, EMAIL_ENV_VAR ) ]
    secrets.extend( str( value or "" ) for value in extra )
    for value in secrets:
        if value.strip(): out = out.replace( value, "<redacted>" )
    return out


def api_base_url( environ=None ):
    """
    The store's base URL.

    Requires:
        - environ is a Mapping or None (None -> os.environ)
    Ensures:
        - returns the LUPIN_API_URL value with any trailing slash stripped, when it is non-blank
        - returns DEFAULT_API_URL when the var is unset or blank
    """
    if environ is None: environ = os.environ
    raw = ( environ.get( API_URL_ENV_VAR ) or "" ).strip()
    return raw.rstrip( "/" ) if raw else DEFAULT_API_URL


def timeout_seconds( environ=None ):
    """
    The per-request timeout budget.

    Requires:
        - environ is a Mapping or None (None -> os.environ)
    Ensures:
        - returns the positive float named by TIMEOUT_ENV_VAR when it parses to one
        - returns DEFAULT_TIMEOUT_SECONDS for an unset, blank, unparseable or non-positive value
          — a hook whose timeout is "" or "0" must not become a hook with no timeout at all
    """
    if environ is None: environ = os.environ
    raw = ( environ.get( TIMEOUT_ENV_VAR ) or "" ).strip()
    if not raw: return DEFAULT_TIMEOUT_SECONDS
    try:
        parsed = float( raw )
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
    return parsed if parsed > 0 else DEFAULT_TIMEOUT_SECONDS


def needs_registration( zone ):
    """
    Whether a creation in `zone` must be registered before it is allowed.

    Requires:
        - zone is a string
    Ensures:
        - returns True for every zone in REGISTERED_ZONES ("out", "unknown")
        - returns False for every zone in UNREGISTERED_ZONES ("in", "scratch")
    Raises:
        - UnknownZoneError for any other string — an unrecognised zone is not quietly read as
          "no row needed". That direction is the orphan-making one, and it is exactly how a new
          zone added to the guard would silently switch enforcement off for its own traffic
    """
    if zone in REGISTERED_ZONES:   return True
    if zone in UNREGISTERED_ZONES: return False
    raise UnknownZoneError(
        f"zone {zone!r} is in neither REGISTERED_ZONES {REGISTERED_ZONES} nor "
        f"UNREGISTERED_ZONES {UNREGISTERED_ZONES} — rule it before relying on this answer"
    )


def read_credentials( environ=None ):
    """
    Read the login credentials from the environment.

    Requires:
        - environ is a Mapping or None (None -> os.environ)
    Ensures:
        - returns ( email, password ) as stripped strings when both are present and non-blank
    Raises:
        - CredentialsUnavailable naming the missing var(s) by name — never by value, and never
          with a partial/masked value, which is a credential disclosed at lower resolution
    """
    if environ is None: environ = os.environ
    email    = ( environ.get( EMAIL_ENV_VAR ) or "" ).strip()
    password = ( environ.get( PASSWORD_ENV_VAR ) or "" ).strip()

    missing = [ name for name, value in ( ( EMAIL_ENV_VAR, email ), ( PASSWORD_ENV_VAR, password ) ) if not value ]
    if missing:
        raise CredentialsUnavailable(
            "cannot register the worktree: no store credentials in the environment. "
            f"Unset or blank: {', '.join( missing )}."
        )
    return email, password


def api_key_path( environ=None ):
    """
    Where the hook-writer API key lives, or None when LUPIN_ROOT is unset.

    Requires:
        - environ is a Mapping or None (None -> os.environ)
    Ensures:
        - returns the absolute key-file path when LUPIN_ROOT is set and non-blank
        - returns None otherwise — which is a normal state, not an error: a consuming repo with
          no lupin checkout has no key, and that is exactly when the JWT fallback earns its keep
    """
    if environ is None: environ = os.environ
    lupin_root = ( environ.get( LUPIN_ROOT_ENV_VAR ) or "" ).strip()
    if not lupin_root: return None
    return os.path.join( lupin_root, KEY_FILE_RELATIVE )


def read_api_key( environ=None ):
    """
    Read the hook-writer API key, or return "" when it is not available.

    Requires:
        - environ is a Mapping or None (None -> os.environ)
    Ensures:
        - returns the stripped key when the file exists and is readable and non-blank
        - returns "" when LUPIN_ROOT is unset, the file is missing, unreadable, or blank
        - never raises, and never puts the key or the path into an exception

    DEGRADE-SAFE here and only here. This is the one function in the module that answers a
    failure with "" instead of an exception, because an absent key is not a failure — it is the
    signal to try the other mechanism. The fail-loud contract applies to the registration, and
    `auth_headers` below is where an absence of both mechanisms becomes loud again. Returning ""
    from here and raising from there keeps "no key" and "no way in at all" as different answers.
    """
    path = api_key_path( environ )
    if path is None: return ""
    try:
        with open( path, encoding="utf-8" ) as handle:
            return handle.read().strip()
    except OSError:
        return ""


def auth_headers( environ=None, post=None ):
    """
    Resolve the auth header for a store write, preferring the API key.

    Requires:
        - environ is a Mapping or None (None -> os.environ)
        - post is a callable with post_json's signature, used only by the JWT fallback
    Ensures:
        - returns ( headers, mechanism, secret ) where mechanism is "api_key" or "jwt"
        - prefers "api_key" whenever a key is readable, costing zero extra round-trips
        - falls back to "jwt" only when no key is readable, costing one login round-trip
        - `secret` is the credential placed in the header, returned so the caller can scrub it
          out of any message it builds — never logged here
    Raises:
        - CredentialsUnavailable when neither mechanism is available, naming both remedies.
          This is the loud half of read_api_key's quiet ""
        - AuthFailed / TransportError from the JWT leg, unmodified
    """
    if environ is None: environ = os.environ

    key = read_api_key( environ )
    if key:
        return { "X-API-Key": key }, "api_key", key

    try:
        token = login( environ, post if post is not None else post_json )
    except CredentialsUnavailable:
        # NEITHER door opened. Raised as one message naming BOTH, because a caller told only
        # "no email set" would go hunting for credentials when dropping a key file is the
        # cheaper fix — and vice versa.
        located = api_key_path( environ )
        raise CredentialsUnavailable(
            "cannot register the worktree: no store credentials available by either mechanism. "
            f"Preferred — an API key at {LUPIN_ROOT_ENV_VAR}/{KEY_FILE_RELATIVE}"
            + ( f", looked for at {located}" if located else f" ({LUPIN_ROOT_ENV_VAR} is unset)" )
            + f". Fallback — {EMAIL_ENV_VAR} and {PASSWORD_ENV_VAR} in the environment."
        )
    return { "Authorization": f"Bearer {token}" }, "jwt", token


def post_json( url, payload, headers=None, timeout=None ):
    """
    Issue one JSON POST and return ( status_code, body_dict ). The transport seam.

    Requires:
        - url is a full http(s) URL
        - payload is a JSON-serializable dict
        - headers is a dict of extra headers or None
        - timeout is a positive float or None (None -> timeout_seconds())
    Ensures:
        - returns ( status, parsed_dict ) for any response carrying a JSON object body,
          including a 4xx/5xx — a received refusal is a verdict, and the caller decides what it
          means. Only never-reaching-a-verdict is an exception here
    Raises:
        - TransportError for a refused/timed-out/DNS-failed request, and for a response whose
          body is not a JSON object — an unparseable body is not a verdict either, and returning
          ( 200, {} ) for one would let a caller read success out of noise

    This is a module-level function rather than an inlined urlopen so tests can substitute it
    whole. Every test in the suite uses that seam: a unit test that reaches a live server is a
    test that passes for reasons it does not control.
    """
    if timeout is None: timeout = timeout_seconds()
    all_headers = { "Content-Type": "application/json" }
    if headers: all_headers.update( headers )

    data    = json.dumps( payload ).encode( "utf-8" )
    request = urllib.request.Request( url, data=data, headers=all_headers, method="POST" )

    try:
        with urllib.request.urlopen( request, timeout=timeout ) as response:
            status = response.status
            raw    = response.read().decode( "utf-8" )
    except urllib.error.HTTPError as error:
        # A SERVER VERDICT, not a transport loss — 401/403/422 all arrive here and all of them
        # are answers the caller needs to see, with the server's own detail intact.
        status = error.code
        try:
            raw = error.read().decode( "utf-8" )
        except Exception:
            raise TransportError( _scrub( f"POST {url} failed with HTTP {status} and an unreadable body" ) )
    except Exception as error:
        raise TransportError( _scrub( f"POST {url} never reached the store: {type( error ).__name__}: {error}" ) )

    try:
        parsed = json.loads( raw )
    except json.JSONDecodeError:
        raise TransportError( _scrub( f"POST {url} returned HTTP {status} with a non-JSON body: {raw[ :200 ]!r}" ) )
    if not isinstance( parsed, dict ):
        raise TransportError( _scrub( f"POST {url} returned HTTP {status} with a non-object body: {parsed!r}" ) )
    return status, parsed


def login( environ=None, post=post_json ):
    """
    Exchange the environment's credentials for a JWT access token.

    Requires:
        - environ is a Mapping or None (None -> os.environ)
        - post is a callable with post_json's signature and contract
    Ensures:
        - returns the non-blank `tokens.access_token` string from a 200 response
    Raises:
        - CredentialsUnavailable when the environment carries no credentials
        - AuthFailed for a non-200, for a 200 whose body has no tokens.access_token, and for a
          200 whose token is present but blank. All three messages are scrubbed
        - TransportError, unmodified from `post`, when the request reached no verdict

    the returned token is A credential. It is returned, never logged, and never placed in an
    exception message — including the "no token in the body" message below, which quotes the
    body's keys and not its values precisely because the body of a successful login is the one
    place a token is guaranteed to be sitting.
    """
    if environ is None: environ = os.environ
    email, password = read_credentials( environ )

    url = f"{api_base_url( environ )}/auth/login"
    status, body = post( url, { "email": email, "password": password }, None, timeout_seconds( environ ) )

    if status != 200:
        detail = body.get( "detail" )
        raise AuthFailed( _scrub(
            f"store login returned HTTP {status}"
            + ( f": {detail}" if detail else "" )
            + f". Check {EMAIL_ENV_VAR} / {PASSWORD_ENV_VAR} against {url}.",
            environ
        ) )

    tokens = body.get( "tokens" )
    token  = tokens.get( "access_token" ) if isinstance( tokens, dict ) else None
    if not isinstance( token, str ) or not token.strip():
        raise AuthFailed( _scrub(
            f"store login returned HTTP 200 with no usable tokens.access_token. "
            f"Top-level keys present: {sorted( body.keys() )}.",
            environ
        ) )
    return token.strip()


def correlation_key_for( target_path ):
    """
    The stable per-worktree correlation key.

    Requires:
        - target_path is a path string
    Ensures:
        - returns "worktree:<16 lowercase hex>" — the same key for the same absolute path, a
          different key for a different one
        - the result is 25 characters, comfortably inside the store's 255-char column, for a
          path of any length

    Why A hash and not the path itself: the column caps at 255 and worktree paths are nested and
    long, so the readable form would need truncating — and two long sibling paths sharing a
    prefix would truncate to the same key, silently merging two worktrees into one registration.
    A hash is bounded and collision-free at this scale. The readable path is not lost: it goes in
    the body, under BODY_PATH_PREFIX, where a grep finds it.
    """
    absolute = os.path.abspath( str( target_path ) )
    return "worktree:" + hashlib.sha256( absolute.encode( "utf-8" ) ).hexdigest()[ :16 ]


def registration_body( target_path, cwd, zone, ttl_hours=DEFAULT_TTL_HOURS, now=None ):
    """
    The row body: what the janitor reads to match a directory against its registration.

    Requires:
        - target_path is a path string
        - cwd is the creating session's working directory string
        - zone is a string
        - ttl_hours is a positive number
        - now is a timezone-aware datetime or None (None -> datetime.now(timezone.utc))
    Ensures:
        - returns a string whose first three lines are the BODY_PATH_PREFIX, BODY_ZONE_PREFIX
          and BODY_EXPIRY_PREFIX markers, in that order, each with a value on the same line
        - the path is recorded absolute, so a row minted from one cwd is matchable from another
        - the expiry is ISO-8601 UTC, `now` + ttl_hours
    """
    if now is None: now = datetime.datetime.now( datetime.timezone.utc )
    expires = now + datetime.timedelta( hours=ttl_hours )
    return "\n".join( [
        BODY_PATH_PREFIX   + os.path.abspath( str( target_path ) ),
        BODY_ZONE_PREFIX   + str( zone ),
        BODY_EXPIRY_PREFIX + expires.isoformat(),
        "",
        f"Auto-registered by worktree_creation_guard.py: a worktree was created in zone "
        f"{zone!r}, outside the sanctioned .claude/worktrees sandbox, from cwd {cwd}. "
        f"Rick's ALLOW-BUT-REGISTER ruling of 2026-07-15 allows the creation and requires this "
        f"row, so the directory is visible to the janitor rather than accumulating as a silent "
        f"orphan. TTL {ttl_hours}h matches worktree_hygiene_report.py's --stale-hours default.",
    ] )


def registration_payload( target_path, cwd, zone, owner_persona, created_by, project,
                          ttl_hours=DEFAULT_TTL_HOURS, status=None, priority="P5", now=None ):
    """
    Build the TaskCreateIn-shaped create body for one worktree registration.

    Requires:
        - target_path, cwd, zone, owner_persona, created_by, project are non-blank strings
        - ttl_hours is a positive number
        - status is a status string, or None to omit the key entirely
        - now is a timezone-aware datetime or None
    Ensures:
        - returns a dict carrying only keys declared by lupin's TaskCreateIn — that model sets
          `extra="forbid"`, so one undeclared key 422s the whole create
        - the `status` key is absent when status is None. Absent and present-as-None are not the
          same wire shape: the router reads pydantic's `model_fields_set` to tell an omitted
          status from an explicit "queued", and that distinction is the entire create door
        - owner and TTL are both recoverable from the result: owner from `owner_persona`, TTL
          from the BODY_EXPIRY_PREFIX line
    Raises:
        - ValueError naming the first blank required field, rather than letting the store answer
          a 422 that a hook would surface as an opaque denial
    """
    required = {
        "target_path"   : target_path,
        "cwd"           : cwd,
        "zone"          : zone,
        "owner_persona" : owner_persona,
        "created_by"    : created_by,
        "project"       : project,
    }
    for name, value in required.items():
        if not str( value or "" ).strip():
            raise ValueError( f"registration_payload: {name} is required and was blank" )
    if ttl_hours <= 0:
        raise ValueError( f"registration_payload: ttl_hours must be positive, got {ttl_hours!r}" )

    payload = {
        "item_class"      : ITEM_CLASS,
        "title"           : f"[worktree] out-of-lane worktree registered: {os.path.abspath( str( target_path ) )}",
        "project"         : project,
        "created_by"      : created_by,
        "owner_persona"   : owner_persona,
        "priority"        : priority,
        "correlation_key" : correlation_key_for( target_path ),
        "body"            : registration_body( target_path, cwd, zone, ttl_hours, now ),
    }
    # OMISSION IS THE DEFAULT AND IT IS LOAD-BEARING — see the create-door note in the module
    # docstring. Setting this key at all is what makes the store ask whether the caller is
    # allowed to put a row straight onto the live board.
    if status is not None:
        payload[ "status" ] = status
    return payload


def register_worktree( target_path, cwd, zone, owner_persona, created_by, project,
                       ttl_hours=DEFAULT_TTL_HOURS, status=None, priority="P5",
                       environ=None, post=post_json, now=None ):
    """
    Mint the owner+TTL store row for one out-of-lane worktree creation. Fails loud.

    Requires:
        - zone is a registered zone ("out" or "unknown"); see needs_registration
        - the remaining arguments satisfy registration_payload's contract
        - post is a callable with post_json's signature
    Ensures:
        - returns the new row's id string on a 200/201
        - the row carries the owner, the absolute path and the TTL expiry, and is non-terminal
    Raises:
        - UnknownZoneError for an unruled zone, and ValueError when asked to register a zone
          that is ruled not to need a row — registering an `in` worktree is a caller bug, and
          answering it with a silent no-op would hide that bug behind a success
        - CredentialsUnavailable when neither auth mechanism is available; AuthFailed /
          TransportError from the JWT fallback leg when it is the one that runs
        - StoreWriteFailed for any non-2xx create, and for a 2xx whose body carries no id
        - never returns None, "" or any falsy value on failure. That is the contract the
          caller's "allow on success, else deny" branch rests on: there is no third outcome to
          forget to handle
    """
    if environ is None: environ = os.environ

    if not needs_registration( zone ):
        raise ValueError(
            f"register_worktree called for zone {zone!r}, which is ruled to need no row "
            f"({UNREGISTERED_ZONES}). Gate the call on needs_registration( zone )."
        )

    headers, mechanism, secret = auth_headers( environ, post )
    url     = f"{api_base_url( environ )}/api/tasks"
    payload = registration_payload( target_path, cwd, zone, owner_persona, created_by, project,
                                    ttl_hours, status, priority, now )

    status_code, body = post( url, payload, headers, timeout_seconds( environ ) )

    if status_code not in ( 200, 201 ):
        detail = body.get( "detail" )
        raise StoreWriteFailed( _scrub(
            f"the worktree registration row was REFUSED: POST {url} returned HTTP {status_code}"
            + ( f" — {detail}" if detail else "" )
            + f". The worktree at {os.path.abspath( str( target_path ) )} is NOT registered "
            + f"(auth mechanism: {mechanism}).",
            environ, ( secret, )
        ) )

    row_id = body.get( "id" )
    if not isinstance( row_id, str ) or not row_id.strip():
        # A 2xx WITHOUT AN ID IS THE WORST OUTCOME TO GET WRONG: it looks like success to
        # anything checking the status code, and produces no row anyone can find. Treated as a
        # write failure, not as a success with a missing field.
        raise StoreWriteFailed( _scrub(
            f"POST {url} returned HTTP {status_code} but no row id — the registration cannot be "
            f"cited and must be treated as unwritten. Top-level keys present: {sorted( body.keys() )}.",
            environ, ( secret, )
        ) )
    return row_id.strip()
