#!/usr/bin/env python3
"""
Tests for install_context_pressure_tick.py.

The script RECONCILES: after it runs the tagged tick lines match the roster exactly. So the tests
that matter are the falsifiable pairs — something that must GO in the same run as something that
must SURVIVE. Every case uses the --crontab-file seam; none of them touches the real crontab.

Run: pytest workflow/scripts/test_install_context_pressure_tick.py -q
"""

import sys
from pathlib import Path

import pytest

sys.path.insert( 0, str( Path( __file__ ).resolve().parent ) )

import install_context_pressure_tick as inst


ROSTER = """# a comment that must be ignored
COSA_VOICE_MANAGERS__LUPIN="Mr. Radio, Tiberius"
COSA_VOICE_MANAGERS__PLAN="María"
"""


@pytest.fixture
def bed( tmp_path, monkeypatch ):
    """
    A roster, an empty crontab file, and the paths the installer needs.

    pytest's tmp_path is itself under /tmp, so every bed log folder would read as one a reboot clears.
    The bed stands a folder of its own in for the volatile roots; the tests that check the real roots
    do not use the bed's value (test_volatile_log_path_names_only_folders_a_reboot_clears).
    """
    monkeypatch.setattr( inst, "VOLATILE_ROOTS", ( tmp_path / "volatile", ) )
    roster = tmp_path / "fleet-roster.env"
    roster.write_text( ROSTER, encoding="utf-8" )
    announced = []
    return {
        "roster"    : roster,
        "crontab"   : tmp_path / "crontab.txt",
        "tick"      : tmp_path / "context-pressure-tick.sh",
        "log_dir"   : tmp_path / "logs",
        "announced" : announced,
        # The announcement seam. Nothing in this file may reach the real notification server.
        "notifier"  : lambda key: ( announced.append( key ), True )[ 1 ],
    }


def run( bed, **kw ):
    kw.setdefault( "notifier", bed[ "notifier" ] )
    return inst.reconcile( roster_path=bed[ "roster" ], tick_path=bed[ "tick" ],
                         log_dir=bed[ "log_dir" ], crontab_file=bed[ "crontab" ], **kw )


def tick_lines( bed ):
    """LIVE tick lines only. A commented line carries the tag but cron never runs it."""
    return [ l for l in bed[ "crontab" ].read_text( encoding="utf-8" ).splitlines()
             if inst.SLOT_TAG_PREFIX in l and not l.lstrip().startswith( "#" ) ]


# ── the key normalization the tag depends on ────────────────────────────────────────────────────

@pytest.mark.parametrize( "name,want", [
    ( "María",     "maria"    ),   # accent folded, not dropped — "mara" would never match the
                                   # existing slot-maria- line and would install a duplicate
    ( "Mr. Radio", "mrradio"  ),   # matches the tag already in Rick's crontab
    ( "Tiberius",  "tiberius" ),
    ( "  Sam  ",   "sam"      ),
] )
def test_canonical_persona_key( name, want ):
    assert inst.canonical_persona_key( name ) == want


def test_roster_parses_names_and_ignores_comments( bed ):
    names = [ n for n, _p in inst.parse_roster( bed[ "roster" ] ) ]
    assert names == [ "Mr. Radio", "Tiberius", "María" ]


def test_roster_can_be_scoped_to_one_project( bed ):
    names = [ n for n, _p in inst.parse_roster( bed[ "roster" ], project="PLAN" ) ]
    assert names == [ "María" ]


def test_missing_roster_is_tolerated_not_fatal( bed, tmp_path ):
    code, report = inst.reconcile( roster_path=tmp_path / "nope.env", tick_path=bed[ "tick" ],
                                 log_dir=bed[ "log_dir" ], crontab_file=bed[ "crontab" ] )
    assert code == 0
    assert "nothing to install" in " ".join( report )


# ── the installer's actual job ──────────────────────────────────────────────────────────────────

def test_first_run_installs_one_shared_line_however_many_managers( bed ):
    code, _ = run( bed )
    assert code == 0
    assert len( tick_lines( bed ) ) == 1
    assert "slot-fleet-" in tick_lines( bed )[ 0 ]


def test_second_run_adds_nothing( bed ):
    run( bed )
    first = bed[ "crontab" ].read_text( encoding="utf-8" )
    code, report = run( bed )
    assert code == 0
    assert bed[ "crontab" ].read_text( encoding="utf-8" ) == first, "a second run changed the crontab"
    assert all( "already installed" in l or "no managers" in l for l in report )


def test_a_hundred_runs_still_leave_one_line( bed ):
    for _ in range( 100 ): run( bed )
    assert len( tick_lines( bed ) ) == 1


def test_an_existing_line_with_a_different_suffix_still_counts_as_installed( bed ):
    """
    The falsifiable one. Rick's real crontab carries `# slot-maria-76647e20`, a suffix this script
    would never generate. Match on the whole tag and María gets a SECOND line — the exact duplicate
    the script exists to prevent. Match on the prefix and her hand-written line is left alone.
    """
    bed[ "crontab" ].write_text(
        "3,13,23,33,43,53 * * * * /somewhere/context-pressure-tick.sh # slot-fleet-76647e20\n",
        encoding="utf-8" )

    run( bed )
    maria = [ l for l in tick_lines( bed ) if "slot-fleet-" in l ]
    assert len( maria ) == 1
    assert "76647e20" in maria[ 0 ], "the hand-written line was replaced instead of respected"


def test_existing_unrelated_crontab_lines_survive( bed ):
    bed[ "crontab" ].write_text( "0 4 * * * /usr/local/bin/backup.sh\n", encoding="utf-8" )
    run( bed )
    assert "/usr/local/bin/backup.sh" in bed[ "crontab" ].read_text( encoding="utf-8" )


def test_a_crontab_with_no_trailing_newline_does_not_glue_lines_together( bed ):
    bed[ "crontab" ].write_text( "0 4 * * * /usr/local/bin/backup.sh", encoding="utf-8" )
    run( bed )
    lines = bed[ "crontab" ].read_text( encoding="utf-8" ).splitlines()
    assert lines[ 0 ] == "0 4 * * * /usr/local/bin/backup.sh"
    assert len( tick_lines( bed ) ) == 1


