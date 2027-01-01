#!/usr/bin/env python3
"""
Catch a git worktree at the moment it is created, and register it if it is out of lane.

    An invisible directory is an orphan nobody can see. A registered row is one the janitor can.

It is the prevention layer. `worktree_orphan_scan.py` is the filesystem detection layer,
and `worktree_reaper.py` is the in-sandbox reap loop.

Rule: allow, but register. An in-sandbox worktree is allowed freely. An out-of-sandbox one is
registered with owner and TTL and allowed; it is blocked only if the registration cannot be
written. Mode is enforce.

Detection is reliable for:
  - Bash: a `git worktree add …` anywhere in the command, including `git -C <dir> …`,
    `&&` or `;` chains, and `-b <branch>` forms.
  - Task: a subagent spawned with `isolation: "worktree"`.
Anything else is not a worktree creation: allowed, not logged.

Zone resolution (in or out of the sandbox) is weaker. Both git `-C` and a shell `cd <dir> &&`
prefix change the base a relative target resolves against, and both are handled. When the
base cannot be read from the text, the zone is `unknown`, never a guess. Examples are
`cd $VAR`, `cd ~x`, a glob, a bare `cd`, `cd -`, several `cd`s and an unparseable command. An absolute target is
immune to both and is resolved confidently.

Protocol, as in memento_record_guard.py: read the tool call as JSON on stdin. Exit 2 blocks
and feeds stderr to the agent; exit 0 allows.

It fails open: malformed input, an unparseable command, a missing field or any exception
exits 0, with a best-effort no-op on the log. The filesystem janitor
(worktree_orphan_scan.py) is the backstop the system rests on for what slips past.
"""
# Why `unknown` rather than a best guess: a wrong zone poisons the census invisibly. A false "in"
# is the orphan this guard exists to catch, labelled as sanctioned. `unknown` can be grepped. Both
# chdir channels were each proven, 2026-07-18, to yield confident wrong answers.
#
# The sibling lane that had no guard produced 5.7 GB of git-dead orphans (design section 2).
#
# Ruling on record (Rick, 2026-07-15, /plan-decide 5/7): scope is allow-but-register. Hard deny
# was rejected: it would break the documented sibling-sandbox pattern, and 7 of 31 orphans were
# legitimate work.
#
# Status 2026-09-23: mode = enforce. Both gates below closed: the hook is installed in
# ~/.claude/settings.json (Rick, 09-14), and registration goes to worktree_registry.py, a
# separate registry file Rick chose over a task-store row (09-23).
#
# History, kept to explain why the guard waited. It shipped inert (mode = LOG_ONLY) and
# uninstalled behind two gates, both Rick's: (1) register-or-fail needed the authed store-write
# wrapper (auth pattern on store item fc83b711), so until then it must not attempt a store write;
# (2) the settings.json hook install touches every worker's global config and rode with the memento
# hook install 9e429875. A guard installed before its sanctioned alternative exists is the "guard
# someone will trust" anti-pattern (memento_record_guard.py, the matcher warning).
#
# Why log-only was the honest inert mode: hard deny contradicted the ruling, and a warn-and-allow
# on stderr is invisible here, because PreToolUse returns stderr to the agent only on exit 2.
# The audit log was the census of out-of-sandbox creations and the proof the detector fired.

import json
import os
import re
import shlex
import sys
import time

# ENFORCE since 2026-09-23 (row 14761ef1). Rick's rulings: allow-but-register (07-15), put it
# into service (09-14), register `unknown` like `out` (09-19), and register into a SEPARATE
# REGISTRY rather than a task row (09-23, worktree_registry.py). Enforcing means: `in` and
# `scratch` are allowed untouched; `out` and `unknown` are registered and allowed; a creation is
# blocked ONLY when its registration cannot be written. Set "LOG_ONLY" to go back to census-only.
MODE = "ENFORCE"

