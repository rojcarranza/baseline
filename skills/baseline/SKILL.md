---
name: baseline
description: >
  Set up a project, new or existing, to the owner's standard baseline: one
  rule file, a gate with no AI step, a quick check, a test picker, a nightly
  suite, a push hook, a secret scanner, a code file size limit and the
  settings that keep them current. Reads the project first, runs the
  baseline program to check it, tailors what depends on the project, and
  hands over one pull request. Use on /baseline, when starting a new personal
  project, or when asked to bring an existing project, personal or work, up to
  the standard. A work project follows the work steps near the end.
user-invocable: true
metadata:
  short-description: "Check and set up any personal project against the baseline"
---

# /baseline

You are running the **baseline** skill.
Bring one project up to the owner's standard setup, and leave it as one pull request the owner can approve.

The **baseline program** does everything that is fixed: it checks 21 rules, writes the missing pieces and lists what is missing on the computer.
You do what needs judgment: read the project, write its profile, fill in what depends on the project, and stop when you cannot tell.

This file is the complete agent contract.
The README is for people, and you never need it to do the work.
Follow this file top to bottom.

## Host requirement

- A git working copy, with its top folder as the project.
- The `baseline` program on the PATH. The owner installs it once per computer with the install script in the baseline project; at work, by hand from docs/work.md in the baseline project.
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
5. **Never reach outside the working copy.**
   No push, no merge, no installing or updating tools, no GitHub settings, no new GitHub project or issue, no secret values.
   These are the owner's clicks.
   In a work project there is more: you never commit, never open a pull request, and never start `no-mistakes`; see "Work projects".
6. **One project per run, one pull request.** The pull request answers an issue. Ask the owner for the issue before the branch is pushed. Never open one yourself.
7. **The profile holds facts, not wishes.** Every profile value comes from a file you read in the project, or in a work project from its remote branches or the owner's answer, as the work steps say. Leave a value out rather than invent it.
8. **Keep the rule file small.** The program warns above 1,200 words, refuses more than 1,500, and refuses a path the file names that does not exist. Prefer pruning to adding. Rules true everywhere live in the owner's personal rule file, not in the project.
9. **Formatting.** One sentence per line. Plain hyphens, never em dashes.
10. **Stop and tell.** Use the list at the end of this file. Say what you found, what you tried and what the owner decides.

## Steps

### 1. Start

1. Run the program with no command in the project's top folder.
2. Show the owner the two summary lines and the README link it printed.
3. Run the doctor command. A missing tool or piece on this computer is the owner's to install. Report it and go on; do not install anything.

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

1. **Languages.** Read the file extensions and the build files: Package.swift, go.mod, Cargo.toml, pom.xml, pyproject.toml, package.json, shell scripts.
   A folder whose files a tool writes and no person edits, such as a design tool's export, is not the project's own code: name it in `generated_folders` and tell the owner.
   When its files do not show that a tool wrote them, ask the owner.
2. **Tests and lint.** Read the build files, the scripts folder, the README and any CI workflow. Find the command that runs the tests and each command that runs lint. Prefer the commands the project's own CI runs.
   Each lint command becomes one named lint step in the profile.
   Each language needs a step that runs its linter: swift-format or swiftlint for Swift, ruff for Python, golangci-lint for Go, eslint or biome for JavaScript and TypeScript, checkstyle, spotbugs, pmd or spotless for Java (a Maven goal such as `mvn -B checkstyle:check` counts), shellcheck for shell, and for Rust cargo fmt in check mode together with cargo clippy that turns every warning into an error.
   A step that runs a package script, such as `npm run lint`, counts the linter the script names; where the script reaches its linter another way, such as across a workspace's packages or through turbo, the step names the linter itself, such as `npx eslint .`.
   A project that keeps its check commands in its own file, such as a `[checks]` table in a TOML file, gets `checks_file` in its profile instead of a copy of them in `test_command` and `lint_steps`.
   A file generator gets a step that runs it and fails when its output differs from the committed files.
   Where the code has layers, a step checks their imports: depguard in golangci-lint for Go, package targets for Swift.