def test_a_commented_out_line_does_not_count_as_installed( bed ):
    """A commented line is not a monitor — cron never runs it, so the seat is uncovered."""
    bed[ "crontab" ].write_text( "# 3,13 * * * * /somewhere/tick.sh # slot-fleet-76647e20\n",
                                 encoding="utf-8" )
    run( bed )
    assert len( [ l for l in tick_lines( bed ) if "slot-fleet-" in l ] ) == 1


def test_dry_run_writes_nothing( bed ):
    code, report = run( bed, dry_run=True )
    assert code == 0
    assert not bed[ "crontab" ].exists() or tick_lines( bed ) == []
    assert sum( "WOULD add" in l for l in report ) == 1


# ── the line itself ─────────────────────────────────────────────────────────────────────────────

def test_the_line_is_stable_across_runs( bed ):
    a = inst.build_line( "maria", bed[ "tick" ], bed[ "log_dir" ] )
    b = inst.build_line( "maria", bed[ "tick" ], bed[ "log_dir" ] )
    assert a == b


def first_minute( line ):
    return int( line.split()[ 0 ].split( "," )[ 0 ] )


def test_no_two_managers_share_a_minute( bed ):
    """
    The first live dry-run put Sam and Tiffany both on minute 6, because their names happened to
    hash to the same offset. Hashing alone does not stagger — it only spreads on average.
    """
    run( bed )
    minutes = [ first_minute( l ) for l in tick_lines( bed ) ]
    assert len( set( minutes ) ) == len( minutes ), f"two managers share a minute: {sorted( minutes )}"


def test_a_colliding_name_steps_to_the_next_free_minute( bed ):
    """A persona whose hashed slot is taken moves over; it does not double up and does not vanish."""
    key    = "tiffany"
    hashed = inst.slot_for_key( key )[ 0 ]
    assert inst.pick_offset( key, set() ) == hashed, "an uncontested slot must stay on the hash"
    assert inst.pick_offset( key, { hashed } ) == ( hashed + 1 ) % 10


def test_a_persona_keeps_its_slot_when_nothing_contests_it( bed ):
    """Stability matters: the same roster must produce the same line on every run."""
    run( bed )
    before = bed[ "crontab" ].read_text( encoding="utf-8" )
    run( bed )
    assert bed[ "crontab" ].read_text( encoding="utf-8" ) == before


def test_offsets_already_in_the_crontab_are_respected( bed ):
    """The shared line must not land on a minute another tick line already holds."""
    own = inst.slot_for_key( "fleet" )[ 0 ]
    assert inst.pick_offset( "fleet", { own } ) != own

def test_all_ten_slots_taken_still_installs( bed ):
    """Doubling up beats going unwatched — the eleventh manager gets a monitor, not silence."""
    assert inst.pick_offset( "tiffany", set( range( 10 ) ) ) == inst.slot_for_key( "tiffany" )[ 0 ]


def test_the_line_fires_six_times_an_hour( bed ):
    line    = inst.build_line( "maria", bed[ "tick" ], bed[ "log_dir" ] )
    minutes = line.split( " " )[ 0 ].split( "," )
    assert len( minutes ) == 6
    assert all( 0 <= int( m ) < 60 for m in minutes )


def test_the_shared_tick_has_one_log_file( bed ):
    run( bed )
    logs = { l.split( ">>" )[ 1 ].split()[ 0 ] for l in tick_lines( bed ) }
    assert len( logs ) == 1 and "context-pressure-tick-fleet.log" in next( iter( logs ) )


# ── the log folder must survive a reboot (row be2b506d) ───────────────────────────────────────────

def test_the_default_log_folder_is_outside_tmp():
    """A reboot clears /tmp and `>>` cannot recreate a folder, so cron never starts the tick."""
    assert inst.DEFAULT_LOG_DIR == Path.home() / ".lupin" / "logs"
    for root in ( Path( "/tmp" ), Path( "/run" ), Path( "/dev/shm" ) ):
        assert root not in inst.DEFAULT_LOG_DIR.parents


def test_main_installs_a_line_that_logs_outside_tmp_by_default( bed, monkeypatch, tmp_path ):
    """Drive the real CLI with no --log-dir: the INSTALLED line's log folder is not under /tmp."""
    home = tmp_path / "home"
    monkeypatch.setattr( inst, "DEFAULT_LOG_DIR", home / ".lupin" / "logs" )
    monkeypatch.setenv( "TMPDIR", "/tmp" )
    args = [ "--roster", str( bed[ "roster" ] ), "--tick", str( bed[ "tick" ] ),
             "--crontab-file", str( bed[ "crontab" ] ), "--no-announce", "--strict", "--no-runner" ]
    assert inst.main( args ) == 0
    line = tick_lines( bed )[ 0 ]
    log  = Path( line.split( ">>" )[ 1 ].split()[ 0 ] )
    assert log.parent == home / ".lupin" / "logs"
    assert inst.volatile_log_path( line ) is None
    assert log.parent.is_dir()


@pytest.mark.parametrize( "line, want", [
    ( "9,19 * * * * /x/tick.sh >> /tmp/claude-1001/context-pressure-tick-fleet.log 2>&1 # slot-fleet-5eb2ce29",
      "/tmp/claude-1001/context-pressure-tick-fleet.log" ),
    ( "9,19 * * * * /x/tick.sh >> /run/user/1001/t.log 2>&1 # slot-fleet-5eb2ce29", "/run/user/1001/t.log" ),
    ( "9,19 * * * * /x/tick.sh >> /home/u/.lupin/logs/t.log 2>&1 # slot-fleet-5eb2ce29", None ),
    ( "9,19 * * * * /x/tick.sh >> /tmpfoo/t.log 2>&1 # slot-fleet-5eb2ce29",              None ),
    ( "9,19 * * * * /x/tick.sh # slot-fleet-5eb2ce29",                                     None ),
    ( None,                                                                                None ),
] )
def test_volatile_log_path_names_only_folders_a_reboot_clears( line, want ):
    got = inst.volatile_log_path( line )
    assert ( None if got is None else str( got ) ) == want