# Where the inert census lands. Under the user's ~/.claude so it survives repo `git clean` and is
# not per-repo-scattered; overridable for tests via the env var.
AUDIT_LOG = os.environ.get(
    "WORKTREE_CREATION_AUDIT_LOG",
    os.path.join( os.path.expanduser( "~" ), ".claude", "worktree-creation-audit.log" )
)

# The sanctioned sandbox lane (design §2b): a worktree UNDER <project_root>/.claude/worktrees is
# the in-sandbox case the reaper already covers — allowed freely, never registered, never logged.
SANDBOX_SUBPATH = os.path.join( ".claude", "worktrees" )

# Tools that can create a worktree. "Agent" is listed alongside "Task" because the spawn surface
# has carried both names across harness revisions; covering a name that is absent costs nothing,
# and missing one that appears later costs an orphan (the memento MUTATING_TOOLS lesson).
CREATION_TOOLS = { "Bash", "Task", "Agent" }

# The census zones, closed. `scratch` (row bd41d2fa, 2026-09-18) is carved out of `out`, never
# out of `in` or `unknown`: see zone_for.
ZONES = ( "in", "out", "unknown", "scratch" )

# The session scratchpads live under <SCRATCH_PARENT>/claude-<uid>. The parent is a module
# constant so tests can point it at a tmp dir; the uid is ALWAYS read from os.getuid(), never
# written as a literal — `1001` is one host's answer, not the rule.
SCRATCH_PARENT = "/tmp"

# The full 8-4-4-4-12 lowercase form. A path segment qualifies only if it matches this whole.
SESSION_UUID_RE = re.compile( r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}" )


def project_root_for( start_dir ):
    """
    Return the project root that owns `start_dir`: its nearest ancestor holding a `.git`.

    Requires:
        - start_dir is an absolute path string

    Ensures:
        - returns the nearest ancestor with a `.git` entry (file or dir)
        - returns start_dir itself if none: guessing higher would count more paths as
          in-sandbox, which is the fail-open direction
    """
    cur = start_dir
    while True:
        marker = os.path.join( cur, ".git" )
        if os.path.isdir( marker ):
            return cur
        if os.path.isfile( marker ):
            # A linked worktree carries a `.git` FILE pointing into the main repo's
            # `.git/worktrees/<name>`. Its lane is the MAIN repo's, not a nested one of its own
            # (census 2026-09-15: a sibling created from inside a worktree read "out").
            return main_root_of_linked_worktree( marker ) or cur
        parent = os.path.dirname( cur )
        if parent == cur:
            return start_dir
        cur = parent


def main_root_of_linked_worktree( git_file ):
    """
    Return the main repository root behind a linked worktree's `.git` file.

    Requires:
        - git_file is a path to a `.git` file, not a directory

    Ensures:
        - returns the main root when the file reads `gitdir: <main>/.git/worktrees/<name>`,
          absolute or relative to the file's directory
        - returns None for any other shape (a submodule's `.git/modules/…`, an unreadable
          or malformed file), so the caller keeps its conservative answer
    """
    try:
        with open( git_file, encoding="utf-8" ) as fh:
            first = fh.readline().strip()
    except OSError:
        return None
    if not first.startswith( "gitdir:" ):
        return None
    gitdir = first[ len( "gitdir:" ): ].strip()
    gitdir = os.path.normpath( os.path.join( os.path.dirname( git_file ), gitdir ) )
    marker = os.sep + os.path.join( ".git", "worktrees" ) + os.sep
    if marker not in gitdir + os.sep:
        return None
    return ( gitdir + os.sep ).split( marker )[ 0 ]


