#!/usr/bin/env python3
"""
test_as_built_review_is_required.py — a finished build is compared with its plan and the conventions.

Run:

    python3 -m pytest $PLANNING_IS_PROMPTING_ROOT/workflow/scripts/test_as_built_review_is_required.py -q

The as-built review is an instruction to seats, so these tests pin the instruction. They prove
the text is there and consistent, not that a reviewer obeys it.
"""

import pathlib

ROOT    = pathlib.Path( __file__ ).resolve().parents[ 2 ]
ROLES   = ( ROOT / "workflow" / "swe-team-roles.md" ).read_text( encoding="utf-8" )
POINTER = "workflow/code-conventions.md"


def _cut_section( name ):
    """
    Cut one role charter, as the spin-up slices it into a member's brief.

    Requires:
        - swe-team-roles.md has a "## <name>" heading
    Ensures:
        - returns the text from that heading to the next "## " heading
    Raises:
        - ValueError when the heading is missing
    """
    start = ROLES.index( f"\n## {name}\n" )
    return ROLES[ start : ROLES.index( "\n## ", start + 1 ) ]


def test_the_reviewer_charter_carries_the_whole_step():
    part = _cut_section( "Reviewer" )
    for needed in ( "As-built review", "AS-BUILT ::", "`met`, `deviated` or `missing`", "`file:line`",
                    "code-conventions.md", "No record, no pass verdict" ):
        assert needed in part, needed


def test_the_manager_gate_requires_the_record():
    assert "Reviewed includes the as-built record" in _cut_section( "Manager" )


def test_the_spin_up_doc_and_skill_say_the_same():
    for path in ( "workflow/swe-team-spin-up.md", ".claude/skills/spin-up-swe-team/SKILL.md" ):
        assert "as-built record" in ( ROOT / path ).read_text( encoding="utf-8" ), path


def test_the_conventions_name_both_naming_rules():
    text = ( ROOT / POINTER ).read_text( encoding="utf-8" )
    for needed in ( "| `N1` |", "verb and a noun", "| `N2` |", "`is_ready`, `has_failed`" ):
        assert needed in text, needed


def test_the_global_code_style_points_to_the_conventions():
    for path in ( "global/CLAUDE.md", "workflow/claude-config-global.md" ):
        text  = ( ROOT / path ).read_text( encoding="utf-8" )
        start = text.index( "## Code Style" )
        assert POINTER in text[ start : start + 600 ], path


def test_the_owner_is_stated_on_one_line():
    owners = [ line for line in _cut_section( "Reviewer" ).splitlines() if "**Run by:" in line ]
    assert len( owners ) == 1
    assert "the SWE Reviewer owns this check" in owners[ 0 ]
    assert "Interim" not in owners[ 0 ]


def test_the_cascade_hands_the_check_to_the_swe_reviewer():
    text = ( ROOT / "workflow" / "plan-review-cascaded.md" ).read_text( encoding="utf-8" )
    part = text[ text.index( "### 9.3 After the build" ) : text.index( "## Manager Behavior (detailed)" ) ]
    for needed in ( "no post-build stage", "SWE Reviewer", "swe-team-roles.md", "revision-handoff document" ):
        assert needed in part, needed


def test_a_build_outside_the_swe_crew_still_gets_a_reviewer():
    quote   = "a build done outside the SWE crew needs a reviewer named for it, someone who didn't write the code."
    cascade = ( ROOT / "workflow" / "plan-review-cascaded.md" ).read_text( encoding="utf-8" )
    for part in ( _cut_section( "Reviewer" ), cascade ):
        assert quote in part
        assert "The manager who accepts the build names that reviewer." in part
    assert "you name the reviewer who runs it" in _cut_section( "Manager" )