def test_an_installed_tmp_line_is_reported_with_the_fix_and_not_rewritten( bed, monkeypatch ):
    """The line is never edited in place; an old /tmp line is named, with how to replace it."""
    monkeypatch.setattr( inst, "VOLATILE_ROOTS", ( Path( "/tmp" ), ) )
    old = ( "9,19,29,39,49,59 * * * * /x/context-pressure-tick.sh >> /tmp/claude-1001/context-pressure-tick-fleet.log "
            "2>&1 # slot-fleet-" + inst.slot_for_key( "fleet" )[ 1 ] + "\n" )
    bed[ "crontab" ].write_text( old, encoding="utf-8" )
    code, report = run( bed )
    assert code == 0
    assert bed[ "crontab" ].read_text( encoding="utf-8" ) == old
    hits = [ r for r in report if "which a reboot deletes" in r ]
    assert len( hits ) == 1
    assert "/tmp/claude-1001/context-pressure-tick-fleet.log" in hits[ 0 ] and str( bed[ "log_dir" ] ) in hits[ 0 ]


def test_a_persistent_installed_line_is_not_reported_as_volatile( bed ):
    bed[ "crontab" ].write_text( inst.build_line( "fleet", bed[ "tick" ], bed[ "log_dir" ] ) + "\n", encoding="utf-8" )
    _code, report = run( bed )
    assert not any( "which a reboot deletes" in r for r in report )


# ── failure modes stay distinguishable ──────────────────────────────────────────────────────────

def test_an_unreadable_crontab_installs_nothing_and_says_so( bed, monkeypatch ):
    monkeypatch.setattr( inst, "read_crontab", lambda crontab_file=None: None )
    code, report = run( bed )
    assert code == 1
    assert any( "could not read the crontab" in l for l in report )
    assert not bed[ "crontab" ].exists()


def test_a_refused_write_is_reported_not_swallowed( bed, monkeypatch ):
    monkeypatch.setattr( inst, "write_crontab", lambda text, crontab_file=None: False )
    code, report = run( bed )
    assert code == 2
    assert any( "refused" in l for l in report )


def test_hook_mode_never_fails_the_boot( bed, monkeypatch ):
    """A monitor installer must not be the reason a session does not start."""
    monkeypatch.setattr( inst, "read_crontab", lambda crontab_file=None: None )
    argv = [ "--roster", str( bed[ "roster" ] ), "--crontab-file", str( bed[ "crontab" ] ) ]
    assert inst.main( argv ) == 0
    assert inst.main( argv + [ "--strict" ] ) == 1


# ── the reconcile half: lines come OUT when the roster says so ──────────────────────────────────
#
# Removal is the dangerous direction, so these are written as falsifiable pairs: something that
# must GO, and something that must SURVIVE the very same run. A survival assertion in a run that
# wrote nothing proves nothing, so every negative control below rides along with a real removal.

ORPHAN_TIBERIUS = ( "1,11,21,31,41,51 * * * * /somewhere/context-pressure-tick.sh "
                    ">> /tmp/tick-tiberius.log 2>&1 # slot-tiberius-99e4ce19" )
ORPHAN_RACHEL   = ( "2,12,22,32,42,52 * * * * /somewhere/context-pressure-tick.sh "
                    ">> /tmp/tick-rachel.log 2>&1 # slot-rachel-9eb9253c" )

# Rick's real crontab jobs, and three near-misses that LOOK like a tick. None of them carries the
# trailing "# slot-<name>-<8 hex>" tag, so none of them is matched by the removal pattern at all.
BYSTANDERS = [
    "0 22 17 8 * /usr/bin/python3 /home/rruiz/.lupin/remind-password-rotation.py >> /home/rruiz/.lupin/rot.log 2>&1",
    "0 21 17 8 * /usr/bin/python3 /home/rruiz/.lupin/remind-lora-pipeline-review.py >> /home/rruiz/.lupin/lora.log 2>&1",
    "4,14,24,34,44,54 * * * * /somewhere/context-pressure-tick.sh >> /tmp/tick-nobody.log 2>&1",
    "6,16,26,36,46,56 * * * * /somewhere/context-pressure-tick.sh # context pressure tick for rachel",
    "7,17,27,37,47,57 * * * * /somewhere/context-pressure-tick.sh # slot-rachel-notahex",
]


def crontab_text( bed ):
    return bed[ "crontab" ].read_text( encoding="utf-8" )


def test_an_orphan_slot_line_is_removed( bed ):
    """The acceptance case: a tagged line for a persona nobody rosters anymore goes."""
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )

    code, report = run( bed )

    assert code == 0
    assert "slot-rachel-" not in crontab_text( bed ), "the orphan line survived the sweep"
    assert any( "REMOVED: rachel" in l for l in report )


def test_untagged_lines_survive_a_run_that_does_remove_something( bed ):
    """
    The negative control, and the one that matters most.

    Rick has real jobs in that crontab. They are not "carefully avoided" — they carry no
    "# slot-<name>-<8 hex>" trailing tag, so the removal pattern does not match them in the first
    place. The three near-miss lines are here because "looks like a tick" is exactly the mistake a
    substring match would make.
    """
    bed[ "crontab" ].write_text( "\n".join( BYSTANDERS + [ ORPHAN_RACHEL ] ) + "\n", encoding="utf-8" )

    run( bed )
    after = crontab_text( bed )

    assert "slot-rachel-9eb9253c" not in after, "the run did not actually remove anything — the "\
                                               "survival assertions below would be vacuous"
    for line in BYSTANDERS:
        assert line in after, f"an untagged line was touched: {line}"


# Tiberius is on the fixture roster, so to make him an orphan we take him off it. This is the exact
# shape of the accident the cap exists for: a name that used to be there and now is not.
ROSTER_WITHOUT_TIBERIUS = """COSA_VOICE_MANAGERS__LUPIN="Mr. Radio"
COSA_VOICE_MANAGERS__PLAN="María"
"""


