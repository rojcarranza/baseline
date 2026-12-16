# Contributing

Find or create the issue first, then name the branch `<type>/<short-topic>`.
Run `scripts/gate` for the tests and `baseline gate` before the one push.
A rule change edits `rules/rules.json`, then runs `bin/baseline readme --write`, then updates the tests' expected reports.
Keep the README and the pages under `docs/` current in the same pull request.

## Project layout

[ARCHITECTURE.md](ARCHITECTURE.md) shows how the parts fit together, one small diagram per question.

```
skills/baseline/SKILL.md   the agent's contract
bin/baseline               the program's entry point
install.sh                 installs and updates the copy, the command, the skill and the daily refresh
baselinelib/               checks, apply, lint, coverage, doctor, fleet, gated, scanner, size check, test picker
rules/rules.json           the rule list, the seven working rules, the tool list, the gated projects
rules/test-rules.md        the test rules every project's rule file points to
hooks/pre-push             the shared hook the project shims point to
hooks/commit-msg           a work project's shared Jira-key hook
hooks/copilot-guard.py     a work computer's Copilot preToolUse guard
templates/                 the starter AGENTS.md, the starter README and the hook shim
docs/                      the guides the README links to
docs/readme-rules.md       the twelve README rules and their budgets
tests/                     sample projects and the report each one must print
scripts/gate               the test entry the checks workflow runs: the project's own check and tests
ARCHITECTURE.md            how the parts fit together, drawn in Mermaid
```
