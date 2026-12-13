---
name: baseline
description: >
  Set up a project, new or existing, to the owner's standard baseline: one
  rule file, a gate with no AI step, a quick check, a test picker, a nightly
  suite, a push hook, a secret scanner, a code file size limit and the
  settings that keep them current. Reads the project first, runs the
  baseline program to check it, tailors what depends on the project, and
  hands over one pull request. Use on /baseline, when starting a new personal
  project, or when asked to bring an existing project up to the standard.
user-invocable: true
metadata:
  short-description: "Check and set up any personal project against the baseline"
---

# /baseline

You are running the **baseline** skill.
Bring one project up to the owner's standard setup, and leave it as one pull request the owner can approve.

The **baseline program** does everything that is fixed: it checks 22 rules, writes the missing pieces and lists what is missing on the computer.
You do what needs judgment: read the project, write its profile, fill in what depends on the project, and stop when you cannot tell.

This file is the complete agent contract.
The README is for people, and you never need it to do the work.
Follow this file top to bottom.

## Host requirement

- A git working copy, with its top folder as the project.
- The `baseline` program on the PATH. It is installed once per computer by the owner's dotfiles project.
- Python 3 for the program. It adds no packages.

If `baseline` is not found, **stop** and tell the owner.
Do not install it, and do not run it by a path you guess.

This file names no command options for the program.
Installed copies go stale.
Run `baseline help` for the current commands and options.

## Hard rules

1. **The program decides, you judge.** Never redo a check by hand. Run the program and read its report.
2. **Start with the state.** Your first command is the program with no command. Show its two-line rule file summary and the README link to the owner before anything else.
3. **Do not guess.** If you cannot find how the project runs its tests, its lint or its gate, stop and ask the owner. A wrong command in the gate is worse than none.
4. **Own one block.** The program writes only the marked baseline block in a shared file, and moves CLAUDE.md into AGENTS.md. You fill the starter placeholders and move the owner's rules without changing their meaning. Every other byte of the owner's text stays as it was.
5. **Never reach outside the working copy.** No push, no merge, no installing or updating tools, no GitHub settings, no new GitHub project or issue, no secret values. These are the owner's clicks.
6. **One project per run, one pull request.** The pull request answers an issue. Ask the owner for the issue before the branch is pushed. Never open one yourself.
7. **The profile holds facts, not wishes.** Every profile value comes from a file you read in the project. Leave a value out rather than invent it.
8. **Keep the rule file small.** The program warns above 1,200 words, refuses more than 1,500, and refuses a path the file names that does not exist. Prefer pruning to adding. Rules true everywhere live in the owner's personal rule file, not in the project.
9. **Formatting.** One sentence per line. Plain hyphens, never em dashes.
10. **Stop and tell.** Use the list at the end of this file. Say what you found, what you tried and what the owner decides.

## Steps

### 1. Start

1. Run the program with no command in the project's top folder.
2. Show the owner the two summary lines and the README link it printed.
3. Run the doctor command. A missing tool or piece on this computer is the owner's to install through the dotfiles project. Report it and go on; do not install anything.

### 2. Decide: new or existing

1. A project is **new** when it has no commits beyond the first, or no code and no rule file.
2. Anything else is **existing**.
3. If you are not sure, treat it as existing. Reading first costs little.

### 3. New project

1. Ask the owner for one paragraph on what the project is and who it is for, unless the issue or README already says it.
2. Write the profile with the values you can read (see "The profile"). On day 0 most values are empty, and that is correct.
3. Go to step 5.

### 4. Existing project

Read before you change anything.

1. **Languages.** Read the file extensions and the build files: Package.swift, go.mod, pom.xml, pyproject.toml, package.json, shell scripts.
   A folder whose files a tool writes and no person edits, such as a design tool's export, is not the project's own code: name it in `generated_folders` and tell the owner.
   When its files do not show that a tool wrote them, ask the owner.
