# Version history: workflow/SKILLS.yaml and its skill templates

Newest entry first; add new entries at the top of the list below.

---

## Version history
**v+** (2027.01.01, Krishna for María, the kernel port, as-built review of AP2) - The `plan-kiss` template carries the payload of `.claude/commands/plan-kiss.md` word for word, and the test fails when the two differ. `plan-push` says to run it on yourself when it is said to you; `plan-test-harness-update` says git history; the test's docstrings have their headings.\n\n**v+** (2027.01.01, Krishna for María, the kernel port, AP2) - New: `workflow/slash-command-templates/<skill name>-template.md` is the `SKILL.md` of each listed skill; `workflow/scripts/test_skills_list.py` checks each one. Not yet tried in a consuming project: that is the kernel's Bootstrap-1.

**v+** (2027.01.01, Krishna for María, the kernel port, AP1) - New: `workflow/SKILLS.yaml` lists the skills a kernel persona is given, in four groups, with the workflow file of each. `workflow/scripts/test_skills_list.py` checks it. Not yet tried in a consuming project: that is the kernel's Bootstrap-1.
