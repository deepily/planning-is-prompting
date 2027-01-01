#!/usr/bin/env python3
"""
`memento_io.py` under the kernel: identity from `LUPIN_PERSONA_ID`, the `persona_id=` stamp,
the mirror under `LUPIN_MEMENTO_MIRROR`, and a mirror the persona may not write.

Every case runs the script as a subprocess with `HOME`, the bridge folder and the mirror in a
temporary folder, so no case reads or writes this host's own.

Run:  python3 -m pytest workflow/scripts/test_memento_io_kernel_persona.py -q
"""

import json
import os
import re
import subprocess
import sys

from pathlib import Path

import pytest

MEMENTO_IO = Path( __file__ ).resolve().parent / "memento_io.py"

PERSONA_ID = "a1b2c3d4"
BRIDGE_ID  = "3ab6f6c0-e4ab-491b-91d6-e83bc512b0bf"
BRIDGE_8   = BRIDGE_ID[ :8 ]
BODY       = "probe body, enough bytes for any floor this script applies.\n"


def run_memento( tmp_path, *argv, persona_id=None, mirror=None, bridge=False, stdin=BODY ):
    """
    Run the script against the throwaway repository under `tmp_path`.

    Requires:
        - argv is a subcommand and its arguments

    Ensures:
        - makes the repository on first use
        - `LUPIN_PERSONA_ID` and `LUPIN_MEMENTO_MIRROR` are set only when given
        - a bridge holding BRIDGE_ID is planted only when `bridge` is true
        - returns the CompletedProcess without raising on a non-zero exit
    """
    repo = tmp_path / "repo"
    if not repo.is_dir():
        repo.mkdir()
        subprocess.run( [ "git", "init", "-q", "." ], cwd=repo, check=True )
    sessions = tmp_path / "sessions"
    sessions.mkdir( exist_ok=True )
    if bridge:
        ( sessions / f"cc-{os.getpid()}.json" ).write_text( json.dumps( { "stable_session_id" : BRIDGE_ID } ) )

    env = { key : value for key, value in os.environ.items() if not key.startswith( "LUPIN_" ) }
    env[ "HOME" ]                    = str( tmp_path / "home" )
    env[ "LUPIN_HOOK_SESSIONS_DIR" ] = str( sessions )
    if persona_id is not None: env[ "LUPIN_PERSONA_ID" ]     = persona_id
    if mirror     is not None: env[ "LUPIN_MEMENTO_MIRROR" ] = str( mirror )

    return subprocess.run( [ sys.executable, str( MEMENTO_IO ), *argv, "--repo", str( repo ) ],
                           capture_output=True, text=True, env=env, input=stdin, timeout=60 )


def write_record( tmp_path, *extra, slot="root", **env ):
    """
    Write one memento for persona `john`.

    Requires:
        - extra are further arguments of `write`

    Ensures:
        - returns the CompletedProcess
    """
    return run_memento( tmp_path, "write", "--slot", slot, "--persona", "john", *extra, **env )


def find_record( tmp_path, sid ):
    """
    Return the root-slot record stamped with `sid`.

    Ensures:
        - returns its path, whether or not it exists
    """
    return tmp_path / "repo" / f".claude-memento-john-{sid}.md"


def read_pointer( tmp_path ):
    """
    Return the root-slot pointer's text.

    Requires:
        - a write succeeded
    """
    return ( tmp_path / "repo" / ".claude-memento-john.md" ).read_text()


def default_mirror( tmp_path ):
    """
    Return the mirror folder used when `LUPIN_MEMENTO_MIRROR` is unset.
    """
    return tmp_path / "home" / ".claude" / "mementos" / "repo"


# ---------------------------------------------------------------- identity

def test_the_kernels_id_is_used_and_stamped_as_persona_id( tmp_path ):
    """`LUPIN_PERSONA_ID` names the record and the stamp, over a bridge that says otherwise."""
    result = write_record( tmp_path, persona_id=PERSONA_ID, bridge=True )

    assert result.returncode == 0, result.stderr
    first = find_record( tmp_path, PERSONA_ID ).read_text().splitlines()[ 0 ]
    assert f" persona_id={PERSONA_ID} " in first
    assert "session_id=" not in first