def worktree_path_from_bash( command ):
    """
    Extract the target path of a `git worktree add` from a shell command, or None.

    Requires:
        - command is the raw Bash command string

    Ensures:
        - returns the first non-flag token after an adjacent `worktree add` pair, as written
          (the caller resolves it against the cwd)
        - returns None when the command is not a worktree add, or is unparseable: it is
          then allowed, never blocked on a parse we do not understand
        - skips flags and the values of -b, -B and --reason, so a branch is not the path
    """
    try:
        tokens = shlex.split( command )
    except ValueError:
        return None   # unbalanced quotes etc. — do not pretend to understand it

    # Find an adjacent `worktree add` (git subcommand + action). `git -C dir worktree add` and
    # chained forms both leave this pair intact in the token stream.
    add_idx = None
    for i in range( len( tokens ) - 1 ):
        if tokens[ i ] == "worktree" and tokens[ i + 1 ] == "add":
            add_idx = i + 1
            break
    if add_idx is None:
        return None

    value_taking = { "-b", "-B", "--reason" }
    j = add_idx + 1
    while j < len( tokens ):
        tok = tokens[ j ]
        if tok in value_taking:
            j += 2                          # skip the flag AND its value
            continue
        if tok.startswith( "-" ):
            j += 1                          # a valueless flag (e.g. --detach, --force)
            continue
        # First positional = the worktree path, trimmed at a glued terminator so a compound
        # command's second path is not welded onto the first (see _head_before_terminator).
        return _head_before_terminator( tok )
    return None


# A `cd` argument containing any of these is shell-expanded at runtime and cannot be known
# from the command text alone. We do not guess — such a call is classified UNKNOWN.
SHELL_EXPANSION_CHARS = set( "$`*?{}[]~" )

# Tokens that TERMINATE a command rather than serve as an argument to it. A `cd` followed by
# one of these is a BARE cd (it goes to $HOME), not a cd into a directory named "&&" — a
# distinction the first draft of shell_chdir_prefix got wrong, caught by its own test.
SHELL_OPERATORS = { "&&", "||", ";", "|", "&" }

# Characters that END one command and begin the next. shlex.split only separates on
# WHITESPACE, so these are separators the shell honors and shlex does not: `add /a;/b`
# arrives as the single token "/a;/b".
COMMAND_TERMINATORS = ";&|\n"


def _head_before_terminator( token ):
    """
    Trim a token at the first glued command terminator.

    A compound command then cannot put two paths into a field that means one path.

    Requires:
        - token is a single shlex token

    Ensures:
        - returns the part before the first `;`, `&`, `|` or newline
        - returns None when nothing precedes it, so the caller knows it does not know
    """
# Census day 4 (2026-09-17, row 14761ef1): a live line carried ".../seat-cc-author-mr-radio-2;/$S/mut/wt",
# two paths from a compound command joined by a semicolon, handed to the zoner as one. It landed in
# `unknown` only because the tail held a `$`; a literal second half would have been zoned confidently
# against a half-and-half path. No test at 458f81c covered it: the three defects fixed there were about
# which project to measure from and declining to guess at variables.
    head = token
    for ch in COMMAND_TERMINATORS:
        head = head.split( ch )[ 0 ]
    return head if head else None


def _worktree_add_index( tokens ):
    """
    Return the index of the `add` in the first adjacent `worktree add` pair, or None.

    Every parser here shares it, so they cannot disagree about where the git call begins.
    """
    for i in range( len( tokens ) - 1 ):
        if tokens[ i ] == "worktree" and tokens[ i + 1 ] == "add":
            return i + 1
    return None


def git_chdir_from_bash( command ):
    """
    Return the directory git changes into through every `-C` before `worktree add`.

    Requires:
        - command is the raw Bash command string

    Ensures:
        - returns the cumulative join of every `-C` left of `worktree add`, as git does: a
          later relative one is relative to the one before, and a later absolute one
          discards the chain (os.path.join reproduces this)
        - returns None when there is no `-C` or the command is unparseable (fail-open)
        - matches only the literal `-C`; `--git-dir` does not change directory, and a shell
          `cd` is a separate channel (`shell_chdir_prefix`)
    """
