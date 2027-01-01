# Global Configuration

`global/CLAUDE.md` is the source of the text a kernel persona is given, whole. It is no longer a snapshot. The kernel reads it from this repository at the commit it has pinned, so an edit reaches a kernel persona when the pin moves.

## Checked against the deployed copy

The deployed copy is `~/.claude/CLAUDE.md`. `workflow/scripts/doc_deploy_parity.py` compares the two, and `workflow/scripts/test_doc_deploy_parity_live.py` asserts that their bytes are equal, or that all three of its lists are empty (drifted, only in the source, only in the deployed copy). Where there is no deployed copy the test is skipped.

## Using it as your own global config

```bash
# Back up your existing config first, if you have one
mv ~/.claude/CLAUDE.md ~/.claude/CLAUDE.md.backup

cp planning-is-prompting/global/CLAUDE.md ~/.claude/CLAUDE.md
```

It is a real configuration, not a blank one: edit your copy to your own preferences. The template with placeholders is `workflow/claude-config-global.md`.
