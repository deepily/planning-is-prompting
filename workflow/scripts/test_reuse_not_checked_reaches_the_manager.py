#!/usr/bin/env python3
"""
test_reuse_not_checked_reaches_the_manager.py — a reuse lookup that could not run is reported, not passed over.

Run:

    python3 -m pytest $PLANNING_IS_PROMPTING_ROOT/workflow/scripts/test_reuse_not_checked_reaches_the_manager.py -q

Row 13eaa733. The reuse check has no code in this repository: it is an instruction to review
seats, so these tests pin the instruction. They prove the text is there and consistent, not
that a seat obeys it.
"""

import pathlib

ROOT       = pathlib.Path( __file__ ).resolve().parents[ 2 ]
REVIEW     = ( ROOT / "workflow" / "plan-review.md" ).read_text( encoding="utf-8" )
CASCADE    = ( ROOT / "workflow" / "plan-review-cascaded.md" ).read_text( encoding="utf-8" )
SETUP_DOC  = "workflow/code-health-onboarding.md"
STATUSES   = ( "NOT_LUPIN_TREE", "KEY_UNREADABLE", "INDEX_STALE", "TOOLS_ABSENT" )


def _between( text, start, end ):
    """
    Cut one part of a document.

    Requires:
        - start occurs in text, and end occurs after it
    Ensures:
        - returns the text from start up to end
    Raises:
        - ValueError when either marker is missing
    """
    first = text.index( start )
    return text[ first : text.index( end, first + len( start ) ) ]


def test_the_pasted_prompt_carries_the_notice():
    prompt = _between( REVIEW, "do a REUSE PRE-PASS.", "DO NOT fix anything yet." )
    for status in STATUSES: assert status in prompt, status
    assert "REUSE NOT CHECKED ::" in prompt
    assert 'not "no duplicates found"' in prompt
    assert SETUP_DOC in prompt


def test_section_four_names_each_cause_and_forbids_a_clean_reading():
    part = _between( REVIEW, "**When the lookup could not check reuse**", "**The outcome line**" )
    for status in STATUSES: assert f"| `{status}`" in part, status
    assert "Never write that no duplicates were found" in part
    assert SETUP_DOC in part
    assert "requested the review" in part


def test_a_covered_repository_is_unchanged():
    part = _between( REVIEW, "**When the lookup could not check reuse**", "**The outcome line**" )
    assert "A repository the tools do cover gets none of this" in part


def test_the_cascade_manager_tells_the_requesting_manager():
    part = _between( CASCADE, "### 6.6 Reuse could not be checked", "## Step 7: Escalation to User" )
    assert "tell the manager who requested the review" in part
    assert "does not mean there are no duplicates" in part
    assert SETUP_DOC in part


def test_seats_report_it_and_the_summary_lists_it():
    assert "REUSE NOT CHECKED" in _between( CASCADE, "## Step 4: Assign Roles", "### User-tap reviewer override" )
    assert "REUSE NOT CHECKED" in _between( CASCADE, "## Step 8: End-of-Pipeline Summary", "## Step 9:" )


def test_the_notice_cannot_be_read_as_a_checker_line():
    notices = [ line.strip() for line in REVIEW.splitlines() if line.strip().startswith( "REUSE NOT CHECKED ::" ) ]
    assert len( notices ) == 2
    for line in notices: assert not line.startswith( ( "REUSE-OUTCOME", "RULING", "SEARCHED" ) )


def test_the_setup_workflow_pointed_to_exists():
    assert ( ROOT / SETUP_DOC ).is_file()
