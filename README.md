# baseline

A skill and a check program that give every personal project one standard setup.

```
$ baseline check .
GAP       1 one-rule-file    AGENTS.md missing
...
GAP       3 push-hook        .githooks/pre-push missing
GAP       4 agent-no-push    .claude/settings.json missing
GAP       5 no-secrets       .env is not ignored in .gitignore
...
GAP       7 issue-first      the issue and branch rule is not in the baseline block
...
summary: 2 pass, 5 gap, 0 warning, 14 not yet
$ baseline apply .
```

Every project needs a rule file for the coding agent, a gate, a push hook, a secret check and a file size limit.
Set up by hand, each project drifts and nothing says what is missing.
baseline checks 21 rules, writes the fixed pieces on a branch and leaves one pull request to approve.

- **Checked, not remembered** - each rule names one owner and one program that enforces it.
- **Works on existing projects** - the skill reads the project first, then the program fixes what is missing.
- **One copy per computer** - projects keep short files that point to it, so one change reaches every project.
- **Safe by default** - the program never pushes, never installs a tool, never changes a GitHub setting, never reads a secret value.

## Install

baseline needs git and Python 3.9 or newer, and runs on macOS, Linux, Git Bash on a Windows PC and Ubuntu on WSL.

```
git clone https://github.com/rojcarranza/baseline.git ~/.baseline && sh ~/.baseline/install.sh
```

The script links the `baseline` command into `~/.local/bin` and the `/baseline` skill into `~/.claude/skills`.
To update, run `sh ~/.baseline/install.sh` again.
[Install and requirements](docs/install.md) covers the one-line `curl` install, the daily refresh, Windows, WSL and removal.

## Quick start

Start the skill in the project's folder:

```
/baseline
```

Or run the program directly:

```
baseline          # state of the project with its compliance figure, the two-line rule file summary and a link to this page
baseline check .  # one line per rule: pass, gap, warning or not yet
baseline compliance .  # the rules met over the rules that apply, and one fix for each cause
baseline apply .  # write the missing pieces on a branch, never pushed
baseline gate     # the one run before a push: lint, then tests
```

`baseline help` lists the current commands and options.

## Usage

```
baseline doctor                 # tools and per-computer pieces, present or missing
baseline lint .                 # every lint step, then the searches, size check and secret scan
baseline tests                  # run only the tests the change reaches
baseline coverage               # list the changed lines no test runs
baseline scan .                 # the secret scanner; never prints a value
baseline size .                 # files near or over the 1,000 line limit
baseline fleet                  # check every project on this computer's watch list
baseline proof-owner            # who proves a push: ci or local
```

Exit codes: 0 ok, 1 a gap or finding, 2 a usage error.
[Usage](docs/usage.md) lists every command and the 21 rules.

## How the rule file is set up

Each project keeps one rule file, `AGENTS.md`, and a one-line `CLAUDE.md` that points to it.
Claude Code reads only `CLAUDE.md` when both files exist, so the pointer is what lets one file serve every coding agent.
[How the rule file is set up](docs/rule-file.md) shows who reads which file.

The seven working rules, produced from `rules/rules.json`.
The gate fails when this list and that file differ.

<!-- baseline:rules:start -->
1. Find or create the issue first. Name the branch `<type>/<short-topic>`.
2. Run `baseline gate`, then `git push origin <branch>`.
3. Secrets live in Infisical. Never commit one or put one on a command line.
4. No code file over 1,000 lines.
5. Keep the README and documents current in the same pull request.
6. Read VISION.md before judging what is worth building, once it exists.
7. Write and fix tests by the test rules in `~/.baseline/rules/test-rules.md`.
<!-- baseline:rules:end -->

## Documentation

- [Install and requirements](docs/install.md) - how do I install, update and remove it, and what does it need?
- [Usage](docs/usage.md) - what does every command do, and what are the 21 rules?
- [How it works](docs/how-it-works.md) - what happens when I start the skill?
- [How the rule file is set up](docs/rule-file.md) - which file holds which rule?
- [Use at work](docs/work.md) - how do I set up a Bitbucket, Bamboo and Jira project?
- [Pushes and the gate](docs/pushes.md) - what must be true before a push reaches origin?
- [Who owns the proof](docs/proof-owner.md) - does the local gate or the project's workflow prove a push?
- [Lint](docs/lint.md) - how does the gate's lint run, and what are the six searches?
- [Changed-line coverage](docs/coverage.md) - how is a change's untested line found?
- [Test rules](docs/test-rules.md) - what does a test owe, and how is the unit and integration split checked?
- [The test picker](docs/test-picker.md) - which tests does a change run?
- [Gated projects](docs/gated-projects.md) - which projects' checks does a push guard run?
- [The watch list](docs/watch-list.md) - which projects does `baseline fleet` audit?
- [README rules](docs/readme-rules.md) - how long should a README be, and what goes in it?
- [Architecture](ARCHITECTURE.md) - how do the parts fit together?

## Contributing

Run `scripts/gate` for the tests, then `baseline gate` before you push.
[CONTRIBUTING.md](CONTRIBUTING.md) has the workflow and the project layout.

## License

This project has no license file yet.