3. **Gate.** The gate has no settings file: `baseline gate` runs the baseline lint, then the test entry the profile names, so write the project's `test_command` and each own lint command as a named lint step in the profile. Leave a `.no-mistakes.yaml` the project already holds as it is; the program neither reads nor writes it. The no-mistakes tool stays an optional second opinion the owner may run by hand outside the app, never part of the crew push.
   A workflow that runs only on pushes to main gives a pull request no checks, so it is not CI: a push counts only when its filter lets in every crew branch, such as `inf/<topic>`.
4. **Quick check, test picker and nightly suite.** Read the scripts folder, the build files and any scheduler or workflow for two commands: the one that runs only the tests a change reaches, and the one that runs the full suite nightly on the main branch. The quick check is not one to find: it is `baseline gate`, the run a crewmate makes before pushing, which runs lint and the test entry once and writes the record the push hook reads. The baseline's own picker is `baseline tests`: when the project has tests and no picker of its own, use it, write its `picker` block (see "The profile") and make the gate's test entry `baseline tests`. The gate runs the picker as its test entry when the profile names it, and the profile's `test_command` otherwise. Where a project has no nightly suite, write `none: <reason>`, never an invented command; `none: <reason>` for the picker is only for a project whose whole suite takes seconds.
   Every project is `local` and stays so unless the owner asks to move its proof to CI.
   Offer `ci` only where a workflow file already runs the project's test entry on `pull_request`, or on a push with no branch filter or one that lets every branch in.
   Say that every pull request then pays for a hosted run: free on a public repository's standard runners, billed on a private one.
   Offer it for a private project only when the owner asks.
   Write the claim as `proof_owner` in the profile: `ci:` and the workflow's path.
   A claim the files do not back is a gap, and the push hook still asks for a gate record.
5. **Coverage.**
   Rule 21 asks that the lines a change adds or edits are run by a test, deleted, or marked `baseline:no-cover <reason>`; the program lists the untested lines and never gates on them.
   Find how the project's full test run can write a coverage file, and name it as `coverage_file` in the profile.
   The file is LCOV, a Go cover profile or JaCoCo XML.
   Use the language's own source:
   - Python: coverage.py, writing LCOV; add `patch = subprocess` to its config for a command line tool the tests start through a subprocess.
   - JavaScript and TypeScript: Vitest or Jest coverage (V8 or Istanbul) with the `lcov` reporter, or c8.
   - Go: `go test` writing a cover profile, which is built in.
   - Rust: cargo-llvm-cov, writing LCOV; baseline doctor lists it, and it is the owner's to install.
   - Swift: `swift test` with code coverage enabled, then `llvm-cov export` to LCOV.
   - Java with Maven: JaCoCo, whose `jacoco.xml` the program reads.
   Add the coverage file and the coverage tool's data files, such as `.coverage`, to `.gitignore`: the gate refuses a working copy with untracked files, and rule 21 is a gap until git ignores the coverage file.
   Measure only where the full suite runs, never on the picker's subset.
   A project whose proof is `ci` runs `baseline coverage` as a workflow step after the test entry, with the full git history fetched; write that step, and the proof-owner reader confirms it as it confirms the test entry.
   A runner has no baseline: an earlier step in the same workflow clones the public baseline repository, checks out one pinned full commit id of a baseline version, and adds its `bin` folder to the runner's path; docs/coverage.md in the baseline project shows the step.
   Pin a commit, never the default branch, so the project's checks stay the same from run to run.
   A local project whose gate runs its full `test_command` has that run write the coverage file.
   A local project whose gate runs only the picker names `coverage_command`, a full-suite run that writes the file, or writes `none: <reason>` for `coverage_file` or `coverage_command`.
   Code that cannot run where the tests run, such as Windows-only code on a Mac, takes `baseline:no-cover <reason>` in a comment; write no test only to cover a line.
6. **Unit and nightly tests.**
   Read the test setup for three facts: the command that runs only unit tests, the time limit it sets for a test, and the label that marks tests needing a network, a simulator or a real service so they run nightly.
   A unit test stays in memory; a test that starts programs is an integration test.
   Where the project has no such split or label, write `none: <reason>`, never an invented command.
   Splitting the tests is a separate task the owner asks for.
