"""
The PR-and-merge workflow never says the merged branch is deleted (Step 8, Rick 2026-11-29).

Three lines outside Step 8 went on saying it after the ruling (row bff9ae82). This reads the workflow
and its slash command one sentence at a time and fails on any sentence that names the merged branch
and speaks of deleting or removing it, other than the wordings in ALLOWED.
"""
import re
from pathlib import Path

import pytest

ROOT  = Path( __file__ ).resolve().parents[ 2 ]
FILES = [ ROOT / "workflow" / "branch-pr-and-merge.md",
          ROOT / ".claude" / "commands" / "plan-branch-pr-and-merge.md" ]

NAMES_MERGED = re.compile( r"\[old\]|\b(old|merged)\**[ -]+(`wip` )?branch\b", re.IGNORECASE )
REMOVAL      = re.compile( r"delet|remov", re.IGNORECASE )
COMMAND      = re.compile( r"(branch -[dD]|--delete|push origin :) *`?\[(old|branch-name)\]" )

# Wordings that deny the deletion, or that are about other branches. Cut out before the check.
ALLOWED = re.compile( r"never (be )?(deleted?|removed?)|auto-deleted?|"
                      r"remove the local branches that forked from the merged branch", re.IGNORECASE )


def find_offences( text ):
    """
    Find the sentences that say the merged branch is deleted.

    Requires:
        - text is a markdown document

    Ensures:
        - splits on line breaks, on the literal backslash-n inside a notify abstract, and on sentence ends
        - returns every piece that deletes the merged branch, by wording or by git command
    """
    pieces = re.split( r"\n|\\n|(?<=[.;]) ", text )
    return [ p.strip() for p in pieces
             if COMMAND.search( p )
             or ( NAMES_MERGED.search( p ) and REMOVAL.search( ALLOWED.sub( "", p ) ) ) ]


@pytest.mark.parametrize( "path", FILES, ids=lambda p: p.name )
def test_no_sentence_says_the_merged_branch_is_deleted( path ):
    """
    Ensures:
        - the live file holds no offending sentence
    """
    assert find_offences( path.read_text( encoding="utf-8" ) ) == []


@pytest.mark.parametrize( "line", [
    '- [ ] Step 1 printed "same tree" before `[old]` was deleted',
    r'abstract="**Tag**: created\n**Old branch**: Deleted\n**New branch**: x"',
    "✓ Old branch deleted (local + remote)",
    "The merged branch is removed after the tag.",
    "git branch -D [old]",
    "git push origin --delete [branch-name]",
] )
def test_the_check_catches_the_wording( line ):
    """
    Ensures:
        - each deleting wording or command is reported
    """
    assert find_offences( line ), line


@pytest.mark.parametrize( "line", [
    "Never delete the merged branch, local or remote, and never ask whether to.",
    "✓ Old branch kept (local + remote)",
    "git branch -D [branch]",
] )
def test_the_check_passes_the_rule_itself( line ):
    """
    Ensures:
        - keeping wordings are not reported
    """
    assert find_offences( line ) == []