# Found 2026-07-18 (Krishna, by test, not by reading): the module claimed `git -C` support and the
# parse was right, but the zone resolved the token against the session cwd while git resolves it
# against <dir>. Tiberius's R-2 review the same day found two more, both with receipts: it took the
# last `-C` instead of accumulating (`git -C <S>/main -C sub worktree add ../../T` lands at <S>/T,
# and the guard read chdir='sub'), and its docstring claimed `--git-dir` handling that the code did
# not have. The fix for an overstated docstring had shipped with another one.
    try:
        tokens = shlex.split( command )
    except ValueError:
        return None

    add_idx = _worktree_add_index( tokens )
    if add_idx is None:
        return None

    chdir = None
    for i in range( add_idx ):
        if tokens[ i ] == "-C" and i + 1 < add_idx:
            value = _head_before_terminator( tokens[ i + 1 ] )
            if value is None: continue      # `-C ;…` — no directory to chdir into
            chdir = value if chdir is None else os.path.join( chdir, value )
    return chdir


def shell_chdir_prefix( command ):
    """
    Resolve a shell `cd <dir> && git …` prefix, the second chdir channel.

    Requires:
        - command is the raw Bash command string

    Ensures:
        - returns (chdir_or_None, resolvable), one of:
            (None, True)  no `cd` before the add; the session cwd is the base.
            (path, True)  exactly one `cd` with a literal argument.
            (None, False) a `cd` we cannot resolve, so we refuse to guess.
        - unresolvable means a shell-expanded argument ($var, ~, glob), a bare `cd`, `cd -`,
          more than one `cd`, or an unparseable command
    """
# Tiberius ran it (R-2 review, 2026-07-18): `cd <other-repo> && git worktree add ../CD-TARGET` really
# lands under <other-repo>, and the guard resolved it against the session cwd. The old module docstring
# listed `-C` and `&&` chaining in one sentence as supported, so it claimed cd-chaining too.
    try:
        tokens = shlex.split( command )
    except ValueError:
        return ( None, False )          # unparseable: we know that we do not know

    add_idx = _worktree_add_index( tokens )
    if add_idx is None:
        return ( None, True )

    cd_values = [ ( tokens[ i + 1 ] if i + 1 < add_idx else None )
                  for i in range( add_idx ) if tokens[ i ] == "cd" ]
    if not cd_values:
        return ( None, True )
    if len( cd_values ) > 1:
        return ( None, False )          # a chain of cds — we do not simulate a shell

    value = cd_values[ 0 ]
    if value is None or value in SHELL_OPERATORS:
        return ( None, False )          # bare `cd` -> $HOME
    if value.startswith( "-" ):
        return ( None, False )          # `cd -` -> $OLDPWD (and any cd flag)
    value = _head_before_terminator( value )
    if value is None:
        return ( None, False )          # `cd ;git …` — a bare cd wearing a terminator
    if any( ch in SHELL_EXPANSION_CHARS for ch in value ):
        return ( None, False )          # expanded at runtime, not knowable from the text
    return ( value, True )


def _has_shell_expansion( text ):
    """Say whether `text` carries a character the shell expands at runtime."""
    return any( ch in SHELL_EXPANSION_CHARS for ch in text )


def is_out_of_sandbox( target_path, cwd ):
    """
    Say whether a worktree target lands outside the sanctioned sandbox lane.

    Requires:
        - target_path is the path as written (absolute or cwd-relative)
        - cwd is the absolute session working directory

    Ensures:
        - True iff the resolved target is not under <project_root>/.claude/worktrees
        - project_root is the project containing the target, found from its nearest
          existing ancestor, not the project of the cwd
        - both sides are resolved by realpath, so `..`, symlinks and trailing slashes cannot
          pass an outside path as inside
        - known limit: a worktree of repo A inside repo B's lane reads "in"; it is visible
          there, but B's reaper cannot `git worktree remove` it
    """
