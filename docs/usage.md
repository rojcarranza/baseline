# Usage

Every command, its exit codes and the 21 rules.

| Command | What it does |
| --- | --- |
| `baseline` | State of the project with its compliance figure, the two-line rule file summary, the README link |
| `baseline check [project]` | One line per rule, ending with the words of each fix, grouped by status and wrapped to the window in a terminal. Exit 1 when a gap exists. Changes nothing |
| `baseline compliance [project]` | How far the project is from every rule that applies, and what to do. Prints one line per rule, then one fix for each cause (`apply`: `baseline apply` writes it; `profile`: a fact for `.baseline/profile.json`, read from the project's files; `you`: the owner's decision or a change to the project), then the figure as N of M rules met and a percent rounded down, then the first step. Rules met are passes: a warning keeps the project below 100%, and a rule that is not yet applicable, or that a work project turns off, counts for nothing. Runs no lint or test and changes nothing. Exit 1 when a gap exists |
| `baseline apply [project]` | Writes and commits missing pieces on the current branch, or on a new `chore/baseline-setup` from the default branch or a detached head. Never pushes. In a work project it commits nothing: it writes the pieces and prints the command that commits every piece still uncommitted |
| `baseline gate [--stop] [project]` | The one run before a push. Refuses uncommitted changes, runs lint then the test entry on the committed tree, lists every failure, and on a pass writes a record for the tree that the push hook reads. A second run at the same tree passes at once. One run per working copy: a new run stops the older one in that copy, and `--stop` stops that copy's run and no other. A stopped run exits 1 and writes no record. Not on Windows. Exit 1 on a refusal or a failure |
| `baseline coverage [--base=<ref>] [project]` | Lists the lines the change adds or edits that no test runs, read from the profile's coverage file (see [Changed-line coverage](coverage.md)). Prints totals, never gates on them; when it cannot measure it prints a note and exits 0, as the gate does |
| `baseline lint [project]` | Runs every lint step in the profile, then the baseline's searches, the size check and the scanner, and lists every failure. Exit 1 when a finding is new or a listed count grew. With `--fix` it first splits doc lines that hold more than one sentence, in each doc that fails |
| `baseline doctor` | Tools and per-computer pieces, present or missing; in a work project, git, Python, the hook path, the Copilot guard and the project's linters |
| `baseline guard [--write]` | A work computer's Copilot `preToolUse` guard: says whether it is in place, and with `--write` writes it to `hooks/baseline-guard.json` in the Copilot folder and removes the copy earlier versions kept in its `settings.json`, keeping every other setting |
| `baseline commit-msg <file>` | The `commit-msg` hook's check: refuses a message whose first line does not start with a Jira key |
| `baseline push-check --commit=<sha> --ref=<ref> --remote-sha=<sha> [project]` | The pre-push hook's question: `work` or `personal` on the first line, then, for a work project, each refused branch name or commit subject the push adds |
| `baseline fleet [list \| add [folder]... \| remove <name or folder>...]` | Checks every project on this computer's watch list at its default branch as origin has it, one line each with its compliance figure and the short commit it checked, for the weekly audit; an empty or absent list says how to add one and exits 0. `add` and `remove` change the list and `list` shows it (see [Choosing the projects baseline watches](watch-list.md)). A project whose check fails to run shows as ERROR. Exit 1 when one is out of step, in error or not found |
| `baseline gated [repo]` | The gated projects, or one project's push-guard checks as JSON lines. Exit 1 when it is not gated |
| `baseline scan [project]` | The secret scanner. Never prints a value. A line that is not a secret takes the marker `baseline:allow-secret`; only you decide that |
| `baseline size [project]` | The size check: a warning from 900 lines, a failure for a file over 1,000 lines that is new, or any listed file that grew |
| `baseline tests [project]` | The test picker for a project's gate test entry, which runs only the tests the change reaches (see [The test picker](test-picker.md)); `--list` prints the choice and runs nothing, `--base=<ref>` names the branch to compare with, and it exits 1 when a run fails or the time budget runs out |
| `baseline proof-owner [--commit=<ref>] [project]` | Who owns the project's proof, `ci` or `local`, with the reason on one line; reads the pushed commit when `--commit` is given (see [Who owns the proof](proof-owner.md)) |
| `baseline readme` | Checks the README's seven rules against `rules/rules.json` |

Exit codes: 0 ok, 1 a gap or finding, 2 a usage error.

The 21 rules, in `rules/rules.json`, each with an owner, an enforcer and when it applies:

| # | Rule | Owner | Enforced by | When |
| --- | --- | --- | --- | --- |
| 1 | One rule file with a one-line pointer | project | check program | day 0 |
| 2 | The rule file stays small: 1,500 words at most, and every path it names exists | project | check program | day 0 |
| 3 | Direct pushes refused by a hook: a branch reaches origin only with a gate record for its tree | baseline | git hook | day 0 |
| 4 | The agent may not skip the push hook: no `git push --no-verify` | project | Claude Code | day 0 |
| 5 | Secrets never committed | baseline | gate | day 0 |
| 6 | No code file over 1,000 lines, a warning from 900 | baseline | gate | day 0 |
| 7 | Issue first, named branches: passes only where the baseline push hook runs | computer | guard, branch check by the baseline push hook | day 0 |
| 8 | GitHub settings: delete merged branches; public projects protect main | github | check reads; a change asks you | day 0 |
| 9 | Secrets live in Infisical | project | check program | first secret |
| 10 | Tests and lint in the gate | baseline | gate | first code |
| 11 | One quick-check command, `baseline gate`, named in the rule file | project | check program | first code |
| 12 | A test picker command, or `none: <reason>` | project | check program | first tests |
| 13 | A nightly full suite on main, or `none: <reason>` | project | check program | first tests |
| 14 | A vision file | project | reminder | about 30 merges |
| 15 | backpass settings | project | reminder | after 2 sessions |
| 16 | The gate's lint is `baseline lint`: every step runs, a linter for each language, today's findings listed | baseline | gate | first code |
| 17 | Only listed npm packages run install scripts | project | check program | first npm package |
| 18 | Unit tests apart from integration tests: a unit command with a time limit, and a nightly label | project | check program | first tests |
| 19 | Crew pushes run `baseline gate`, then `git push origin <branch>`: the rule file carries that line and no line starts a no-mistakes run | project | check program | day 0 |
| 20 | One proof owner per project: `local`, or `ci:<workflow>` that the files back | project | check program, git hook | day 0 |
| 21 | Every line a change adds or edits is run by a test, deleted, or marked `baseline:no-cover <reason>`: listed, never gated | project | check program, gate, the workflow's `baseline coverage` step | first tests |

A work project follows the work versions of rules 1, 4, 7, 8, 9, 14, 15, 19 and 21 in [Use at work](work.md).

## The compliance figure

The figure is the rules met over the rules that apply, written `N of M (P%)` with the percent rounded down.
A rule is met when it passes; a warning or a gap counts in M and not in N, and a rule not yet asked, or one a work project turns off, counts in neither.
At 100% nothing is left to do: a warning counts against the figure like a gap.
`baseline compliance` prints each rule, then one fix for each cause, who acts (`apply`, `profile` or `you`), and the figure.
