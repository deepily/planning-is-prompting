# Code Conventions

**Purpose**: write down the design and style conventions that built code is checked against, so a reviewer can rule on each one.

**When to use**: writing code; reviewing a finished build (the as-built review in `swe-team-roles.md` § Reviewer).

**Key activities**: name methods and state fields by the two naming rules · follow the code style · at review, record a pass or the violations for every row, with the check that would have caught one.

A project's own `CLAUDE.md` may override any of these. Where it does, it wins.

---

## 1. Naming

| Id | Convention | Passes | Fails | How to check |
|---|---|---|---|---|
| `N1` | A method or function name is a verb and a noun: what it does, to what | `load_manifest`, `validate_row` | `manifest`, `validation` | List every definition the diff adds, then read each name |
| `N2` | A state field is named as a description of the state it records | `is_ready`, `has_failed` | `ready_check`, `failure` | List every field the diff adds, pick the ones that record a state, then read each name |

## 2. Style

These restate the global code style (`~/.claude/CLAUDE.md` § Code Style), which holds the examples.

| Id | Convention | How to check |
|---|---|---|
| `S1` | Imports are grouped: standard library, third party, local | Read the import block of each changed file |
| `S2` | Indentation is 4 spaces, no tabs | Search the changed files for a tab at the start of a line |
| `S3` | Python: `snake_case` functions and methods, `PascalCase` classes, `UPPER_SNAKE_CASE` constants. JavaScript and TypeScript: `camelCase` variables and functions, `PascalCase` classes, `UPPER_SNAKE_CASE` constants | List the added names |
| `S4` | Every function and method has a Design by Contract docstring (Requires, Ensures, Raises). What goes in it: `docstring-content.md` | Parse the file and list definitions with no docstring, or none of the three headings |
| `S5` | Catch specific exceptions, and put context in the message | Search for `except:` and `except Exception` |
| `S6` | Structured agent responses use XML tags | Read any response format the diff adds |
| `S7` | Equals signs are vertically aligned within a block of assignments | Read each block of two or more assignments |
| `S8` | Spaces inside parentheses and square brackets | Search for `(` or `[` followed directly by a non-space, non-closing character |
| `S9` | A simple, short conditional is written on one line | Read each added `if` with a one-statement body |
| `S10` | Colons are vertically aligned in multi-line dictionaries | Read each multi-line dictionary |
| `S11` | No defensive `getattr()` with a fallback | Search for `getattr(` |

---

## Related

- `swe-team-roles.md` § Reviewer: the as-built review that checks these.
- `docstring-content.md`: what a docstring keeps and what it drops.
- Version history: `docs/version-history/code-conventions.md`.