def test_an_empty_persona_id_counts_as_unset( tmp_path ):
    """The bridge answers, and the stamp keeps today's key."""
    result = write_record( tmp_path, persona_id="", bridge=True )

    assert result.returncode == 0, result.stderr
    assert f" session_id={BRIDGE_8} " in find_record( tmp_path, BRIDGE_8 ).read_text()


@pytest.mark.parametrize( "value", [ "a1b2c3", "a1b2c3d4e5", "A1B2C3D4", "zzzzzzzz", " a1b2c3d4", BRIDGE_ID ] )
def test_a_persona_id_that_is_not_eight_hex_digits_is_refused( tmp_path, value ):
    """It is refused rather than replaced by the bridge's id, and nothing is written."""
    result = write_record( tmp_path, persona_id=value, bridge=True )

    assert result.returncode == 13, result.stderr
    assert "LUPIN_PERSONA_ID" in result.stderr
    assert not list( ( tmp_path / "repo" ).glob( ".claude-memento*" ) )


def test_no_persona_id_and_no_bridge_is_exit_13_naming_both( tmp_path ):
    """Neither source of identity exists."""
    result = write_record( tmp_path )

    assert result.returncode == 13, result.stderr
    assert "LUPIN_PERSONA_ID" in result.stderr and "bridge" in result.stderr


def test_a_passed_id_that_disagrees_is_exit_12( tmp_path ):
    """The kernel's id cannot be overridden by a flag alone."""
    result = write_record( tmp_path, "--session-id", "99999999", persona_id=PERSONA_ID )

    assert result.returncode == 12, result.stderr
    assert PERSONA_ID in result.stderr


def test_the_allow_foreign_flag_works_as_it_does_today( tmp_path ):
    """The id given is taken, and it is not stamped as the kernel's."""
    result = write_record( tmp_path, "--session-id", "99999999", "--allow-foreign-session-id", persona_id=PERSONA_ID )

    assert result.returncode == 0, result.stderr
    assert " session_id=99999999 " in find_record( tmp_path, "99999999" ).read_text()


def test_a_passed_id_that_agrees_is_stamped_as_persona_id( tmp_path ):
    """The id still came from the kernel."""
    result = write_record( tmp_path, "--session-id", PERSONA_ID, persona_id=PERSONA_ID )

    assert result.returncode == 0, result.stderr
    assert f" persona_id={PERSONA_ID} " in find_record( tmp_path, PERSONA_ID ).read_text()


# ---------------------------------------------------------------- the stamp, without the kernel

def test_without_the_kernel_every_line_is_as_before( tmp_path ):
    """
    lupin's dismissal reads `session_id=`, so the record, pointer and mirror of a session the
    kernel did not start are the text the script wrote before this change.
    """
    assert write_record( tmp_path, bridge=True ).returncode == 0
    record  = find_record( tmp_path, BRIDGE_8 ).read_text()
    written = re.search( r"written_at=(\S+)", record )[ 1 ]
    mirror  = default_mirror( tmp_path ) / f".claude-memento-john-{BRIDGE_8}.md"

    assert record == ( f"<!-- memento-record: persona=john session_id={BRIDGE_8} "
                       f"written_at={written} slot=root -->\n{BODY}" )
    assert mirror.read_text() == record
    assert read_pointer( tmp_path ) == (
        "<!-- MEMENTO POINTER — NOT THE RECORD. Safe to overwrite; it destroys nothing. -->\n"
        f"<!-- current: .claude-memento-john-{BRIDGE_8}.md -->\n"
        f"<!-- mirror:  {mirror} -->\n"
        "<!-- regenerate: python3 $PLANNING_IS_PROMPTING_ROOT/workflow/scripts/memento_io.py "
        "regenerate-pointer --persona <p> --slot <io|root|tmp> -->\n" + record )


@pytest.mark.parametrize( "persona_id, bridge, key", [ ( PERSONA_ID, False, "persona_id" ), ( None, True, "session_id" ) ] )
def test_amend_stamps_the_same_key( tmp_path, persona_id, bridge, key ):
    """The amendment line takes the key the record takes."""
    sid = persona_id or BRIDGE_8
    assert write_record( tmp_path, persona_id=persona_id, bridge=bridge ).returncode == 0

    result = run_memento( tmp_path, "amend", "--slot", "root", "--persona", "john",
                          persona_id=persona_id, bridge=bridge, stdin="more\n" )

    assert result.returncode == 0, result.stderr
    assert f"<!-- memento-amendment: by=john {key}={sid} " in find_record( tmp_path, sid ).read_text()