2. **Tests and lint.** Read the build files, the scripts folder, the README and any CI workflow. Find the command that runs the tests and each command that runs lint. Prefer the commands the project's own CI runs.
   Each lint command becomes one named lint step in the profile.
   Each language needs a step that runs its linter: swift-format or swiftlint for Swift, ruff for Python, golangci-lint for Go, eslint or biome for JavaScript and TypeScript, checkstyle, spotbugs, pmd or spotless for Java (a Maven goal such as `mvn -B checkstyle:check` counts), shellcheck for shell.
   A file generator gets a step that runs it and fails when its output differs from the committed files.
   Where the code has layers, a step checks their imports: depguard in golangci-lint for Go, package targets for Swift.
3. **Gate.** Read .no-mistakes.yaml if it exists. Note its commands, its gates entries and whether the project has CI workflows; only a workflow that runs on `push`, `pull_request`, `pull_request_target` or `merge_group` is CI, so a project whose workflows run only by hand, on a schedule or on comments declares `no_ci: true`. Test suites stay, even one that tests the review-gate script; the PR-Agent review entry, which names pr-agent or calls review-gate.py, goes, because the gate runs no AI step. The program writes `auto_fix` at 0 for rebase, lint, test, document, ci and review: a failing check returns to the pusher, and the gate never commits fixes. The zeros do not stop the docs pass's first-run edits or the lint step's own safe fixes in a project with no lint command; tell the owner so.
   A workflow that runs only on pushes to main gives a pull request no checks, so it is not CI: a push counts only when its filter lets in every crew branch, such as `inf/<topic>`.
4. **Quick check, test picker and nightly suite.** Read the scripts folder, the build files and any scheduler or workflow for three commands: the one quick check a crewmate runs before pushing (lint on changed files and a build, in seconds), the one that runs only the tests a change reaches, and the one that runs the full suite nightly on the main branch. The baseline's own picker is `baseline tests`: when the project has tests and no picker of its own, use it, write its `picker` block (see "The profile") and make the gate's test entry `baseline tests`. The tests run as a `gates` entry with `after: test`, never as `commands.test`: crew pushes skip the gate's test step, and `commands.test` with it. The apply command moves an existing `commands.test` into that entry, and the check reports a gap while the tests sit under `commands.test` and, with the picker, until an entry runs `baseline tests`. Where a project has no nightly suite, write `none: <reason>`, never an invented command; `none: <reason>` for the picker is only for a project whose whole suite takes seconds. The quick check has no `none`: stop and tell the owner.
   Every project is `local` and stays so unless the owner asks to move its proof to CI.
   Offer `ci` only where a workflow file already runs the project's test entry on `pull_request`, or on a push with no branch filter or one that lets every branch in.
   Say that every pull request then pays for a hosted run, and write the claim as `proof_owner` in the profile: `ci:` and the workflow's path.
   A claim the files do not back is a gap, and the push hook still asks for a gate run.
5. **Unit and nightly tests.**
   Read the test setup for three facts: the command that runs only unit tests, the time limit it sets for a test, and the label that marks tests needing a network, a simulator or a real service so they run nightly.
   A unit test stays in memory; a test that starts programs is an integration test.
   Where the project has no such split or label, write `none: <reason>`, never an invented command.
   Splitting the tests is a separate task the owner asks for.
6. **Lint errors.** If the project's lint already fails, list those errors for the owner. Never turn lint off, and never fix them in this pull request: the apply command lists today's findings, and only new ones fail.
7. **Rule files.** Read AGENTS.md and CLAUDE.md if they exist. Note what each holds. Do not change them yet.
8. **Hooks and agent settings.** Read .githooks, .claude/settings.json and any existing secret check script.
9. **Secrets.** Note whether the project uses secrets: an .env.example, a secrets manager config or code that reads secret environment variables.
10. **Files over the limit.** The program lists files over 900 lines. Do not split any. Splitting is a separate task the owner asks for.
11. Write the profile (see "The profile").
12. Say in two or three sentences what you found, so the owner can correct a wrong reading before you go on.

### 5. Check

