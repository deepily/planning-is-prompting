"""
Checks `workflow/SKILLS.yaml` and the templates of the skills it lists.

The list maps each group to its skills and their workflow files. A reader renders a skill's
`SKILL.md` from `workflow/slash-command-templates/<name>-template.md` and copies the workflow
beside it, so a missing file or an unknown token is only found when a persona starts.
"""
import re
from pathlib import Path

import pytest
import yaml

WORKFLOW  = Path( __file__ ).resolve().parents[ 1 ]
LIST_PATH = WORKFLOW / "SKILLS.yaml"
TEMPLATES = WORKFLOW / "slash-command-templates"
COMMANDS  = WORKFLOW.parent / ".claude" / "commands"

GROUPS = { "session", "planning", "doing", "talking" }
TOKENS = { "SHORT_PROJECT_PREFIX", "WORKING_DIRECTORY", "HISTORY_FILE", "TODO_FILE", "PLANNING_IS_PROMPTING_COMMIT" }
NAME   = re.compile( r"[A-Za-z0-9][A-Za-z0-9._-]*" )


class UniqueKeyLoader( yaml.SafeLoader ):
    """A YAML loader that refuses a repeated key, which `safe_load` would silently overwrite."""


def build_unique_mapping( loader, node ):
    """
    Build one mapping of the document.

    Requires:
        - node is a YAML mapping node.

    Ensures:
        - returns the mapping.

    Raises:
        - ValueError when a key appears twice.
    """
    keys = [ loader.construct_object( key ) for key, _ in node.value ]
    if len( keys ) != len( set( keys ) ): raise ValueError( f"repeated key in {keys}" )
    return loader.construct_mapping( node )


UniqueKeyLoader.add_constructor( yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, build_unique_mapping )


def read_skills_list():
    """
    Read the list.

    Requires:
        - `LIST_PATH` is a YAML file.

    Ensures:
        - returns { group: { skill name: workflow file name } }.

    Raises:
        - ValueError when a key appears twice.
    """
    return yaml.load( LIST_PATH.read_text( encoding="utf-8" ), Loader=UniqueKeyLoader )


SKILLS = [ ( group, name, workflow ) for group, skills in read_skills_list().items() for name, workflow in skills.items() ]
NAMES  = [ name for _, name, _ in SKILLS ]


def test_groups_are_the_four():
    """
    The list holds the four groups and no other.

    Requires:
        - the list parses.

    Ensures:
        - passes when the groups are the four and each has at least one skill.

    Raises:
        - AssertionError otherwise.
    """
    listed = read_skills_list()
    assert set( listed ) == GROUPS
    assert all( listed.values() )


def test_no_skill_is_in_two_groups():
    """
    A skill's folder is named by the skill alone, so a name appears once.

    Requires:
        - `NAMES` holds every listed skill.

    Ensures:
        - passes when no name is listed twice.

    Raises:
        - AssertionError otherwise.
    """
    assert sorted( NAMES ) == sorted( set( NAMES ) )


@pytest.mark.parametrize( "group, name, workflow", SKILLS, ids=NAMES )
def test_names_are_one_part_of_a_path_and_the_workflow_exists( group, name, workflow ):
    """
    Neither name can leave its folder, and the workflow exists.

    Requires:
        - name and workflow come from one entry of the list.

    Ensures:
        - passes when both are one part of a path and the workflow is a file under `workflow/`.

    Raises:
        - AssertionError otherwise.
    """
    for part in ( name, workflow ):
        assert NAME.fullmatch( part ) and ".." not in part, f"{part!r} is not one part of a path"
    assert ( WORKFLOW / workflow ).is_file(), f"{name}: workflow/{workflow} does not exist"


@pytest.mark.parametrize( "name", NAMES )
def test_template_has_frontmatter_and_only_the_five_tokens( name ):
    """
    The template names itself, says when to use it, and holds no token a reader cannot fill.

    Requires:
        - name is a listed skill.

    Ensures:
        - passes when its template exists with that frontmatter and only the five tokens, and points at `WORKFLOW.md`.

    Raises:
        - AssertionError otherwise; yaml.YAMLError when the frontmatter is not YAML.
    """
    path = TEMPLATES / f"{name}-template.md"
    assert path.is_file(), f"{name}: no template"
    text = path.read_text( encoding="utf-8" )

    frontmatter = re.match( r"---\n(.*?)\n---\n", text, re.DOTALL )
    assert frontmatter, f"{name}: the template does not open with frontmatter"
    fields = yaml.safe_load( frontmatter[ 1 ] )
    assert fields[ "name" ] == name
    assert isinstance( fields.get( "description" ), str ) and fields[ "description" ].strip()

    unknown = set( re.findall( r"\{\{(.*?)\}\}", text ) ) - TOKENS
    assert not unknown, f"{name}: tokens no reader fills: {sorted( unknown )}"
    assert text.count( "{{" ) == len( re.findall( r"\{\{[A-Z_]+\}\}", text ) ), f"{name}: an unclosed or malformed token"
    assert "`WORKFLOW.md`" in text


def read_kiss_payload( path ):
    """
    Read the brevity mandate's payload.

    Requires:
        - path is a file.

    Ensures:
        - returns the text of the fenced block under the payload's heading.

    Raises:
        - ValueError when the file holds no such block.
    """
    found = re.search( r"^## The Payload \(delivered verbatim\)\n\n```\n(.*?)^```$", path.read_text( encoding="utf-8" ), re.DOTALL | re.MULTILINE )
    if not found: raise ValueError( f"{path}: no payload block" )
    return found[ 1 ]


def test_the_kiss_template_carries_the_commands_payload():
    """
    A persona is given no PiP command, so the template holds the payload it sends.

    Requires:
        - the command and the template exist.

    Ensures:
        - passes when the two payloads are the same text and it keeps the escape clause.

    Raises:
        - AssertionError otherwise; ValueError when either holds no payload.
    """
    payload = read_kiss_payload( TEMPLATES / "plan-kiss-template.md" )
    assert payload == read_kiss_payload( COMMANDS / "plan-kiss.md" )
    assert "ONLY WHEN ASKED" in payload