# The lane exists so a worktree sits where a reaper looks. A seat running
# `cd <other-repo> && git worktree add .claude/worktrees/x` lands in the other repo's lane. On the first
# live day (2026-09-15, row 14761ef1), 7 of 15 "out" lines were that: correctly placed trees, logged out
# because the lane was measured from the session's own repo. Enforcing on that would have refused
# legitimate work all day.
    resolved = os.path.realpath( os.path.join( cwd, target_path ) )
    anchor = resolved
    while not os.path.exists( anchor ) and os.path.dirname( anchor ) != anchor:
        anchor = os.path.dirname( anchor )
    sandbox_root = os.path.realpath(
        os.path.join( project_root_for( anchor ), SANDBOX_SUBPATH )
    )
    # A path is in-sandbox iff it equals or is nested under the sandbox root.
    return os.path.commonpath( [ resolved, sandbox_root ] ) != sandbox_root


def scratch_root():
    """
    Return this user's scratch root.

    Ensures:
        - returns realpath( <SCRATCH_PARENT>/claude-<uid> ), the uid read from os.getuid() at
          call time, never a hardcoded 1001
    """
    return os.path.realpath( os.path.join( SCRATCH_PARENT, f"claude-{os.getuid()}" ) )


def own_session_ids( payload, bridge ):
    """
    Collect the creating session's full uuids, the only ones that may make a target `scratch`.

    Requires:
        - payload is the decoded PreToolUse JSON; its `session_id` is the live id
        - bridge is this seat's parsed session bridge dict, or None

    Ensures:
        - returns a frozenset of payload["session_id"], bridge["session_id"] and
          bridge["stable_session_id"], each only if full-form uuid
        - any other shape is skipped, never kept to compare and miss
    """
# Both bridge ids (María's ruling, 2026-09-17): a /clear mints a new scratchpad directory for the new
# live id while the stable id survives, so a cleared seat owns one directory for each. The shape filter:
# get_session_info() also exposes a top-level 8-char `session_id` that can never equal a 36-char
# segment, so reading it would silently turn every scratch path into `out`.
    candidates = [ payload.get( "session_id" ) ]
    if bridge:
        candidates += [ bridge.get( "session_id" ), bridge.get( "stable_session_id" ) ]
    return frozenset(
        c for c in candidates
        if isinstance( c, str ) and SESSION_UUID_RE.fullmatch( c )
    )


def read_bridge():
    """
    Return this seat's session bridge, or None.

    Ensures:
        - uses memento_io.read_seat_bridge, a process-tree walk with no cwd fallback that
          could pick a peer's bridge
        - never raises: a missing sibling module or unreadable bridge reads as None, and the
          payload's own id still stands
    """
    try:
        import memento_io
        return memento_io.read_seat_bridge()
    except Exception:
        return None


def is_session_scratch( target_path, cwd, own_ids ):
    """
    Say whether a target lands in the creating session's own scratchpad tree.

    Requires:
        - target_path is the fully re-based target (absolute or cwd-relative)
        - cwd is the absolute session working directory
        - own_ids is the frozenset from own_session_ids

    Ensures:
        - True iff all four clauses of the predicate hold:
            1. target and root are both realpath-resolved before comparing
            2. os.path.commonpath( [ resolved, root ] ) == root
            3. the root derives from os.getuid() (scratch_root)
            4. the path below the root has three or more segments, one a full uuid in own_ids
        - False otherwise, including a bare `<root>/<anything>` and a foreign uuid
    """
# The predicate is src/rnd/2026.09.17-worktree-scratch-zone-predicate.md. commonpath, not startswith:
# `/tmp/claude-1001-evil` passes a string prefix test against `/tmp/claude-1001`, and an admitted
# sibling would skip registration.
    resolved = os.path.realpath( os.path.join( cwd, target_path ) )
    root     = scratch_root()
    if os.path.commonpath( [ resolved, root ] ) != root:
        return False
    segments = os.path.relpath( resolved, root ).split( os.sep )
    if len( segments ) < 3:
        return False
    return any( SESSION_UUID_RE.fullmatch( s ) and s in own_ids for s in segments )


class UnruledZoneError( Exception ):
    """Raised by enforce_action for a zone with no ruled enforcement behaviour."""