# ---------------------------------------------------------------- the mirror

def test_the_mirror_variable_holds_the_repository_name_already( tmp_path ):
    """The record lands directly in the folder given, and nowhere else."""
    mirror = tmp_path / "kernel-mirror" / "repo"

    assert write_record( tmp_path, mirror=mirror, bridge=True ).returncode == 0

    assert ( mirror / f".claude-memento-john-{BRIDGE_8}.md" ).is_file()
    assert not default_mirror( tmp_path ).exists()


def test_verify_and_waivers_read_the_mirror_the_variable_names( tmp_path ):
    """Every reader of the mirror follows the variable, not only the writer."""
    mirror = tmp_path / "kernel-mirror" / "repo"
    assert write_record( tmp_path, mirror=mirror, bridge=True ).returncode == 0

    verify  = run_memento( tmp_path, "verify", mirror=mirror )
    ( tmp_path / "repo" / f".claude-memento-john-{BRIDGE_8}.md" ).unlink()
    waivers = run_memento( tmp_path, "waivers", mirror=mirror )

    assert verify.returncode == 0, verify.stdout + verify.stderr
    assert waivers.returncode == 0, waivers.stdout + waivers.stderr


def test_a_relative_mirror_is_refused( tmp_path ):
    """A relative folder would land wherever the script was run from."""
    result = write_record( tmp_path, persona_id=PERSONA_ID, mirror="relative/folder" )

    assert result.returncode == 2, result.stderr
    assert "LUPIN_MEMENTO_MIRROR" in result.stderr


def snapshot( folder ):
    """
    Read every file under a folder, `.git` apart.

    Ensures:
        - returns { relative path: bytes }, empty when the folder does not exist
    """
    return { str( path.relative_to( folder ) ) : path.read_bytes()
             for path in sorted( folder.rglob( "*" ) ) if path.is_file() and ".git" not in path.parts }


@pytest.mark.parametrize( "verb", [ "write", "amend", "adopt", "regenerate-pointer", "migrate" ] )
def test_a_kernel_persona_never_writes_the_mirror( tmp_path, verb ):
    """Only the kernel writes it, whether or not this seat could."""
    mirror = tmp_path / "kernel-mirror" / "repo"
    slot   = [ "--slot", "root", "--persona", "john" ]
    first  = write_record( tmp_path, persona_id=PERSONA_ID, mirror=mirror )
    assert first.returncode == 0, first.stderr

    argv = { "write"              : None,
             "amend"              : [ "amend", *slot ],
             "adopt"              : [ "adopt", *slot, "--session-id", PERSONA_ID ],
             "regenerate-pointer" : [ "regenerate-pointer", *slot ],
             "migrate"            : [ "migrate", "--apply" ] }[ verb ]
    result = first if argv is None else run_memento( tmp_path, *argv, persona_id=PERSONA_ID, mirror=mirror )

    assert result.returncode == 0, result.stderr
    assert snapshot( mirror ) == {}
    assert "<!-- mirror:  not written; the kernel copies this record -->" in read_pointer( tmp_path )
    if verb in ( "write", "amend", "adopt" ): assert "MIRROR   not written" in result.stdout


def test_a_kernel_persona_preserves_a_bare_slot_without_mirroring_it( tmp_path ):
    """Legacy content in the pointer's place is twinned in the repository only."""
    mirror = tmp_path / "kernel-mirror" / "repo"
    assert run_memento( tmp_path, "verify", mirror=mirror ).returncode is not None      # makes the repository
    slot_dir = tmp_path / "repo" / "io" / "mementos"
    slot_dir.mkdir( parents=True )
    ( slot_dir / "john.md" ).write_text( "legacy record content\n" )

    result = write_record( tmp_path, slot="io", persona_id=PERSONA_ID, mirror=mirror )

    assert result.returncode == 0, result.stderr
    assert [ path.read_text() for path in slot_dir.glob( "john-legacy-*.md" ) ] == [ "legacy record content\n" ]
    assert snapshot( mirror ) == {}


