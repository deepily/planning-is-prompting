# Version history: workflow/code-health-onboarding.md

Newest entry first; add new entries at the top of the list below.

---

## Version History

**v0.5** (2026.12.14, Sam for María, store row `3837dfc1`) - Every "kernel run pending" and "not yet run" marker is replaced by "Kernel:" and "Trust-gate:" lines with receipts (Lupin commits and rows, the kernel repo's `BUILD.md`), and **Unverified** where no record was found. Added from the two runs: what a second clone needs decided (step 0); the onboarder's Python and blank settings (step 2); second-host mounts (steps 3 and 9); the Python commit check (step 4); the registry command reading the job switch (step 6); checking model-written docstrings twice (step 7); asking for outcome lines in the plan's review (step 8); the `docstring-presence` gate for Python (step 9); what the jobs need on a second host (step 10).

**v0.4** (2026.12.08, Sam for María, store row `93d62713`) - Four operator steps from the onboarding rehearsal (Lupin `io/tmp/2026.12.07-onboarding-rehearsal-findings.md`). Step 2 says to run from Lupin's main checkout, to read every `note:` line of the dry run (the host part's dry run too, in step 3), and to decide `reuse merge gate since` before listing the `reuse` gate; step 9 adds the gate when step 2 left it out. Step 0 gains the rule to confirm whose account a model transport bills, with the dev host's `agy` as the example.

**v0.3** (2026.12.05, Sam for María, store row `3837dfc1`) - Steps 3 and 6 filled from the kernel's plan steps A3 and A5: the Lupin commits that landed at `6ea5d44ad` (`aaad61428`, `e99e23308`, `9eda63844`) and Maya's runbook (Lupin `io/tmp/2026.12.05-uhw-reuse-a5-vm-host-runbook.md`). Step 3 gains an "On another host" procedure: commit the settings with `--part settings --switches off`, deploy, run `--part host` with `--no-hooks`, check the index layout builds, then the compose edit; it names the `model transport`, `index module base` and `index test dirs` settings. Step 6 gains the by-hand refresh with its exit codes, a purpose-line check by `writer_version`, and four controls, including that no tests are indexed. Each says which kernel items are landed and which are written but not yet run on the VM. Steps 7 to 10 stay pending.

**v0.2** (2026.12.05, Sam, store row `3837dfc1`) - Step 1 filled from the kernel's step A1 probe (Maya, Lupin `io/tmp/2026.12.05-uhw-reuse-a1-vm-probe.md`): ten probe questions, each with how to answer it and what the kernel found. Step 3 adds the Jev-key environment fix. Step 7 adds that the linter cannot see a missing docstring (count with `ast`) and that the backlog must be frozen on a named commit of the builder's checkout.

**v0.1** (2026.12.05, Sam for María, store row `3837dfc1`, Rick's request relayed by Mr. Radio) - First draft. Ten steps for onboarding a repository onto code health and reuse, with a new-repo path and an established-repo path. Built from lupin-mobile's onboarding (Lupin commits `34c4c0ade`, `7488550ac`, `a1349a811`, `c4b38a1c8`) and the kernel plan (Lupin row `b6f06600`). Steps 1, 3, 6, 7, 8, 9 and 10 are marked pending until the kernel run confirms them. Answers row `a38bc952`'s three questions on the plan-time check outside Lupin.