# The RULED enforcement behaviour per zone. An absent key RAISES rather than defaulting, so a
# zone nobody has ruled on cannot be answered by accident.
#
# 🔴 `unknown` WAS the absent one, and it is no longer: Rick ruled it ALLOW AND REGISTER on
# 2026-09-19, during the trial this guard was installed to run. It was measured at 63 of 156
# audit rows over the six days to 09-19 — 40% of everything the guard saw, and the largest
# zone after `in`. So the pre-ruling state was not a small hole: flipping MODE to ENFORCE with
# `unknown` unruled would have raised UnruledZoneError on two calls in five.
ENFORCE_ACTIONS = {
    "in"      : "allow",
    "out"     : "register",
    "unknown" : "register",  # Rick 2026-09-19 — same treatment as `out`: allow, but register
    "scratch" : "allow",     # dies with the session; nothing for the janitor to reap (María)
}


def enforce_action( zone ):
    """
    Map a zone to its ruled enforcement action. Not called while mode is LOG_ONLY.

    Requires:
        - zone is a string

    Ensures:
        - returns "allow" or "register" for a ruled zone

    Raises:
        - UnruledZoneError for any zone without a ruling, `unknown` included, so whoever
          wires enforce handles it explicitly and no default is taken by accident
    """
    if zone not in ENFORCE_ACTIONS:
        raise UnruledZoneError( f"zone {zone!r} has no ruled enforcement action" )
    return ENFORCE_ACTIONS[ zone ]


def creation_target( payload ):
    """
    Return ("bash"|"task", target_path_or_None) for a worktree creation, else None.

    Requires:
        - payload is the decoded PreToolUse JSON

    Ensures:
        - ("bash", path) for a Bash `git worktree add`; path is None if it cannot be extracted
        - ("task", None) for a Task or Agent with isolation == "worktree": the harness picks
          the sandbox path
        - None for every non-creation call
    """
    tool = payload.get( "tool_name" )
    if tool not in CREATION_TOOLS:
        return None

    tool_input = payload.get( "tool_input" ) or {}

    if tool == "Bash":
        command = tool_input.get( "command" ) or ""
        if "worktree" not in command:               # cheap reject before shell parsing
            return None
        path = worktree_path_from_bash( command )
        if path is None:
            return None

        # TWO chdir channels, composed in the order the shell applies them: the `cd` runs
        # first, then git's `-C` is interpreted relative to wherever that landed.
        cd_dir, resolvable = shell_chdir_prefix( command )
        git_dir            = git_chdir_from_bash( command )

        # A shell expansion in the `-C` directory or in the TARGET itself is as unknowable as
        # one in a `cd` (census 2026-09-15: `$R/$T` and `…/lupin/$W` were logged "out", a
        # confident verdict on a path the guard never saw). Checked before the joins below,
        # and it overrides the absolute-target confidence: `/abs/$W` is not a known place.
        if git_dir is not None and _has_shell_expansion( git_dir ):
            resolvable = False
        path_is_opaque = _has_shell_expansion( path )

        base = cd_dir
        if git_dir is not None:
            base = git_dir if base is None else os.path.join( base, git_dir )
        if base is not None:
            path = os.path.join( base, path )

        # os.path.join is correct in every combination without a branch: an absolute target
        # comes back unchanged (git ignores both chdir channels for an absolute path), a
        # relative target under an absolute base becomes absolute, and a relative-under-
        # relative stays relative for the caller to resolve against cwd exactly as git does.
        # An absolute target is immune to every chdir channel, so an unresolvable `cd`
        # cannot make it unknown — we still know precisely where it lands.
        if os.path.isabs( path ):
            resolvable = True
        if path_is_opaque:
            resolvable = False
        return ( "bash", path, resolvable )

    # Task / Agent spawn with worktree isolation. The harness creates the worktree under its own
    # sandbox root, so there is no user-supplied path to classify — it is in-sandbox by
    # construction; recorded (kind only) so the census reflects it, never blocked.
    if str( tool_input.get( "isolation" ) or "" ).lower() == "worktree":
        return ( "task", None, True )
    return None