@pytest.mark.parametrize( "verb", [ "write", "amend", "adopt", "regenerate-pointer", "migrate" ] )
def test_a_relative_mirror_writes_nothing_in_any_writing_verb( tmp_path, verb ):
    """The value is judged before the first byte."""
    slot  = [ "--slot", "root", "--persona", "john" ]
    assert write_record( tmp_path, bridge=True ).returncode == 0
    if verb in ( "adopt", "regenerate-pointer" ): ( tmp_path / "repo" / ".claude-memento-john.md" ).unlink()
    before = snapshot( tmp_path / "repo" )

    argv = { "write"              : [ "write", *slot, "--session-id", "99999999", "--allow-foreign-session-id" ],
             "amend"              : [ "amend", *slot ],
             "adopt"              : [ "adopt", *slot, "--session-id", BRIDGE_8 ],
             "regenerate-pointer" : [ "regenerate-pointer", *slot ],
             "migrate"            : [ "migrate", "--apply" ] }[ verb ]
    result = run_memento( tmp_path, *argv, mirror="relative/folder", bridge=True )

    assert result.returncode == 2, result.stdout + result.stderr
    assert "LUPIN_MEMENTO_MIRROR" in result.stderr
    assert snapshot( tmp_path / "repo" ) == before


def block_mirror( tmp_path ):
    """
    Return a mirror folder that cannot be made.

    Ensures:
        - its parent is a file, so every write under it raises OSError
    """
    ( tmp_path / "blocker" ).write_text( "a file, not a folder\n" )
    return tmp_path / "blocker" / "repo"


def test_a_kernel_persona_writes_when_the_mirror_cannot_be_written( tmp_path ):
    """The record and the pointer land, and the pointer says the mirror was not written."""
    result = write_record( tmp_path, persona_id=PERSONA_ID, mirror=block_mirror( tmp_path ) )

    assert result.returncode == 0, result.stderr
    assert find_record( tmp_path, PERSONA_ID ).is_file()
    assert "<!-- mirror:  not written; the kernel copies this record -->" in read_pointer( tmp_path )
    assert "MIRROR   not written" in result.stdout

    second = write_record( tmp_path, persona_id=PERSONA_ID, mirror=block_mirror( tmp_path ) )
    assert second.returncode == 3, "the first write was complete, so this is the ordinary refusal"


def test_a_kernel_persona_amends_when_the_mirror_cannot_be_written( tmp_path ):
    """Amend has the same leg."""
    mirror = block_mirror( tmp_path )
    assert write_record( tmp_path, persona_id=PERSONA_ID, mirror=mirror ).returncode == 0

    result = run_memento( tmp_path, "amend", "--slot", "root", "--persona", "john",
                          persona_id=PERSONA_ID, mirror=mirror, stdin="more\n" )

    assert result.returncode == 0, result.stderr
    assert "more" in read_pointer( tmp_path )
    assert "MIRROR   not written" in result.stdout


def test_without_the_kernel_a_mirror_failure_still_fails( tmp_path ):
    """A record never lands unmirrored in silence for any other session."""
    result = write_record( tmp_path, mirror=block_mirror( tmp_path ), bridge=True )

    assert result.returncode != 0


# ---------------------------------------------------------------- the re-spin's write

def test_a_re_spin_write_records_its_post_game_waiver( tmp_path ):
    """A crew ran and no retro exists: the write is refused, then made with the reason."""
    assert write_record( tmp_path, persona_id="0000aaaa" ).returncode == 0
    crew = tmp_path / "repo" / "io" / "mementos"
    crew.mkdir( parents=True )
    ( crew / "worker-1111bbbb.md" ).write_text( "a worker's record\n" )
    refused = write_record( tmp_path, persona_id=PERSONA_ID )

    result = write_record( tmp_path, "--no-post-game", "kernel re-spin 7f3a", persona_id=PERSONA_ID )

    assert refused.returncode == 6, refused.stderr
    assert result.returncode == 0, result.stderr
    record = find_record( tmp_path, PERSONA_ID ).read_text()
    assert f"<!-- post-game-waived: by=john persona_id={PERSONA_ID} " in record
    assert "reason='kernel re-spin 7f3a'" in record
    waivers = run_memento( tmp_path, "waivers" )
    assert "kernel re-spin 7f3a" in waivers.stdout and PERSONA_ID in waivers.stdout