def test_only_one_line_comes_out_per_run( bed ):
    """A misspelled roster entry must cost one monitor, never the fleet."""
    bed[ "roster" ].write_text( ROSTER_WITHOUT_TIBERIUS, encoding="utf-8" )
    bed[ "crontab" ].write_text( ORPHAN_TIBERIUS + "\n" + ORPHAN_RACHEL + "\n", encoding="utf-8" )

    _code, report = run( bed )
    after = crontab_text( bed )

    assert "slot-tiberius-99e4ce19" not in after
    assert "slot-rachel-9eb9253c" in after, "both orphans went in a single run — the cap did not hold"
    assert any( "only 1 line comes out per run" in l for l in report )
    assert bed[ "announced" ] == [ "tiberius" ]


def test_the_second_orphan_goes_on_the_next_run( bed ):
    """The cap delays a removal; it does not cancel one."""
    bed[ "roster" ].write_text( ROSTER_WITHOUT_TIBERIUS, encoding="utf-8" )
    bed[ "crontab" ].write_text( ORPHAN_TIBERIUS + "\n" + ORPHAN_RACHEL + "\n", encoding="utf-8" )

    run( bed )
    run( bed )

    after = crontab_text( bed )
    assert "slot-tiberius-" not in after and "slot-rachel-" not in after
    assert bed[ "announced" ] == [ "tiberius", "rachel" ]


def test_a_newly_rostered_manager_adds_no_line( bed ):
    """One shared tick: the roster says whether the fleet needs it, not how many lines exist."""
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )
    run( bed )

    bed[ "roster" ].write_text( ROSTER + 'COSA_VOICE_MANAGERS__LOOKML="Sam"\n', encoding="utf-8" )
    _code, report = run( bed )

    assert not any( "INSTALLED" in l for l in report )
    assert len( tick_lines( bed ) ) == 1

def test_a_commented_out_orphan_is_left_alone( bed ):
    """cron never runs it, so it is not a monitor — deleting it would be churn, not reconciliation."""
    bed[ "crontab" ].write_text( "# " + ORPHAN_RACHEL + "\n", encoding="utf-8" )
    run( bed )
    assert "# " + ORPHAN_RACHEL in crontab_text( bed )


# ── an already-correct crontab is not touched at all ────────────────────────────────────────────

def test_an_already_correct_crontab_comes_back_byte_identical( bed, monkeypatch ):
    """
    No churn: nothing to add and nothing to remove means no write is attempted AT ALL. A rewrite
    that happens to produce the same bytes still moves the mtime and still risks reordering.
    """
    bed[ "crontab" ].write_text( "0 4 * * * /usr/local/bin/backup.sh\n", encoding="utf-8" )
    run( bed )
    before = bed[ "crontab" ].read_bytes()

    def refuse( *a, **kw ):
        raise AssertionError( "the crontab was rewritten when nothing needed changing" )

    monkeypatch.setattr( inst, "write_crontab", refuse )
    code, _report = run( bed )

    assert code == 0
    assert bed[ "crontab" ].read_bytes() == before


# ── the backup ──────────────────────────────────────────────────────────────────────────────────

def test_the_crontab_is_backed_up_before_it_is_changed( bed ):
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )
    _code, report = run( bed )

    backups = sorted( ( bed[ "log_dir" ] / "crontab-backups" ).glob( "crontab-*.txt" ) )
    assert len( backups ) == 1
    assert ORPHAN_RACHEL in backups[ 0 ].read_text( encoding="utf-8" ), "the backup is of the AFTER state"
    assert any( "backed up to" in l for l in report )


def test_no_backup_means_no_write( bed, monkeypatch ):
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )
    monkeypatch.setattr( inst, "backup_crontab", lambda text, log_dir, now=None: None )

    code, report = run( bed )

    assert code == 2
    assert ORPHAN_RACHEL in crontab_text( bed ), "the crontab changed without a backup behind it"
    assert any( "No backup, no write" in l for l in report )


def test_backup_returns_none_when_the_directory_cannot_be_made( bed, tmp_path ):
    blocked = tmp_path / "blocked"
    blocked.write_text( "I am a file, not a directory", encoding="utf-8" )
    assert inst.backup_crontab( "anything", blocked ) is None


def test_the_backup_filename_carries_the_timestamp( bed ):
    import datetime as dt
    path = inst.backup_crontab( "x\n", bed[ "log_dir" ], now=dt.datetime( 2026, 8, 18, 9, 5, 1, 4242 ) )
    assert path.name == "crontab-20260818-090501-004242.txt"


def test_two_backups_in_the_same_second_do_not_overwrite_each_other( bed ):
    """A session start right after another is ordinary; the earlier backup must survive it."""
    import datetime as dt
    inst.backup_crontab( "first\n",  bed[ "log_dir" ], now=dt.datetime( 2026, 8, 18, 9, 5, 1, 1 ) )
    inst.backup_crontab( "second\n", bed[ "log_dir" ], now=dt.datetime( 2026, 8, 18, 9, 5, 1, 2 ) )
    assert len( list( ( bed[ "log_dir" ] / "crontab-backups" ).glob( "crontab-*.txt" ) ) ) == 2


# ── every removal is announced ──────────────────────────────────────────────────────────────────

def test_a_removal_is_announced( bed ):
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )
    _code, report = run( bed )

    assert bed[ "announced" ] == [ "rachel" ]
    assert any( "The operator was notified." in l for l in report )


def test_a_removal_whose_announcement_failed_still_says_so_out_loud( bed ):
    """A dead notification server must not make a removal silent."""
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )
    _code, report = run( bed, notifier=lambda key: False )

    assert any( "THE NOTIFICATION DID NOT GO OUT" in l for l in report )


