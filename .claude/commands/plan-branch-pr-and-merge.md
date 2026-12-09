# Branch PR and Merge Workflow for Planning-is-Prompting Project

**Project**: Planning is Prompting
**Prefix**: `[PLAN]`
**Version**: 1.0

---

> **Note**: This command's canonical workflow uses cosa-voice notifications and has destructive-or-shared-state gates (push, merge, force-push). In conversation mode (`get_session_info().conversation_mode_active=true`), each gate is a voice gate. The **TTS Brevity Mandate** applies — speak the PR title only, full body and diff stats stay in `abstract` and the terminal reply. Destructive operations require explicit voice confirmation, never silent default. See `planning-is-prompting/workflow/cosa-voice-integration.md` §Conversation Mode for full rules.

---

## Instructions to Claude

**On every invocation of this command:**

1. **Must use the following project-specific configuration**:
   - **[SHORT_PROJECT_PREFIX]**: `[PLAN]`
   - **History file**: /mnt/DATA01/include/www.deepily.ai/projects/planning-is-prompting/history.md
   - **TODO file**: /mnt/DATA01/include/www.deepily.ai/projects/planning-is-prompting/TODO.md
   - **README file**: /mnt/DATA01/include/www.deepily.ai/projects/planning-is-prompting/README.md
   - **Base branch**: main
   - **Branch naming pattern**: `wip-v{version}-{date}-{description}`
   - Never proceed without these parameters

2. **Must read the canonical workflow document**:
   - Location: planning-is-prompting → workflow/branch-pr-and-merge.md
   - This is the only authoritative source for all branch completion steps
   - Never proceed without reading this document in full
   - The canonical workflow contains: Documentation surface check, branch state audit, test verification, PR description generation, and PR creation. It also contains post-merge sync, keeping the merged branch (never deleted, never asked), the version tag and release package (offered on every run, right after the merge, in merge order, never the next day), and next branch creation

3. **Must execute the complete branch PR and merge workflow**:
   - Execute every step of `planning-is-prompting/workflow/branch-pr-and-merge.md`, in order, first to last, exactly as described
   - Never skip any steps (including notifications or verification checks)
   - Never substitute a shortened or summarized version
   - Never merge without user confirmation
   - Follow the workflow exactly as documented using the configuration parameters from instruction 1

---

## Usage

```bash
/plan-branch-pr-and-merge
```

Invoked when ready to complete a feature branch, create a PR, and transition to the next development branch.

---

## Notes

This slash command is a **reference wrapper** that reads the canonical workflow document on every invocation. This ensures:
- Always up-to-date implementation when canonical doc is improved
- Single source of truth for the branch completion workflow
- Demonstrates the workflow pattern for other projects
- This file serves as a working example for other repos
