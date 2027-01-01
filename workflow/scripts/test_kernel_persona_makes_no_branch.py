"""
A kernel persona makes no local branch (kernel port, AP7).

Every line under `workflow/**/*.md` that holds one of the branch-making forms is listed here and
marked. A new such line fails this test until someone marks it, and a persona step must carry the
kernel persona's pointer in its own section.
"""
import re
from pathlib import Path

WORKFLOW = Path( __file__ ).resolve().parents[ 1 ]
HOME     = "worktree-lifecycle.md"
POINTER  = "*A kernel persona makes no branch*"
PUBLISH  = "git push origin HEAD:refs/heads/<name>"
KNOWS    = "`LUPIN_PERSONA_ID` is set"

# `git branch` followed by a name or by -c/-C/-m/-M makes or moves one; -d, -D and --list do not.
FORMS = re.compile( r"checkout +-[bB]\b|switch +(-c|-C|--create)\b|worktree add +-b\b|git branch(?![/\w]| +(-d|-D|--))" )

# ( file, a substring of the line, mark )
LINES = [
    ( "branch-pr-and-merge.md", "git checkout -b [new-branch-name]",       "persona step" ),
    ( "session-end.md",         "The fix is one `git branch` command",     "persona step" ),
    ( "worktree-lifecycle.md",  "git branch <name> salvage/",              "advice to a person" ),
    ( "branch-pr-and-merge.md", "outside `refs/heads`, so `git branch`",   "history" ),
    ( "worktree-lifecycle.md",  "`git branch -m` bypasses the hook",       "history" ),
]


def find_branch_lines():
    """Return ( file, line ) for every markdown line under workflow/ that holds a form."""
    return [ ( str( path.relative_to( WORKFLOW ) ), line )
             for path in sorted( WORKFLOW.rglob( "*.md" ) )
             for line in path.read_text().splitlines() if FORMS.search( line ) ]


def test_every_branch_making_line_is_listed_and_marked():
    found    = find_branch_lines()
    unlisted = [ hit for hit in found if not any( hit[ 0 ] == f and s in hit[ 1 ] for f, s, _ in LINES ) ]
    stale    = [ row for row in LINES if not any( row[ 0 ] == f and row[ 1 ] in line for f, line in found ) ]
    assert not unlisted, unlisted
    assert not [ row for row in stale if row[ 2 ] == "persona step" ], stale


def test_each_persona_step_carries_the_pointer_in_its_own_section():
    for name, fragment, mark in LINES:
        if mark != "persona step": continue
        sections = re.split( r"(?m)^(?=#{2,3} )", ( WORKFLOW / name ).read_text() )
        holding  = [ s for s in sections if fragment in s ]
        assert len( holding ) == 1, ( name, fragment )
        assert POINTER in holding[ 0 ], ( name, fragment )


def test_the_push_phrase_and_the_way_to_know_stand_once_in_the_home_section():
    texts = { str( p.relative_to( WORKFLOW ) ) : p.read_text() for p in WORKFLOW.rglob( "*.md" ) }
    for phrase in ( PUBLISH, KNOWS ):
        assert { n : t.count( phrase ) for n, t in texts.items() if phrase in t } == { HOME : 1 }, phrase
    assert "### A kernel persona makes no branch" in texts[ HOME ]


def test_a_kernel_persona_publishes_on_the_users_own_word_only():
    """A push to origin is the user's word alone; a manager passes it on and does not give it."""
    home = ( WORKFLOW / HOME ).read_text()
    assert "only on the user's own word, which its manager asks for and passes on" in home
    for path in [ *WORKFLOW.rglob( "*.md" ), *( WORKFLOW.parent / "docs" / "version-history" ).rglob( "*.md" ) ]:
        assert "on its manager's word" not in " ".join( path.read_text().split() ), path