def test_no_announce_removes_without_paging_anyone( bed ):
    """
    A rehearsal must not be able to reach Rick (Mr Radio, 2026-08-18).

    Proving the sweep means running it against a COPY of the crontab — and the first time that was
    done, two real "monitor removed" alerts landed on the operator for removals that had not
    happened to his crontab. --no-announce is the flag that makes that unreachable.
    """
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )

    def must_not_be_called( key ):
        raise AssertionError( "a rehearsal reached the operator" )

    code, report = run( bed, announce=False, notifier=must_not_be_called )

    assert code == 0
    assert "slot-rachel-" not in crontab_text( bed ), "--no-announce also stopped the removal"
    assert any( "suppressed by --no-announce" in l for l in report )


def test_the_no_announce_flag_reaches_the_reconcile( bed, monkeypatch, capsys ):
    """The flag is only worth having if the CLI actually wires it through."""
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )

    def must_not_be_called( key ):
        raise AssertionError( "a rehearsal reached the operator" )

    monkeypatch.setattr( inst, "http_notify", must_not_be_called )
    inst.main( [ "--roster", str( bed[ "roster" ] ), "--crontab-file", str( bed[ "crontab" ] ),
                 "--log-dir", str( bed[ "log_dir" ] ), "--tick", str( bed[ "tick" ] ),
                 "--no-announce" ] )

    assert "suppressed by --no-announce" in capsys.readouterr().err


def test_announce_removal_never_raises( capsys ):
    def explode( key ):
        raise RuntimeError( "the notify server fell over" )

    assert inst.announce_removal( "rachel", notifier=explode ) is False
    assert "could not announce the removal of rachel" in capsys.readouterr().err


def test_announce_removal_uses_the_real_notifier_by_default( monkeypatch ):
    seen = []
    monkeypatch.setattr( inst, "http_notify", lambda key: seen.append( key ) or True )
    assert inst.announce_removal( "rachel" ) is True
    assert seen == [ "rachel" ]


# ── the announcement transport ──────────────────────────────────────────────────────────────────

class FakeResponse:
    def __init__( self, status ): self.status = status
    def __enter__( self ): return self
    def __exit__( self, *a ): return False


def test_http_notify_without_a_target_user_does_not_pretend_to_send( monkeypatch ):
    monkeypatch.delenv( "LUPIN_DEV_EMAIL", raising=False )
    assert inst.http_notify( "rachel" ) is False


def test_http_notify_reports_a_200_as_delivered( monkeypatch ):
    monkeypatch.setenv( "LUPIN_DEV_EMAIL", "someone@example.com" )
    sent = {}

    def fake_urlopen( req, timeout=None ):
        sent[ "url" ] = req.full_url
        return FakeResponse( 200 )

    monkeypatch.setattr( inst.urllib.request, "urlopen", fake_urlopen )
    assert inst.http_notify( "rachel" ) is True
    assert "rachel" in sent[ "url" ] and "/api/notify" in sent[ "url" ]


def test_http_notify_reports_a_non_200_as_not_delivered( monkeypatch ):
    monkeypatch.setenv( "LUPIN_DEV_EMAIL", "someone@example.com" )
    monkeypatch.setattr( inst.urllib.request, "urlopen", lambda req, timeout=None: FakeResponse( 503 ) )
    assert inst.http_notify( "rachel" ) is False


def test_http_notify_survives_a_dead_server( monkeypatch ):
    monkeypatch.setenv( "LUPIN_DEV_EMAIL", "someone@example.com" )

    def refuse( req, timeout=None ):
        raise OSError( "connection refused" )

    monkeypatch.setattr( inst.urllib.request, "urlopen", refuse )
    assert inst.http_notify( "rachel" ) is False


def test_read_api_key_without_lupin_root_is_empty_not_a_crash( monkeypatch ):
    monkeypatch.delenv( "LUPIN_ROOT", raising=False )
    assert inst.read_api_key() == ""


def test_read_api_key_reads_the_host_key_file( monkeypatch, tmp_path ):
    key_file = tmp_path / inst.API_KEY_RELATIVE
    key_file.parent.mkdir( parents=True )
    key_file.write_text( "sekrit\n", encoding="utf-8" )
    monkeypatch.setenv( "LUPIN_ROOT", str( tmp_path ) )
    assert inst.read_api_key() == "sekrit"


def test_read_api_key_with_no_key_file_is_empty_not_a_crash( monkeypatch, tmp_path ):
    monkeypatch.setenv( "LUPIN_ROOT", str( tmp_path ) )
    assert inst.read_api_key() == ""


# ── what the removal pattern will and will not match ────────────────────────────────────────────

@pytest.mark.parametrize( "line,want", [
    ( "1,11 * * * * /x/tick.sh >> /tmp/a.log 2>&1 # slot-rachel-9eb9253c", "rachel"   ),
    ( "3,13 * * * * /x/tick.sh # slot-mrradio-bb44a838",                   "mrradio"  ),
    ( "0 22 17 8 * /usr/bin/python3 /home/rruiz/.lupin/rotate.py",         None       ),
    ( "1,11 * * * * /x/context-pressure-tick.sh >> /tmp/a.log 2>&1",       None       ),
    ( "1,11 * * * * /x/tick.sh # context pressure tick for rachel",        None       ),
    ( "1,11 * * * * /x/tick.sh # slot-rachel-notahex",                     None       ),
    ( "1,11 * * * * /x/tick.sh # slot-rachel-9eb9253c # and a note",       None       ),
    ( "# 1,11 * * * * /x/tick.sh # slot-rachel-9eb9253c",                  None       ),
] )
def test_slot_key_on_line( line, want ):
    assert inst.slot_key_on_line( line ) == want


def test_find_orphans_returns_crontab_order( bed ):
    text = "\n".join( [ ORPHAN_RACHEL, "0 4 * * * /x/backup.sh", ORPHAN_TIBERIUS ] ) + "\n"
    assert inst.find_orphans( text, { "maria" } ) == [ ( 0, "rachel" ), ( 2, "tiberius" ) ]


def test_find_orphans_is_empty_when_everyone_is_rostered( bed ):
    assert inst.find_orphans( ORPHAN_RACHEL + "\n", { "rachel" } ) == []


# ── an unreadable roster is not an empty one ────────────────────────────────────────────────────