def zone_for( target_path, cwd, resolvable, own_ids=frozenset() ):
    """
    Decide the census zone of one creation: "in", "out", "unknown" or "scratch".

    Requires:
        - target_path is the fully re-based target, or None for a Task worktree
        - resolvable is False when the base could not be determined from the text
        - own_ids is the creating session's uuids; empty means none known

    Ensures:
        - "in" for a Task or Agent worktree (harness-owned path, always in the sandbox)
        - "unknown" when the base was undeterminable, never a guessed in or out
        - "in" for a target inside the sanctioned lane
        - "scratch" for an out-of-lane target in the session's own scratchpad tree
        - otherwise "out"
    """
# `scratch` is carved out of `out` only (row bd41d2fa, 2026-09-18), checked after the lane so a tree in a
# project's lane stays `in`, and after `unknown` so an undeterminable base is never promoted. Before it,
# `out` mixed a hand-built tree in the wrong place with the throwaway the fleet config recommends instead
# of `git stash`.
# Extracted from main() on 2026-07-18 (Tiberius): all three branches were reachable only through the CLI,
# on one end-to-end test. A named function lets each branch be asserted on its own.
    if target_path is None:
        return "in"
    if not resolvable:
        return "unknown"
    if not is_out_of_sandbox( target_path, cwd ):
        return "in"
    if is_session_scratch( target_path, cwd, own_ids ):
        return "scratch"
    return "out"


AUDIT_CMD_MAX = 300          # enough to read; short enough that the log stays a log


def _audit_safe( text ):
    """
    Neutralise field and record separators and truncate to AUDIT_CMD_MAX with an ellipsis.

    A command pasted verbatim into a tab-separated log would invent columns, and a multi-line
    one would invent rows. A line-counting census would then count one creation several times.
    """
    if not text: return ""
    flat = " ".join( str( text ).split() )               # collapses \t, \n and runs of spaces
    return flat if len( flat ) <= AUDIT_CMD_MAX else flat[ : AUDIT_CMD_MAX ] + "…[truncated]"


def append_audit( kind, target_path, cwd, zone, command="", own_ids=frozenset() ):
    """
    Append one census line, best effort. Never raises into the caller (fail-open).

    Requires:
        - zone is "in", "out", "unknown" or "scratch"

    Ensures:
        - appends "<iso8601>\\t<kind>\\t<zone>\\t<cwd>\\t<target>\\t<command>\\t<own_ids>"
        - new fields go last, so positional readers ($1..$5, the `NF>=5` check) still work
        - own_ids is comma-joined and sorted, so a diff never shows set-order changes
        - swallows every filesystem error: a guard that crashes on its own log is an outage
    """
# Why the command is logged: the line of 2026-09-17T15:49:32 recorded target `whose`, an English word,
# as a confident `out`, and it can never be settled. Other defects carried their evidence in the target
# (a `$W`, a semicolon); a bare word carries none, and only the extracted target had been logged. The
# instrument recorded its verdict and discarded the input it judged.
    try:
        os.makedirs( os.path.dirname( AUDIT_LOG ), exist_ok=True )
        stamp = time.strftime( "%Y-%m-%dT%H:%M:%S%z", time.localtime() )
        # 🔴 THE SESSION IDS MAKE THE `scratch` OWN-SESSION CLAUSE REPLAYABLE — AND THE 157
        # LINES STANDING TODAY ARE PERMANENTLY ON THE WRONG SIDE OF THAT LINE. The ruled
        # predicate requires the uuid segment in a scratch path to be the CREATING session's
        # own. Until now the log recorded no session at all, so a replay could establish that
        # a path carried a well-formed uuid — never that the uuid belonged to the session
        # that created it. Every pre-epoch line can therefore be replayed ONLY under the
        # weaker any-uuid rule, and any summary that mixes the two is comparing two different
        # measurements while printing one number.
        line  = "\t".join( [ stamp, kind, zone, cwd, str( target_path ),
                             _audit_safe( command ),
                             ",".join( sorted( own_ids ) ) ] )
        with open( AUDIT_LOG, "a", encoding="utf-8" ) as fh:
            fh.write( line + "\n" )
    except Exception:
        return


