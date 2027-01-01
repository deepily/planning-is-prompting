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

    Ensures:
        - returns { group: { skill name: workflow file name } }.

    Raises:
        - ValueError when a key appears twice.
    """
    return yaml.load( LIST_PATH.read_text( encoding="utf-8" ), Loader=UniqueKeyLoader )


SKILLS = [ ( group, name, workflow ) for group, skills in read_skills_list().items() for name, workflow in skills.items() ]
NAMES  = [ name for _, name, _ in SKILLS ]


def test_groups_are_the_four():
    """The list holds the four groups and no other; each has at least one skill."""
    listed = read_skills_list()
    assert set( listed ) == GROUPS
    assert all( listed.values() )


def test_no_skill_is_in_two_groups():
    """A skill's folder is named by the skill alone, so a name appears once."""
    assert sorted( NAMES ) == sorted( set( NAMES ) )


@pytest.mark.parametrize( "group, name, workflow", SKILLS, ids=NAMES )
def test_names_are_one_part_of_a_path_and_the_workflow_exists( group, name, workflow ):
    """Neither name can leave its folder, and the workflow is a file under `workflow/`."""
    for part in ( name, workflow ):
        assert NAME.fullmatch( part ) and ".." not in part, f"{part!r} is not one part of a path"
    assert ( WORKFLOW / workflow ).is_file(), f"{name}: workflow/{workflow} does not exist"


@pytest.mark.parametrize( "name", NAMES )
def test_template_has_frontmatter_and_only_the_five_tokens( name ):
    """The template exists, names itself, says when to use it, and holds no token a reader cannot fill."""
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