def test_an_unreadable_roster_removes_nothing_and_exits_zero( bed, monkeypatch ):
    """
    The fail-safe that keeps a permissions hiccup from sweeping the fleet one seat per boot.
    "I could not read who is rostered" must never be spelled the same way as "nobody is rostered".
    """
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )

    def unreadable( *a, **kw ):
        raise PermissionError( "roster locked" )

    monkeypatch.setattr( inst, "parse_roster", unreadable )
    code, report = run( bed )

    assert code == 1
    assert ORPHAN_RACHEL in crontab_text( bed )
    assert any( "never be mistaken for an empty one" in l for l in report )

    argv = [ "--roster", str( bed[ "roster" ] ), "--crontab-file", str( bed[ "crontab" ] ) ]
    assert inst.main( argv ) == 0


def test_an_empty_roster_removes_nothing( bed ):
    bed[ "roster" ].write_text( "# everybody went home\n", encoding="utf-8" )
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )

    code, _report = run( bed )

    assert code == 0
    assert ORPHAN_RACHEL in crontab_text( bed )


def test_an_unreadable_crontab_removes_nothing_and_exits_zero( bed, monkeypatch ):
    monkeypatch.setattr( inst, "read_crontab", lambda crontab_file=None: None )
    argv = [ "--roster", str( bed[ "roster" ] ), "--crontab-file", str( bed[ "crontab" ] ) ]
    assert inst.main( argv ) == 0
    assert not bed[ "crontab" ].exists()


# ── dry run ─────────────────────────────────────────────────────────────────────────────────────

def test_dry_run_names_the_removal_and_writes_nothing( bed ):
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )
    code, report = run( bed, dry_run=True )

    assert code == 0
    assert ORPHAN_RACHEL in crontab_text( bed )
    assert any( "WOULD remove the tick line for rachel" in l for l in report )
    assert bed[ "announced" ] == []


# ── a write that does not take is never reported as one ─────────────────────────────────────────

def test_a_crontab_that_cannot_be_read_back_after_the_write_is_an_error( bed, monkeypatch ):
    reads = []

    def read_once_then_blind( crontab_file=None ):
        reads.append( 1 )
        return ORPHAN_RACHEL + "\n" if len( reads ) == 1 else None

    monkeypatch.setattr( inst, "read_crontab", read_once_then_blind )
    code, report = run( bed )

    assert code == 2
    assert any( "could not read it back" in l for l in report )


def test_a_line_that_did_not_land_is_reported_not_claimed( bed, monkeypatch ):
    """The install is only claimed after the line is read back — never because the write returned."""
    monkeypatch.setattr( inst, "read_crontab", lambda crontab_file=None: "" )
    code, report = run( bed )

    assert code == 2
    assert any( "and it is not there" in l for l in report )
    assert not any( "INSTALLED for" in l for l in report )


def test_a_removal_that_did_not_take_is_not_announced( bed, monkeypatch ):
    """A removal is announced only after it is confirmed gone."""
    run( bed )                                        # every rostered manager now has a line
    stuck = crontab_text( bed ) + ORPHAN_RACHEL + "\n"   # ...and an orphan that will not go away
    monkeypatch.setattr( inst, "read_crontab", lambda crontab_file=None: stuck )

    code, report = run( bed )

    assert code == 2
    assert any( "it is still there" in l for l in report )
    assert bed[ "announced" ] == []


# ── the real crontab commands (never invoked against the live crontab) ──────────────────────────

class FakeProc:
    def __init__( self, returncode, stdout="", stderr="" ):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def test_read_crontab_shells_out_when_there_is_no_file_seam( monkeypatch ):
    monkeypatch.setattr( inst.subprocess, "run",
                         lambda *a, **kw: FakeProc( 0, stdout="0 4 * * * /x/backup.sh\n" ) )
    assert inst.read_crontab() == "0 4 * * * /x/backup.sh\n"


def test_no_crontab_for_this_user_is_an_empty_crontab_not_an_unreadable_one( monkeypatch ):
    monkeypatch.setattr( inst.subprocess, "run",
                         lambda *a, **kw: FakeProc( 1, stderr="no crontab for rruiz" ) )
    assert inst.read_crontab() == ""


def test_a_genuinely_unreadable_crontab_returns_none( monkeypatch ):
    monkeypatch.setattr( inst.subprocess, "run",
                         lambda *a, **kw: FakeProc( 1, stderr="crontab: permission denied" ) )
    assert inst.read_crontab() is None


def test_read_crontab_with_a_missing_seam_file_is_empty( tmp_path ):
    assert inst.read_crontab( tmp_path / "nope.txt" ) == ""


def test_write_crontab_shells_out_when_there_is_no_file_seam( monkeypatch ):
    monkeypatch.setattr( inst.subprocess, "run", lambda *a, **kw: FakeProc( 0 ) )
    assert inst.write_crontab( "x\n" ) is True


def test_a_crontab_command_that_refuses_the_write_is_reported( monkeypatch, capsys ):
    monkeypatch.setattr( inst.subprocess, "run", lambda *a, **kw: FakeProc( 1, stderr="errors in crontab file" ) )
    assert inst.write_crontab( "x\n" ) is False
    assert "crontab refused the write" in capsys.readouterr().err


# ── odds and ends the guards depend on ──────────────────────────────────────────────────────────

def test_an_unparseable_neighbour_does_not_stop_the_offset_scan():
    """A malformed line must not stop a manager getting a monitor."""
    text = ( "not-a-minute * * * * /x/tick.sh # slot-a-11112222\n"
             "5,15 * * * * /x/tick.sh # slot-b-22223333\n" )
    assert inst.taken_offsets( text ) == { 5 }


def test_a_roster_value_can_be_unquoted( tmp_path ):
    roster = tmp_path / "r.env"
    roster.write_text( "COSA_VOICE_MANAGERS__LUPIN=Sam\n", encoding="utf-8" )
    assert [ n for n, _p in inst.parse_roster( roster ) ] == [ "Sam" ]