1. Run the check command on the project.
2. Read every line. A line is pass, gap, warning or not yet.
3. A **gap** needs a fix. A **warning** is read and reported. A **not yet** is a reminder for later: it is correct on day 0.
4. If there are no gaps, report that and stop. Do not apply anything.
5. The check never changes the working copy, so you can run it as often as you like.

### 6. Apply

Complete the checklist below first.

Checklist before any change:

- [ ] The program's state and doctor output were shown to the owner.
- [ ] The profile exists, and every value in it came from a file.
- [ ] The working copy has no uncommitted changes other than the profile.
- [ ] You know the issue this pull request answers, or you asked the owner for it.
- [ ] You are not on the default branch of a project with other people's work in flight, or the owner said to go on.

Then:

1. Run the apply command. It commits the fixed pieces on the branch you are on; from the default branch or a detached head it first creates `chore/baseline-setup`, and stops if that branch exists. It writes the baseline lint command as the gate's lint, the list of today's lint findings, and the tests as a `gates` entry after the test step. It never pushes.
2. Read what it printed. Every line that starts with "needs you" is a stop point: tell the owner.
3. Run the check command again. Remaining gaps are yours to explain, not to hide.
4. Run the apply command a second time. It must report that there is nothing to do. If it changes anything, stop and tell the owner.

### 7. Tailor

The program has written the fixed pieces. You now write the pieces that depend on the project, on the same branch, and commit them.

1. **Project facts in AGENTS.md.** Replace each placeholder in the starter file with what you read: what the project is, its layout, how to run it, how to test it, and the quick check written exactly as the profile names it. Keep it short. A fact the code already shows does not belong.
2. **Project rules.** Move rules that are true only in this project under "Project rules". Drop a rule the personal rule file already holds. Move a rule needed only for some tasks into a project skill and name it in one line.
3. **Existing rule text.** Keep the owner's words. Move, prune a duplicate, never rewrite meaning.
   The path check reads every backticked word with a slash as a path.
   For a word that is not a path, such as a branch name or a package path, offer the owner the same words without the backticks.
   Never change it without their yes.
   A line that pushes with a plain `git push no-mistakes` is a gap on the crew push rule: it sends no skip list, so the gate's test agent can stop at an approval question and the run waits.
   Offer the owner the crew flow in its place: the gate runs as a check with the crew skip list, `pr,document,ci,test,intent,review,push`, then the same commit goes to `origin`.
   Words around it that no longer hold, such as "then PR" or "never origin", change with it, and only with their yes.
4. **The block.** Leave the baseline block as the program wrote it.

The starter rule file is the output template:

```
# <Project name> - instructions for agents
<One paragraph: what this project is and who it is for.>
## Layout
- <folder>: <what lives there>
## Run and test
- <how to run it>
- <how to test it>
- <how to run the quick check>
<!-- baseline:start v2 - kept current by baseline -->
## Working rules
(seven rules, written by the program)
<!-- baseline:end -->
## Project rules
<Rules that are true only in this project.>
## Maintaining this file
Keep it for what almost every session here needs.
Do not repeat the code or the personal rule file.
Prefer pruning to adding.
```

CLAUDE.md holds one line: `@AGENTS.md`.

### 8. Hand over

Checklist before the pull request:

- [ ] The check command ends with no gap, or each remaining gap is named for the owner with the reason.
- [ ] No placeholder remains in AGENTS.md.
- [ ] Nothing in a rule file changed except the baseline block, the placeholders, the moved rules, the move of CLAUDE.md and the push lines the owner agreed to.
- [ ] No code file was split, edited or reformatted.
- [ ] The project's own gate passes on the branch.
- [ ] The pull request text says which pieces were added, which warnings remain and what is left for the owner.
- [ ] Nothing was pushed by you. The owner pushes through the gate.

Report in this order: what you found, what the program wrote, what you wrote, what needs the owner.

## The profile

Write `.baseline/profile.json`. The program reads it. Leave out any key you cannot fill from a file.