7. **Lint errors.** If the project's lint already fails, list those errors for the owner. Never turn lint off, and never fix them in this pull request: the apply command lists today's findings, and only new ones fail.
8. **Rule files.** Read AGENTS.md and CLAUDE.md if they exist. Note what each holds. Do not change them yet.
9. **Hooks and agent settings.** Read .githooks, .claude/settings.json and any existing secret check script.
10. **Secrets.** Note whether the project uses secrets: an .env.example, a secrets manager config or code that reads secret environment variables.
11. **Files over the limit.** The program lists files over 900 lines. Do not split any. Splitting is a separate task the owner asks for.
12. Write the profile (see "The profile").
13. Say in two or three sentences what you found, so the owner can correct a wrong reading before you go on.

### 5. Check

1. Run the compliance command on the project.
   It prints one line per rule, then one fix for each cause, then how compliant the project is as N of M rules and a percent, then the first step.
2. Read every line. A line is pass, gap, warning or not yet (a work project also has off lines), and each gap or warning has at least one fix.
3. A fix says who acts.
   **apply**: the apply command writes it.
   **profile**: a fact for the profile, which you read from the project's files.
   **you**: the owner's decision or a change to the project's code or files.
4. A **gap** needs its fixes.
   A **warning** keeps the project below 100%, so it has fixes too.
   A **not yet** is a reminder for later and is never counted: it is correct on day 0.
   An **off** line, in a work project, is a rule its profile turns off and is never counted either.
5. Note the figure for the pull request text, which gives it before and after.
6. If nothing is left to do, report that and stop. Do not apply anything.
7. The compliance and check commands never change the working copy and run no lint or test.
   Run them as often as you like.

### 6. Apply

Complete the checklist below first.

Checklist before any change:

- [ ] The program's state and doctor output were shown to the owner.
- [ ] The profile exists, and every value in it came from a file.
- [ ] The working copy has no uncommitted changes other than the profile.
- [ ] You know the issue this pull request answers, or you asked the owner for it.
- [ ] You are not on the default branch of a project with other people's work in flight, or the owner said to go on.

Then:

1. Run the apply command. It commits the fixed pieces on the branch you are on; from the default branch or a detached head it first creates `chore/baseline-setup`, and stops if that branch exists. It writes the list of today's lint findings, the size list, the hook and the rule file pieces. It never pushes and writes no gate settings file.
2. Read what it printed. Every line that starts with "needs you" is a stop point: tell the owner.
3. Run the compliance command again and note the new figure.
   Its next step now names the profile facts, then the owner's items: follow it in that order.
   Remaining gaps are yours to explain, not to hide.
4. Run the apply command a second time. It must report that there is nothing to do. If it changes anything, stop and tell the owner.

### 7. Tailor

The program has written the fixed pieces. You now write the pieces that depend on the project, on the same branch, and commit them.

1. **Project facts in AGENTS.md.** Replace each placeholder in the starter file with what you read: what the project is, its layout, how to run it, how to test it, and the quick check, `baseline gate`. Keep it short. A fact the code already shows does not belong.
2. **Project rules.** Move rules that are true only in this project under "Project rules". Drop a rule the personal rule file already holds. Move a rule needed only for some tasks into a project skill and name it in one line.
3. **Existing rule text.** Keep the owner's words. Move, prune a duplicate, never rewrite meaning.
   The path check reads every backticked word with a slash as a path.
   For a word that is not a path, such as a branch name or a package path, offer the owner the same words without the backticks.
   Never change it without their yes.
   A line that pushes with a plain `git push no-mistakes` is a gap on the crew push rule, and so is a line that starts a no-mistakes run: crew pushes run `baseline gate`, then `git push origin <branch>`.
   The program rewrites a no-mistakes run text to `baseline gate`; offer the owner the same words for a plain push.
   Words around it that no longer hold, such as "then PR" or "never origin", change with it, and only with their yes.
4. **The block.** Leave the baseline block as the program wrote it.
5. **README.**
   When the project has no README, or the owner asks you to tidy one, read `templates/README.md` and `docs/readme-rules.md` in the baseline copy, the folder that holds the program's `bin` folder.
   With no README, start from the template.
   With one, restructure it to the template and move reference text to linked pages in `docs/`.
   Text is moved and linked, never deleted.
   Fill the template from what you read in the project.
   Where you cannot tell what the project is for or what problem it solves, ask the owner.
   Never invent a benefit or a number.
   Keep to the budgets:
   - an opening sentence of 25 words or fewer
   - 150 words or fewer above Install
   - the first command within 60 lines
   - 5 to 8 sections
   - under 1,200 words
   - 0 to 3 badges
   - one sentence per line

   Delete the template's closing comment and every placeholder.
   Otherwise leave the README alone: baseline checks none.