def test_a_roster_line_that_is_not_a_manager_key_is_skipped( tmp_path ):
    roster = tmp_path / "r.env"
    roster.write_text( "SOMETHING_ELSE=1\nCOSA_VOICE_MANAGERS__LUPIN=\"Sam,,Sam\"\n", encoding="utf-8" )
    assert [ n for n, _p in inst.parse_roster( roster ) ] == [ "Sam" ]


def test_main_contains_an_unexpected_exception( bed, monkeypatch, capsys ):
    """A monitor installer must not be the reason a session fails to boot — not even by crashing."""
    def explode( **kw ):
        raise RuntimeError( "something nobody predicted" )

    monkeypatch.setattr( inst, "reconcile", explode )
    argv = [ "--roster", str( bed[ "roster" ] ), "--crontab-file", str( bed[ "crontab" ] ) ]

    assert inst.main( argv ) == 0
    assert inst.main( argv + [ "--strict" ] ) == 1
    assert "raised and was contained here" in capsys.readouterr().err


def test_a_removal_is_shouted_on_stderr_not_whispered_on_stdout( bed, monkeypatch, capsys ):
    """The report line is the record that stands when the notification server is down."""
    bed[ "crontab" ].write_text( ORPHAN_RACHEL + "\n", encoding="utf-8" )
    monkeypatch.setattr( inst, "http_notify", lambda key: False )

    inst.main( [ "--roster", str( bed[ "roster" ] ), "--crontab-file", str( bed[ "crontab" ] ),
                 "--log-dir", str( bed[ "log_dir" ] ), "--tick", str( bed[ "tick" ] ) ] )

    assert "TICK INSTALL REMOVED: rachel" in capsys.readouterr().err


if __name__ == "__main__":
    sys.exit( pytest.main( [ __file__, "-q" ] ) )


# ── the shared crontab lock (Mr. Radio 🦉, reviewing feeec70, 2026-09-23) ───────────────────────
#
# This script's read-modify-write races last_call.py, which writes the same crontab on its own
# schedule. 🔴 THESE TESTS WERE ADDED AFTER A SURVIVING MUTANT: replacing the lock with a plain
# nullcontext passed the entire suite, because nothing asserted the lock was taken at all.

def test_the_real_crontab_is_locked_and_a_test_file_is_not():
    import contextlib
    from pathlib import Path as _Path

    # The lock guards THE crontab. A --crontab-file is per-tmpdir and has no second writer, so
    # locking it would serialize the suite against one global lock file for no gain.
    assert isinstance( inst._crontab_lock_for( _Path( "/tmp/x" ) ), contextlib.nullcontext )
    assert not isinstance( inst._crontab_lock_for( None ), contextlib.nullcontext )


def test_a_held_lock_aborts_the_reconcile_instead_of_writing_over_it( bed, monkeypatch ):
    import crontab_lock as cl

    def refuse( *_a, **_k ):
        raise cl.CrontabLockTimeout( "another process has held it for more than 10s" )

    monkeypatch.setattr( inst, "_crontab_lock_for", refuse )
    code, report = run( bed )
    assert code == 2
    assert any( "lock" in line.lower() or "mid-edit" in line for line in report ), report
    # And nothing was written: aborting is the point, falling through is the race with extra steps.
    assert not bed[ "crontab" ].exists()


def test_the_installer_and_last_call_share_one_lock_function():
    # Two copies of a lock that disagree about the file are not a lock — they are two processes
    # each holding their own and taking turns to feel safe.
    import crontab_lock as cl
    import last_call as lc
    assert inst.crontab_lock is cl.crontab_lock
    assert lc.crontab_lock   is cl.crontab_lock


# ── the job runner (Rick, 2026-11-14, decision row 317d5101: "Host via job runner") ───────────────

def make_runner( tmp_path, executable=True ):
    """A fake Lupin checkout whose src/scripts/cron-job.sh exists, executable or not."""
    root   = tmp_path / "lupin"
    script = root / "src" / "scripts" / "cron-job.sh"
    script.parent.mkdir( parents=True )
    script.write_text( "#!/bin/sh\n", encoding="utf-8" )
    script.chmod( 0o755 if executable else 0o644 )
    return root, script


def test_default_runner_is_lupins_cron_job_script_when_it_is_executable( tmp_path ):
    root, script = make_runner( tmp_path )
    assert inst.default_runner( { "LUPIN_ROOT": str( root ) } ) == script


def test_default_runner_is_none_when_the_script_is_not_executable( tmp_path ):
    root, _script = make_runner( tmp_path, executable=False )
    assert inst.default_runner( { "LUPIN_ROOT": str( root ) } ) is None


def test_default_runner_is_none_without_lupin_root():
    assert inst.default_runner( {} ) is None


def test_the_runner_variable_wins_over_lupin_root( tmp_path ):
    root, _script = make_runner( tmp_path )
    other         = tmp_path / "other-runner.sh"
    assert inst.default_runner( { "LUPIN_ROOT": str( root ), inst.RUNNER_ENV: str( other ) } ) == other


def test_an_empty_runner_variable_opts_out( tmp_path ):
    root, _script = make_runner( tmp_path )
    assert inst.default_runner( { "LUPIN_ROOT": str( root ), inst.RUNNER_ENV: "" } ) is None


def test_a_line_with_a_runner_runs_the_tick_through_it( bed, tmp_path ):
    runner = tmp_path / "cron-job.sh"
    line   = inst.build_line( "fleet", bed[ "tick" ], bed[ "log_dir" ], runner=runner )
    assert f" * * * * {runner} context-tick cron -- {bed[ 'tick' ]} >> " in line
    assert line.endswith( "# slot-fleet-" + inst.slot_for_key( "fleet" )[ 1 ] )


def test_a_line_without_a_runner_runs_the_tick_directly( bed ):
    line = inst.build_line( "fleet", bed[ "tick" ], bed[ "log_dir" ] )
    assert f" * * * * {bed[ 'tick' ]} >> " in line
    assert "context-tick cron" not in line