def register_or_block( zone, target_path, cwd, own_ids, origin ):
    """
    Register an out-of-lane creation, or block it when registration cannot be written.

    Requires:
        - zone is one enforce_action maps to "register" ("out" or "unknown")

    Ensures:
        - returns 0 (allow) after appending one line to the worktree registry
        - returns 2 (block) with a reason on stderr when the registry module cannot be
          imported or registration fails: an unregistered out-of-lane worktree is the orphan
          this guard prevents, so this is the one hard stop
        - an unresolved target is registered by its raw command text, never dropped
    """
    try:
        import worktree_registry
    except ImportError as e:
        print( f"worktree creation BLOCKED: the registry module is missing ({e}). "
               f"Create the worktree under <repo>/.claude/worktrees instead.", file=sys.stderr )
        return 2
    target = target_path if target_path is not None else ( origin or "<unresolved>" )
    # EVERY failure blocks, not only RegistryWriteError. Anything else escaping here would reach
    # main()'s fail-open handler and let the worktree through UNREGISTERED — the one outcome this
    # path exists to prevent. Caught in review by Mr. Radio, 2026-09-23.
    try:
        worktree_registry.register( zone, target, cwd, own_ids, origin )
    except Exception as e:
        print( f"worktree creation BLOCKED: could not register it ({type( e ).__name__}: {e}). "
               f"An out-of-lane worktree must be registered. Create it under "
               f"<repo>/.claude/worktrees instead, or fix the registry.", file=sys.stderr )
        return 2
    return 0


def main():
    """
    Run the hook on one tool call.

    Ensures:
        - in mode == "LOG_ONLY", classifies the call, appends one audit line for a worktree
          creation and exits 0 (allow)
        - fails open on malformed input or any exception: exit 0, never a block on something
          the guard could not parse
        - in enforce mode, an out-of-lane creation goes through register_or_block
    """
    try:
        payload = json.load( sys.stdin )
    except ( json.JSONDecodeError, ValueError ):
        return 0

    try:
        hit = creation_target( payload )
        if hit is None:
            return 0

        kind, target_path, resolvable = hit
        cwd = payload.get( "cwd" ) or os.getcwd()

        # THREE zones, not two. A creation whose base directory we cannot determine is
        # recorded UNKNOWN rather than assigned a fabricated in/out — because the census is
        # this mode's entire forward value, and a WRONG zone poisons it invisibly. A false
        # "in" is exactly the orphan this guard exists to catch, silently mislabelled as
        # sanctioned; "unknown" is greppable and recoverable. (Added 2026-07-18 after
        # Tiberius proved two chdir channels could each produce a confident wrong answer.)
        own_ids = own_session_ids( payload, read_bridge() ) if target_path is not None else frozenset()
        zone    = zone_for( target_path, cwd, resolvable, own_ids )

        # The ORIGINATING COMMAND, so a line like the 2026-09-17 `whose` entry is settleable
        # rather than permanently ambiguous. Empty for a Task/Agent creation, which has no
        # command text — the harness picks that path itself.
        origin = ( payload.get( "tool_input" ) or {} ).get( "command" ) or ""

        append_audit( kind, target_path, cwd, zone, origin, own_ids )

        if MODE == "LOG_ONLY":
            return 0

        # --- ENFORCE: allow-but-register (row 14761ef1) ---------------------------------------
        # enforce_action RAISES for a zone nobody ruled on; that falls to the fail-open handler
        # below, and test_an_unruled_zone_refuses_rather_than_defaults pins the raise itself.
        if enforce_action( zone ) == "allow":
            return 0
        return register_or_block( zone, target_path, cwd, own_ids, origin )

    except Exception:
        return 0   # fail OPEN, always


if __name__ == "__main__":
    sys.exit( main() )