The starter rule file is the output template:

```
# <Project name> - instructions for agents
<One paragraph: what this project is and who it is for.>
## Layout
- <folder>: <what lives there>
## Run and test
- <how to run it>
- <how to test it>
- Quick check: `baseline gate`
<!-- baseline:start v3 - kept current by baseline -->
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

- [ ] The compliance command ends with no gap, or each remaining gap is named for the owner with the reason.
- [ ] No placeholder remains in AGENTS.md or in a README you wrote.
- [ ] Nothing in a rule file changed except the baseline block, the placeholders, the moved rules, the move of CLAUDE.md and the push lines the owner agreed to.
- [ ] No code file was split, edited or reformatted.
- [ ] The project's own gate passes on the branch.
- [ ] The pull request text gives the compliance figure before and after.
- [ ] The pull request text says which pieces were added, which warnings remain and what is left for the owner, each as a fix from the report.
- [ ] Nothing was pushed by you. The owner pushes through the gate.

Report in this order: what you found, what the program wrote, what you wrote, what needs the owner.

## The profile

Write `.baseline/profile.json`. The program reads it. Leave out any key you cannot fill from a file, or in a work project from what the work steps name.

```json
{
  "languages": ["swift"],
  "test_command": "swift test",
  "lint_steps": {"swift-format": "xcrun swift-format lint -s -r Sources Tests"},
  "test_picker": "baseline tests",
  "picker": {
    "test_files": ["*Tests/*Tests.swift"],
    "run": "xcodebuild test -scheme App -destination 'platform=iOS Simulator,name=iPhone 16' {only}",
    "run_all": "xcodebuild test -scheme App -destination 'platform=iOS Simulator,name=iPhone 16'",
    "budget_seconds": 900
  },
  "coverage_file": "coverage.lcov",
  "coverage_command": "make coverage",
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
- `extra_tests`: a list of commands the gate always runs beside the picker or `test_command`, for tests those do not reach, such as guard scripts a settings file used to run.
- `lint_steps`: each lint command by a short name, written exactly.
  The baseline lint command runs every one and lists every failure.
- `test_picker` and `nightly_suite`: the command that runs only the tests a change reaches, and the nightly full suite. `none: <reason>` is allowed for both.
- `coverage_file`: the file the full test run writes, LCOV, a Go cover profile or JaCoCo XML; `none: <reason>` is allowed.
  `coverage_command` is the full-suite run that writes it, for a local project whose gate runs only the picker; `none: <reason>` is allowed.
- `unit_tests`, `unit_time_limit` and `nightly_label`: the command that runs only unit tests, the seconds it allows one test (at most 60; 5 where the runner can limit a single test), and the label that sends a test to the nightly suite. `none: <reason>` is allowed for `unit_tests` and `nightly_label`.
- `picker`: what `baseline tests` needs.
  `test_files` are the test file patterns, where `*` also crosses folders.
  `run` runs the picked tests and names them with `{files}`, `{dirs}` (Go packages), `{modules}` (Python modules), `{only}` (iPhone targets and classes) `{classes}` (Java class names for Maven's `-Dtest=`) or `{tests}` (cargo test targets, one for each picked file under `tests/`; a file in a folder of `tests/` counts only where the folder holds a `main.rs`, and `run` carries the library tests too when it should run them).
  `run_all` is the full suite.
  `budget_seconds` is the most the gate's test entry may take: measure the full suite and leave room.
  The picker reads this block from the default branch, so a change to it takes effect once it merges.
  `shared` is optional: patterns of files every test depends on, such as a fixture outside a test folder.
- `proof_owner`: who owns the proof, `local` (the default; leave it out) or `ci:<workflow file>`, and no other key says it.
- `generated_folders`: folders whose files a tool writes, by their path from the project's top.
  The size limit, the lint searches and the check for a linter per language skip them; the secret scanner still reads them.
- `uses_secrets`: true only when you saw a file that shows it; false when the project plainly uses none.
- `public`: true for a public repository.
  Its block names the test rules by their public address and nothing private, and with `uses_secrets` false it carries no Infisical line.
  `test_rules` overrides the address with a path inside the project, or `none`.
- `checks_file`: the project's own file of check commands, a TOML file with a `[checks]` table.
  Its `test` is the test entry and every other name a lint step; leave `test_command` and `lint_steps` out of the profile when you set it.
  Reading it needs Python 3.11 or newer.
- `rule_files` and `hooks`: what you found, for the owner's reading. The program does not use them.

## Work projects

A work project lives on a team's own host, such as Bitbucket with Bamboo and Jira, and the owner uses Copilot Chat in agent mode without Copilot CLI.
The owner reviews every change by hand before anything is committed, so these steps replace steps 6 and 8 for it.
Run every command in the terminal Copilot Chat gives you.
Nothing about an employer goes into the profile, the rule file or the pull request text.

1. **Propose, then confirm.**
   A project is a work project when its files say so: a remote on a team's host rather than GitHub, a Bamboo spec, Jira keys in its branches or commit messages.
   Show the owner what you read and ask.
   Only after their yes write `"work": true` in the profile.
   Then run the doctor command again: it now lists the work pieces, and the personal tool list from step 1 does not apply.
2. **Read the facts.**
   Read `branch_prefixes` from the project's remote branches that carry a Jira key, and `default_branch`.
   Write each prefix as a lowercase word without its slash, such as feature.
   Ask the owner for `secret_store`, the name of the team's secret store, and for the Jira key this setup answers.
   Leave out what you cannot read.
3. **Stop on the rules.**
   If `.github/copilot-instructions.md` holds text, stop: the owner decides with the team where the rules live.
   A work project's rules are in `AGENTS.md` alone, and the program writes no `CLAUDE.md` there.
4. **Branch.**
   The owner's branch must be named `<prefix>/<KEY>-<topic>`.
   On the default branch, stop and ask the owner for it; never create a branch and never switch to one yourself.
5. **Check, then apply.**
   Run the check command, then the apply command.
   In a work project apply writes the pieces and leaves them uncommitted and unstaged, and prints the command that commits them, with a message that starts with the key.
   Each run names every piece still uncommitted, so the last run's command is the one to show the owner.
   Apply also sets `core.hooksPath` to `.githooks` in this working copy, which turns on the hook that refuses a commit without the key: keep it, and never unset or change it.
   Read its output.
6. **Tailor.**
   Fill the starter placeholders in `AGENTS.md` as step 7 says, uncommitted, before you stop for the review.
7. **The computer's guard.**
   Rule 4 is a Copilot guard that lives in the owner's Copilot folder, not in the project.
   If the check lists it as a gap, tell the owner to run the program's guard command once on each computer; the program's help lists its options.
   Tell the owner too to open the Agent Customizations editor's Hooks list and check that the guard shows there, because an organization can turn hooks off.
   In Git Bash the chat's Session Target is Local, since the Copilot target runs PowerShell, where the program is not found; in WSL it is Copilot.
   Do not edit the Copilot folder yourself.
8. **Stop for the review.**
   Never commit, push, open a pull request or skip a git hook; the Copilot guard refuses an agent commit, push, merge, pull, rebase, revert, cherry-pick or am in a work project.
   Run the check again, show the owner `git status` and the commit command the last apply printed, and stop.
   The owner reads every change, commits, runs the gate, pushes and opens the pull request by hand.

Report in this order: what you found, what the program wrote, what you wrote, what is left for the owner.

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
- A command printed a failure you do not understand.
- The apply command's second run changes anything.
- The owner asks to check every project at once: the fleet command checks the projects on this computer's watch list and lists each one that is out of step; run this skill once per project it lists, never several in one run.
  A project you just set up is not on the list: offer to add it with the fleet add command, and never add one the owner did not pick.
- A work project's `.github/copilot-instructions.md` holds text, or its branch is the default branch or carries no Jira key.
  Say what you found and let the owner decide; the program stops by itself.
- A work project's profile needs a fact only the team knows, such as the secret store.
  Ask; never guess it.
- A README you are writing needs a fact you cannot read, such as what the project is for or what problem it solves.
- A step needs a GitHub setting, a new project, an install or a push.