def test_a_first_install_with_a_runner_writes_the_runner_line( bed, tmp_path ):
    runner = tmp_path / "cron-job.sh"
    code, _report = run( bed, runner=runner )
    lines = tick_lines( bed )
    assert code == 0 and len( lines ) == 1
    assert f"{runner} context-tick cron -- {bed[ 'tick' ]}" in lines[ 0 ]


def test_an_old_direct_line_is_kept_and_reported_not_rewritten( bed, tmp_path ):
    old = inst.build_line( "fleet", bed[ "tick" ], bed[ "log_dir" ] ) + "\n"
    bed[ "crontab" ].write_text( old, encoding="utf-8" )
    code, report = run( bed, runner=tmp_path / "cron-job.sh" )
    assert code == 0
    assert bed[ "crontab" ].read_text( encoding="utf-8" ) == old
    assert any( "does not run through the job runner" in r and "# slot-fleet-" in r for r in report )


def test_a_line_already_on_the_runner_is_not_reported( bed, tmp_path ):
    runner = tmp_path / "cron-job.sh"
    bed[ "crontab" ].write_text( inst.build_line( "fleet", bed[ "tick" ], bed[ "log_dir" ], runner=runner ) + "\n",
                                 encoding="utf-8" )
    _code, report = run( bed, runner=runner )
    assert not any( "does not run through the job runner" in r for r in report )


def test_no_runner_means_no_report_about_an_old_line( bed ):
    bed[ "crontab" ].write_text( inst.build_line( "fleet", bed[ "tick" ], bed[ "log_dir" ] ) + "\n", encoding="utf-8" )
    _code, report = run( bed )
    assert not any( "does not run through the job runner" in r for r in report )


def main_args( bed, *extra ):
    return [ "--roster", str( bed[ "roster" ] ), "--tick", str( bed[ "tick" ] ), "--log-dir", str( bed[ "log_dir" ] ),
             "--crontab-file", str( bed[ "crontab" ] ), "--no-announce", "--strict", *extra ]


def test_main_uses_lupins_runner_by_default( bed, tmp_path, monkeypatch ):
    root, script = make_runner( tmp_path )
    monkeypatch.delenv( inst.RUNNER_ENV, raising=False )
    monkeypatch.setenv( "LUPIN_ROOT", str( root ) )
    assert inst.main( main_args( bed ) ) == 0
    assert f"{script} context-tick cron -- " in tick_lines( bed )[ 0 ]


def test_main_no_runner_flag_runs_the_tick_directly( bed, tmp_path, monkeypatch ):
    root, _script = make_runner( tmp_path )
    monkeypatch.setenv( "LUPIN_ROOT", str( root ) )
    assert inst.main( main_args( bed, "--no-runner" ) ) == 0
    assert "context-tick cron" not in tick_lines( bed )[ 0 ]


def test_main_runner_flag_names_the_runner( bed, tmp_path, monkeypatch ):
    monkeypatch.delenv( "LUPIN_ROOT", raising=False )
    runner = tmp_path / "my-runner.sh"
    assert inst.main( main_args( bed, "--runner", str( runner ) ) ) == 0
    assert f"{runner} context-tick cron -- " in tick_lines( bed )[ 0 ]


def test_a_runner_line_for_another_tick_path_is_not_reported( bed, tmp_path ):
    """A line already on the runner counts, even when its tick lives at another path (a worktree copy, say)."""
    runner = tmp_path / "cron-job.sh"
    other  = tmp_path / "elsewhere" / "context-pressure-tick.sh"
    bed[ "crontab" ].write_text( inst.build_line( "fleet", other, bed[ "log_dir" ], runner=runner ) + "\n", encoding="utf-8" )
    _code, report = run( bed, runner=runner )
    assert not any( "does not run through the job runner" in r for r in report )


# ── a session pinned to a seat worktree (Cheech's review of row acb17a2a) ──────────────────────────

def test_a_worktree_lupin_root_resolves_the_runner_in_the_main_checkout( tmp_path ):
    main, script = make_runner( tmp_path )
    seat         = main / ".claude" / "worktrees" / "seat-1"
    seat.mkdir( parents=True )
    got = inst.default_runner( { "LUPIN_ROOT": str( seat ) }, common_dir=lambda p: main / ".git" )
    assert got == script


def test_a_worktree_lupin_root_that_git_cannot_place_gives_no_runner( tmp_path ):
    seat   = tmp_path / "lupin" / ".claude" / "worktrees" / "seat-1"
    script = seat / "src" / "scripts" / "cron-job.sh"
    script.parent.mkdir( parents=True )
    script.write_text( "#!/bin/sh\n", encoding="utf-8" )
    script.chmod( 0o755 )
    assert inst.default_runner( { "LUPIN_ROOT": str( seat ) }, common_dir=lambda p: None ) is None


def test_under_worktree_needs_the_two_components_together( tmp_path ):
    assert inst.under_worktree( tmp_path / "lupin" / ".claude" / "worktrees" / "x" / "cron-job.sh" )
    assert not inst.under_worktree( tmp_path / "worktrees" / "cron-job.sh" )
    assert not inst.under_worktree( tmp_path / ".claude" / "cron-job.sh" )


def test_main_refuses_a_runner_inside_a_worktree_and_runs_the_tick_directly( bed, tmp_path, capsys ):
    runner = tmp_path / "lupin" / ".claude" / "worktrees" / "seat-1" / "src" / "scripts" / "cron-job.sh"
    assert inst.main( main_args( bed, "--runner", str( runner ) ) ) == 0
    assert "context-tick cron" not in tick_lines( bed )[ 0 ]
    assert "refusing the runner" in capsys.readouterr().err


def test_git_common_dir_names_the_main_checkouts_git_directory():
    """Run from this repo, main checkout or worktree alike: the shared .git sits in the main checkout."""
    common = inst.git_common_dir( Path( __file__ ).resolve().parent )
    assert common is not None and common.name == ".git"
    assert ( common.parent / "workflow" / "scripts" / "install_context_pressure_tick.py" ).is_file()
    assert not inst.under_worktree( common )


def test_git_common_dir_outside_a_checkout_is_none( tmp_path ):
    assert inst.git_common_dir( tmp_path ) is None