```json
{
  "languages": ["swift"],
  "test_command": "swift test",
  "lint_steps": {"swift-format": "xcrun swift-format lint -s -r Sources Tests"},
  "quick_check": "make quick",
  "test_picker": "baseline tests",
  "picker": {
    "test_files": ["*Tests/*Tests.swift"],
    "run": "xcodebuild test -scheme App -destination 'platform=iOS Simulator,name=iPhone 16' {only}",
    "run_all": "xcodebuild test -scheme App -destination 'platform=iOS Simulator,name=iPhone 16'",
    "budget_seconds": 900
  },
  "nightly_suite": "make nightly",
  "unit_tests": "make unit",
  "unit_time_limit": 60,
  "nightly_label": "test plan Nightly",
  "generated_folders": ["docs/design-export"],
  "uses_secrets": false,
  "rule_files": ["CLAUDE.md"],
  "hooks": [".githooks/pre-push"]
}
```

- `languages`: the languages of the project's own code.
- `test_command`: the command the project's own CI or scripts run, written exactly.
- `lint_steps`: each lint command by a short name, written exactly.
  The baseline lint command runs every one and lists every failure.
- `quick_check`: the one command run before the push. Written exactly, and the rule file names the same words.
- `test_picker` and `nightly_suite`: the command that runs only the tests a change reaches, and the nightly full suite. `none: <reason>` is allowed for both.
- `unit_tests`, `unit_time_limit` and `nightly_label`: the command that runs only unit tests, the seconds it allows one test (at most 60; 5 where the runner can limit a single test), and the label that sends a test to the nightly suite. `none: <reason>` is allowed for `unit_tests` and `nightly_label`.
- `picker`: what `baseline tests` needs.
  `test_files` are the test file patterns, where `*` also crosses folders.
  `run` runs the picked tests and names them with `{files}`, `{dirs}` (Go packages), `{modules}` (Python modules), `{only}` (iPhone targets and classes) or `{classes}` (Java class names for Maven's `-Dtest=`).
  `run_all` is the full suite.
  `budget_seconds` is the most the gate's test entry may take: measure the full suite and leave room.
  The picker reads this block from the default branch, so a change to it takes effect once it merges.
  `shared` is optional: patterns of files every test depends on, such as a fixture outside a test folder.
- `proof_owner`: who owns the proof, `local` (the default; leave it out) or `ci:<workflow file>`, and no other key says it.
- `gate_command`: the command that pushes through the gate. Leave it out to use the default, the crew flow: the gate run with the full crew skip list, then `git push origin <branch>`. A `gate_command` with no full skip list is a gap on the crew push rule.
- `generated_folders`: folders whose files a tool writes, by their path from the project's top.
  The size limit, the lint searches and the check for a linter per language skip them; the secret scanner still reads them.
- `uses_secrets`: true only when you saw a file that shows it.
- `rule_files` and `hooks`: what you found, for the owner's reading. The program does not use them.

## When to stop and tell the owner

- The baseline program is missing, or its report cannot be read.
- You cannot find how the project runs its tests, its lint or its gate.
- CLAUDE.md and AGENTS.md both hold text.
- The project has its own pre-push hook. Read it and tell the owner what it does before the shim replaces it.
- The check reports a suspected secret. Never print or repeat the value. A line that is not a secret takes the marker `baseline:allow-secret`, which only the owner may allow.
- Lint reports a test retry setting.
  Never keep or add a retry; the owner fixes the test where the fault is.
  A line that is not a test retry takes the marker `baseline:allow-test-retry`, which only the owner may allow.
- The check reports a code file that grew past its listed size, or a rule file path that does not exist.
- A lint step fails without naming a file and line, so its findings cannot be listed.
- The project has npm packages and no allowlist for install scripts: ask which packages may run them.
- The project has no quick check you can name from a file.
- The gate holds a PR-Agent entry the program cannot remove, such as a flow-style gates list.
- A command printed a failure you do not understand.
- The apply command's second run changes anything.
- The owner asks to check every project at once: the fleet command lists each project that is out of step; run this skill once per project it lists, never several in one run.
- The project is a work project. The baseline is for personal projects only.
- A step needs a GitHub setting, a new project, an install or a push.
