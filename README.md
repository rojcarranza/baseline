<h1 align="center">baseline</h1>

<h3 align="center">One standard setup for every personal project, checked by a program.</h3>

Every new project starts the same way: a rule file for the coding agent, a gate before push, a push hook, a secret check, a limit on file size.
Set up by hand, each project drifts from the last one, and nothing says which pieces are missing.

**baseline** is a skill and a check program.
The skill reads a project, new or existing, and tailors the parts that depend on it.
The program checks 22 rules, writes the fixed pieces on a branch, and tells you what is missing on the computer.
You approve one pull request.

- **Checked, not remembered** - each rule names one owner and one program that enforces it.
- **Works on existing projects** - the skill reads the code and setup first, then the program fixes what is missing.
- **One copy per computer** - projects keep short files that point to it, so one change reaches every project.
- **Safe by default** - it never pushes, never installs a tool, never changes a GitHub setting and never reads a secret value.

## Quick start

Start the skill in the project's folder:

```
/baseline
```

Or run the program directly:

```
baseline
baseline check .
baseline apply .
```

With no command the program prints the project's state, a two-line summary of the rule file setup and the link to this page.
`baseline help` lists the current commands and options.

## What it needs

- A git working copy.
- Python 3.9 or newer. The program adds no packages.
- The `baseline` command on your PATH and a copy of this project in `~/.baseline`, or the folder named by `BASELINE_HOME`. Your dotfiles project installs both.
- `baseline doctor` lists the ten tools and the per-computer pieces as present or missing. It installs nothing.
  kun and vision are skills with no command, so doctor counts each one as present when `~/.claude/skills/<name>/SKILL.md` exists; the other eight are commands on your PATH.

The ten tools are no-mistakes, backpass, kun, lavish-axi, quota-axi, chrome-devtools-axi, gh-axi, vision, treehouse and tasks-axi.
Seven of them only need to be on the computer.
no-mistakes, backpass and vision also leave a file in a project, once the project can use it.

## How it works

```mermaid
flowchart LR
    read["Read the project<br/>languages, tests, lint,<br/>rule files, hooks, long files<br/>(the skill)"]
    check["Check 22 rules<br/>pass, gap, warning or not yet<br/>(the program)"]
    fix["Tailor the fix<br/>gate commands, project facts,<br/>long file list<br/>(skill + program)"]
    pr["One pull request<br/>through the gate<br/>(you approve it)"]
    read --> check --> fix --> pr
```

The skill writes what it read into `.baseline/profile.json`, and the program reads it.
The program asks no questions.
`apply` commits on the branch it starts on, so each worktree's task branch gets its own commit.
On the default branch (the one `origin/HEAD` names, else `main`, else `master`) or a detached head it creates `chore/baseline-setup` first, and stops if that branch already exists.
A second run of `apply` changes nothing.
Each output names the next step.

## How the rule file is set up

Each project keeps one rule file, `AGENTS.md`, and a one-line `CLAUDE.md` that points to it.
Claude Code reads only `CLAUDE.md` when both files exist, so the pointer is what lets one file serve every coding agent.

```mermaid
flowchart LR
    personal["Personal rule file<br/>one per computer<br/>rules true everywhere"]
    agents["AGENTS.md in the project<br/>project facts<br/>baseline block, 7 rules<br/>project rules, upkeep note"]
    claude["CLAUDE.md<br/>@AGENTS.md"]
    skills["Project skills<br/>rules for some tasks only"]
    personal -.->|never repeated in| agents
    claude -->|points to| agents
    agents -.->|task-only rules move to| skills
```

Who reads which file:

- The coding agent reads `CLAUDE.md`, which loads `AGENTS.md`. Agents that read `AGENTS.md` directly get the same text.
- Your personal rule file holds rules that are true in every project. Projects do not repeat them.
- `AGENTS.md` holds project facts, the baseline block, project-only rules and a note on keeping the file small.
- Rules needed only for some tasks move into project skills, which cost nothing in other sessions.

The baseline block is the only part of `AGENTS.md` the program writes.
It starts with `<!-- baseline:start v2 ... -->` and ends with `<!-- baseline:end -->`.
Every byte outside it stays yours.
The check reports a block older than the baseline's version, and warns when the file passes 1,200 words, refuses one past 1,500 words, and refuses a path the file names that does not exist.

The seven working rules, produced from `rules/rules.json`.
The gate fails when this list and that file differ.

<!-- baseline:rules:start -->
1. Find or create the issue first. Name the branch `<type>/<short-topic>`.
2. Run the quick check, then push once through the gate: <this project's gate command>.
3. Secrets live in Infisical. Never commit one or put one on a command line.
4. No code file over 1,000 lines.
5. Keep the README and documents current in the same pull request.
6. Read VISION.md before judging what is worth building, once it exists.
7. Write and fix tests by the test rules in `~/.baseline/rules/test-rules.md`.
<!-- baseline:rules:end -->

## What you get when you start the skill

1. **It reads.** The project's languages, how its tests and lint run, its rule files, hooks, secret handling and files over the size limit. It writes them to `.baseline/profile.json`.
2. **It shows.** The two-line rule file summary and the link to this page, before anything else.
3. **It checks.** One line per rule: pass, gap, warning or not yet. Not yet means the rule applies later, such as a vision file after about 30 merged pull requests.
4. **It adds.** On a new branch, never pushed: `AGENTS.md` with the baseline block, a one-line `CLAUDE.md`, `.no-mistakes.yaml` with `baseline lint .` as its lint (a lint that already runs `baseline lint`, such as one with a `PATH` prefix, stays as written), no PR-Agent entry (an existing one is removed) and `auto_fix` at 0 for every step, `.githooks/pre-push`, a deny rule that keeps the agent from skipping the push hook with `git push --no-verify` in any position (the blanket `Bash(git push:*)` it wrote before is removed; a project's own entries stay), `.env` in `.gitignore`, the list of code files already over 900 lines and the list of today's lint findings. A project's own `CLAUDE.md` moves into `AGENTS.md` with its history kept. Outside the branch, it sets the hook folder in the working copy and puts the hook's shim in the gate's own hooks folder, the one `remote.no-mistakes.url` names.
5. **It asks you** only for what is yours: a command it cannot find, two rule files that both hold text, a hook the project wrote (in `.githooks` or the gate's hooks folder), a suspected secret.

## Automatic fixes stay off

Each project's `.no-mistakes.yaml` sets `auto_fix` to 0 for `rebase`, `lint`, `test`, `document`, `ci` and `review`.
A failing check then returns to whoever pushed, and the gate never commits a fix on its own.
The gate has no switch for crew pushes alone, so the zeros apply to your own pushes in that project too; the gate screen still lets you select findings and press `f` to fix them.

The zeros do not stop two first-pass edits:

- The docs pass, whose first run may still edit documents, though a crew push skips that pass.
- The lint step's own safe fixes in a project with no lint command of its own.

The setting is per project and is not set in the dotfiles global gate settings, which stay as they are.

## Pushes to origin

The shared hook lets a push reach the gate's remote, `no-mistakes`, as before.
It also lets a crew push reach `origin` after a check-only gate run: skip intent, review and push, then push the same commit.
Three pushes to `origin` need no gate run: a `tmp/<words>` branch, which the app pushes only to request checks, a commit of a project whose ci owns the proof (see "Who owns the proof"), and a commit already on origin's default branch, such as the dry run a task makes before its first edit (git runs the hook on `--dry-run`).
Every other branch is taken only when the gate's newest run for it finished at that exact commit, with its lint and gate steps run and passed.
The test step may be skipped: it is the AI test agent and `commands.test`, and the skip never reaches a gate step.
So the tests run as a `gates` entry with `after: test`, and `baseline check` reports a gap while they sit under `commands.test`.
Any other push to `origin` is refused, as is any other remote.
The refusal of a push the gate did not check names the crew push's gate run, `git push -o no-mistakes.skip=pr,document,ci,test,intent,review,push no-mistakes <branch>`, never a plain `git push no-mistakes`.
The refusal of another remote names the same gate run, then `git push origin <branch>`.
`baseline apply` moves each crew push line in `AGENTS.md` to the full skip list: `pr,document,ci,test,intent,review,push`.
A `--skip` list counts wherever it falls on a `no-mistakes axi run` line, so `--intent-file <file> --skip ...` is checked and widened too; another tool's `--skip`, such as `git rebase --skip`, is left alone.
The baseline block's own rule line prints the profile's `gate_command`; with none, it prints the crew flow: `no-mistakes axi run --intent-file <file> --skip pr,document,ci,test,intent,review,push`, then `git push origin <branch>`.
A line in `AGENTS.md` or `CLAUDE.md` that pushes with a plain `git push no-mistakes` sends no skip list, so the gate runs its agent steps.
Its test step can then stop at an approval question that no crew push answers, and the run waits.
`baseline check` shows such a line as a gap on rule 21, with its file and line, and does the same for a bare gate run, a bare rule line, a `gate_command` in the profile with no full skip list, and a skip list that leaves a step out.
Apply widens a short list but leaves a plain push as written, because the words around it, such as "then PR" or "never origin", must change with it.
The skill offers you the crew flow in its place.

## Who owns the proof

Every project has one proof owner, named in `.baseline/profile.json` as `proof_owner`.
`local` is the default: the push hook asks for a gate run on the pushed tree, as above.
`ci:<workflow file>`, such as `ci:.github/workflows/ci.yml`, says the project's own workflow runs the gate on every pull request.
The hook then asks for no gate run.
One reader, `baseline proof-owner`, decides, and the hook, `baseline check`, `baseline apply` and rules 11, 12 and 14 all ask it.
It answers `ci` only when all three hold, read from the pushed commit when the hook asks and from the working copy otherwise:
1. the named file is under `.github/workflows` and is in the project;
2. it gives a pull request checks: it runs on `pull_request` or `merge_group` for main or master, or on a push that every branch other than main and master gets, with `branches`, `branches-ignore` and `!` read as GitHub reads them;
3. one line of it starts a command that is one of the project's test entries whole: the profile's `test_command`, `commands.test` or a `gates` entry after the test step, never the picker; `pip install pytest` does not run a `pytest` entry, nor `make test-deps` a `make test` entry.

A workflow that gives the pushed commit no run on a pull request, such as one on pushes to main only, or only on tags, a schedule, a manual start or a comment, gives a pull request no checks.
A `types`, `paths` or `paths-ignore` filter, or `pull_request_target` alone, leaves the answer `local`.
The last runs the base branch's file, not the pushed one.
Rule 3's `no_ci` check reads the same way, so such a workflow is no CI there either, except that it still counts `pull_request_target` and a filter it cannot read.

In every other case, a wrong claim included, it answers `local` with the reason, so a claim fails closed.
The hook prints that reason when it refuses a push.
`baseline check` shows the fact under rule 22.
A `ci` claim the files do not back is a gap there.
In a ci project the tests-lint rule asks for lint only.
The quick check (rule 12) is lint and picked tests, never the whole suite.
The nightly suite (rule 14) may be `none: <reason>` when the claimed workflow also runs on pushes to main, because that run counts as the nightly suite.
`baseline apply` writes the gate's test entry as the picker, or none, never the whole suite.
No project claims `ci` yet, baseline included.

## Pushes from the gate

The gate's run worktrees take their hooks from the gate's own hooks folder, not from `.githooks`, so `baseline apply` puts the shim there too.
In a run worktree the shared hook lets only the gate's push step push: it pushes to the project's URL, never to a named remote.
Every other push from a run worktree is refused, and so is any push while `NO_MISTAKES_GATE` is set, which the gate sets for each agent it starts.
The push-hook rule shows a gap while the gate's hooks folder has no shim.

## Pushes from a shared clone

Some coding tools keep one clone of a project and give each task its own linked worktree of it.
Such a clone starts with no hook folder, so a push from any of its worktrees runs no hook, and `baseline check` shows gaps on the push-hook and issue-first rules there.
Run `baseline apply .` once in any one of its worktrees.
Git keeps the hook folder in the clone's shared settings, so every worktree of that clone, present and later, then runs the hook.
When apply has nothing else to write, it commits nothing on the task branch.

The hook reads the gate's runs with `no-mistakes axi status`, which knows a clone only after `no-mistakes init` has run in it.
So in a clone whose `no-mistakes` remote points at a gate set up from another clone, every push to `origin` is refused, gated or not, and that status command says the repository is not initialized.
`baseline check` asks the same command, so it shows a gap on the push-hook rule there that names the fix, and it shows one wherever the command fails.
Run `no-mistakes init` once in any one of its worktrees before apply: it gives the clone a gate of its own and points the remote there, and apply then puts the shim in that gate's hooks folder.

## Lint

The gate's lint is one command, `baseline lint .`, so every step runs and every failure is listed.
The project's own lint commands live in the profile as named `lint_steps`, one command each.
A step that fails is a finding when its output names a file and line, as compilers and linters do.

```mermaid
flowchart LR
    prof[".baseline/profile.json<br/>lint_steps: swift-format,<br/>golangci-lint, generator check"]
    run["baseline lint .<br/>every step, never stopping<br/>six searches, size check,<br/>secret scanner<br/>fails on a new finding"]
    known[".baseline-lint-known<br/>check, path, count<br/>written by apply<br/>may shrink, never grow"]
    prof --> run
    run <--> known
```

Today's findings are listed by `baseline apply`, so a new linter starts strict without a mass fix first.
A file may not gain findings, and apply lowers a count when a file has fewer.
A check that is not on the list yet fails until apply lists it.
A step that exits without naming a file and line, such as a linter not installed on this computer, counted nothing.
Apply then keeps that step's listed findings as they were, and leaves a step not yet listed off the list until it runs.

Each language needs a step that runs its linter: swift-format or swiftlint for Swift, ruff for Python, golangci-lint for Go, eslint or biome for JavaScript and TypeScript, checkstyle, spotbugs, pmd or spotless for Java, shellcheck for shell.
A file generator gets a step that runs it and fails when its output differs from the committed files.
Where the code has layers, a step checks their imports: golangci-lint's depguard for Go, package targets for Swift.

A folder whose files a tool writes, such as a design tool's export, is named in the profile's `generated_folders`, such as `["docs/design-export"]`.
The size limit, the six searches and the linter for each language skip it, as they skip dependency and build folders such as `node_modules`.
The secret scanner still reads it.

The six searches:

| Search | Finds | In |
| --- | --- | --- |
| `one-sentence` | A line of prose with more than one sentence | Markdown files, outside code, tables and the baseline's own blocks |
| `test-asserts` | A test function that asserts nothing | Python, Go, Swift, Java and JavaScript tests |
| `test-sleep` | A fixed sleep; a test waits for state instead | All tests |
| `test-process` | A test that starts a program | Unit tests; UI, end-to-end and integration folders may |
| `ui-structure` | A control found by its place on screen, not its name or role | UI and end-to-end tests |
| `test-retry` | A test retry setting, such as pytest reruns, a Jest or Vitest retry count, Xcode's retry on failure or Surefire's `rerunFailingTestsCount` above 0; never listed, so each one fails | Tests and test runner settings |

A line that must stay takes the marker `baseline:allow-<search>`, such as `baseline:allow-test-sleep`.
`baseline lint --fix` puts each sentence on its own line, indented under its list item.
It rewrites only a doc that fails, so a doc within its listed count stays as it is.

## Test rules

`rules/test-rules.md` holds the rules for whoever writes or fixes a test, and the seventh working rule points every project to it.
It asks three things of each test: it answers to six words (intent, fixture, failure, layer, owner and gate), it can fail, and its author saw it fail once.
It also names how often the picker runs a test (T4): three times for each edited test file with no retries, and alone once, where the project's profile names `baseline tests`.

The program checks the split between unit and integration tests.
The profile names `unit_tests`, the command that runs only unit tests, and `unit_time_limit`, the seconds it allows one test, at most 60.
It also names `nightly_label`, the label that sends a test needing a network, a simulator or a real service to the nightly suite.
Either command or label may be `none: <reason>`.
A project with a nightly label must name its nightly suite.

## Gated projects

`rules/rules.json` also lists the gated projects: the projects whose checks the push guard in your dotfiles projects runs before a push from Claude Code.
Each project's checks mirror its own CI workflow, or its test command where it has none.
Both dotfiles projects ask the program for the list, so neither keeps a copy by hand.

```mermaid
flowchart LR
    rules["rules/rules.json<br/>gated_projects: name to checks"]
    cmd["baseline gated [repo]<br/>no repo: the names<br/>a repo: its checks as JSON lines"]
    guard["Push guard in dotfiles<br/>and dotfiles-linux<br/>runs the checks before a push"]
    rules --> cmd --> guard
```

A repo that is not gated exits with 1.
A list a guard could not run, such as a check written as one string, exits with 2 for every repo, so a guard never runs half of it.
To gate a project, add it under `gated_projects` with the commands its CI runs, each written as a list of words.

## Usage

| Command | What it does |
| --- | --- |
| `baseline` | State of the project, the two-line rule file summary, this page's link |
| `baseline check [project]` | One line per rule. Exit 1 when a gap exists. Changes nothing |
| `baseline apply [project]` | Writes and commits missing pieces on the current branch, or on a new `chore/baseline-setup` from the default branch or a detached head. Never pushes |
| `baseline lint [project]` | Runs every lint step in the profile, then the baseline's searches, the size check and the scanner, and lists every failure. Exit 1 when a finding is new or a listed count grew. With `--fix` it first splits doc lines that hold more than one sentence, in each doc that fails |
| `baseline doctor` | Tools and per-computer pieces, present or missing |
| `baseline fleet` | Checks every project on the fleet list in `rules/rules.json`, one line each, for the weekly audit. Each project is searched for in the folders named by `BASELINE_PROJECTS` (separated like `PATH`), by default `~/Dev/github.com/rojcarranza` and the Infinitary fleet folder. A project whose check fails to run shows as ERROR. Exit 1 when one is out of step, in error or not found |
| `baseline gated [repo]` | The gated projects, or one project's push-guard checks as JSON lines. Exit 1 when it is not gated |
| `baseline scan [project]` | The secret scanner. Never prints a value. A line that is not a secret takes the marker `baseline:allow-secret`; only you decide that |
| `baseline size [project]` | The size check: a warning from 900 lines, a failure for a file over 1,000 lines that is new, or any listed file that grew |
| `baseline tests [project]` | The test picker for a project's gate test entry, which runs only the tests the change reaches (see "The test picker"); `--list` prints the choice and runs nothing, `--base=<ref>` names the branch to compare with, and it exits 1 when a run fails or the time budget runs out |
| `baseline proof-owner [--commit=<ref>] [project]` | Who owns the project's proof, `ci` or `local`, with the reason on one line; reads the pushed commit when `--commit` is given (see "Who owns the proof") |
| `baseline readme` | Checks this page's seven rules against `rules/rules.json` |

Exit codes: 0 ok, 1 a gap or finding, 2 a usage error.

The 22 rules, in `rules/rules.json`, each with an owner, an enforcer and when it applies:

| # | Rule | Owner | Enforced by | When |
| --- | --- | --- | --- | --- |
| 1 | One rule file with a one-line pointer | project | check program | day 0 |
| 2 | The rule file stays small: 1,500 words at most, and every path it names exists | project | check program | day 0 |
| 3 | Gate settings: no PR-Agent entry, no AI review step | project | check program | day 0 |
| 4 | Direct pushes refused by a hook | baseline | git hook | day 0 |
| 5 | The agent may not skip the push hook: no `git push --no-verify` | project | Claude Code | day 0 |
| 6 | Secrets never committed | baseline | gate | day 0 |
| 7 | No code file over 1,000 lines, a warning from 900 | baseline | gate | day 0 |
| 8 | Issue first, named branches: passes only where the baseline push hook runs | computer | guard, branch check by the baseline push hook | day 0 |
| 9 | GitHub settings: delete merged branches; public projects protect main | github | check reads; a change asks you | day 0 |
| 10 | Secrets live in Infisical | project | check program | first secret |
| 11 | Tests and lint in the gate | baseline | gate | first code |
| 12 | One quick-check command, named in the profile and the rule file | project | check program | first code |
| 13 | A test picker command, or `none: <reason>` | project | check program | first tests |
| 14 | A nightly full suite on main, or `none: <reason>` | project | check program | first tests |
| 15 | A vision file | project | reminder | about 30 merges |
| 16 | backpass settings | project | reminder | after 2 sessions |
| 17 | The gate's lint is `baseline lint`: every step runs, a linter for each language, today's findings listed | baseline | gate | first code |
| 18 | Only listed npm packages run install scripts | project | check program | first npm package |
| 19 | Unit tests apart from integration tests: a unit command with a time limit, and a nightly label | project | check program | first tests |
| 20 | The gate never commits fixes: `auto_fix` is 0 for every step | project | check program | day 0 |
| 21 | Crew pushes run the gate as a check: no rule file line or profile `gate_command` starts the gate with a plain `git push no-mistakes`, a bare gate run or a short skip list | project | check program | day 0 |
| 22 | One proof owner per project: `local`, or `ci:<workflow>` that the files back | project | check program, git hook | day 0 |

## The test picker

`baseline tests` is the gate's test entry in a project whose profile names `"test_picker": "baseline tests"`.
It is a `gates` entry with `after: test`, not `commands.test`: crew pushes skip the gate's test step, and `commands.test` with it.
`baseline apply` writes that entry and moves an existing `commands.test` into it, and `baseline check` reports a gap until an entry runs `baseline tests`.
It compares the branch with the default branch (`origin/HEAD`, then `origin/main`, `origin/master`, `main`, `master`) and adds uncommitted and new files.
It reads the `picker` block from that default branch, so a change cannot loosen its own gate, and uses the branch's own block only while the default branch has none.
A broken `picker` block on the branch still stops the branch's own run, so it never reaches the default branch.

- **Edited tests** run three times in all, then each one alone once, so a test never leans on another test's setup.
- **Tests that read a changed file** run once.
  A test reads a file when its text names the file's path, its file name, or its name without the extension as a whole word.
  A Go test also reads every file of its own package, and a Java test named like a class (`OrderServiceTest`, `OrderServiceIT`) reads that class.
  Imports are not followed further; the nightly full suite catches what this misses.
- **Everything runs** when the change is empty, when it cannot be read, or when it touches shared setup: a build or dependency file such as `package.json`, `go.mod`, `Package.swift`, `pom.xml` or the Xcode project, a pattern in `picker.shared`, or a file in a test folder that is not itself a test.
- **iPhone projects** pick by test target and class: the target is the test file's folder ending in `Tests`, the classes are its `XCTestCase` classes and `@Suite` types, and a file with neither, such as one of top-level `@Test` functions, runs its whole target.
- **The time budget** stops the whole run at `budget_seconds`.
  The first failure stops the rest, and nothing is retried.
- **On Windows** it runs from Git Bash: the commands run with the `sh` on `PATH`, and the budget ends every process a run started.
  It runs the profile's commands as written and never swaps `python3` for `python`, so a profile used on Windows names a Python that Git Bash finds.

The profile's `picker` block:

```json
"picker": {
  "test_files": ["tests/test_*.py"],
  "run": "python3 -m unittest {modules}",
  "run_all": "python3 -m unittest discover -s tests -t .",
  "budget_seconds": 300,
  "shared": ["tests/fixtures.py"]
}
```

`test_files` are file patterns, where `*` also crosses folders.
`run` names the picked tests with `{files}` (paths), `{dirs}` (Go packages such as `./internal/store`), `{modules}` (Python modules), `{only}` (`-only-testing:Target/Class` for `xcodebuild`) or `{classes}` (comma-separated class names, as Maven's `-Dtest=` takes them).
`run_all` is the full suite, and `shared` is optional.
The gate runs `baseline tests` from the computer's `PATH`.

## Project layout

[ARCHITECTURE.md](ARCHITECTURE.md) shows how the parts fit together, one small diagram per question.

```
skills/baseline/SKILL.md   the agent's contract
bin/baseline               the program's entry point
baselinelib/               checks, apply, lint, doctor, fleet, gated, scanner, size check, test picker
rules/rules.json           the rule list, the seven working rules, the tool list, the gated projects, the fleet list
rules/test-rules.md        the test rules every project's rule file points to
hooks/pre-push             the shared hook the project shims point to
templates/                 the starter AGENTS.md and the hook shim
tests/                     sample projects and the report each one must print
scripts/gate               what the gate runs: tests and the project's own check
ARCHITECTURE.md            how the parts fit together, drawn in Mermaid
```
