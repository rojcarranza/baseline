<h1 align="center">baseline</h1>

<h3 align="center">One standard setup for every personal project, checked by a program.</h3>

Every new project starts the same way: a rule file for the coding agent, a gate before push, a push hook, a secret check, a limit on file size.
Set up by hand, each project drifts from the last one, and nothing says which pieces are missing.

**baseline** is a skill and a check program.
The skill reads a project, new or existing, and tailors the parts that depend on it.
The program checks 21 rules, writes the fixed pieces on a branch, and tells you what is missing on the computer.
You approve one pull request.

- **Checked, not remembered** - each rule names one owner and one program that enforces it.
- **Works on existing projects** - the skill reads the code and setup first, then the program fixes what is missing.
- **One copy per computer** - projects keep short files that point to it, so one change reaches every project.
- **Safe by default** - the program never pushes, never installs a tool, never changes a GitHub setting and never reads a secret value.

## Install

baseline needs git and Python 3.9 or newer.
Clone this project into `~/.baseline` and run its install script, which links the `baseline` command into `~/.local/bin` and the `/baseline` skill into `~/.claude/skills`:

```
git clone https://github.com/rojcarranza/baseline.git ~/.baseline && sh ~/.baseline/install.sh
```

Or run the script straight from GitHub, and it makes the clone itself:

```
curl -fsSL https://raw.githubusercontent.com/rojcarranza/baseline/main/install.sh | sh
```

The clone goes over HTTPS, so it needs no GitHub account or key.
It prints one line for each piece and what happened to it, then any notes, then the next step.
When `~/.local/bin` is not on your PATH, the script says so; add it in your shell's startup file.

To update, run the script again: `sh ~/.baseline/install.sh`.
It moves the copy to the newest commit on main, and a failed fetch leaves the copy as it was.
The script owns the copy, so it refuses to update one with changed files, commits of its own or another branch checked out rather than discard them.

To keep the copy current by itself, add `--schedule`:

```
sh ~/.baseline/install.sh --schedule
```

| System | Scheduler | Refreshes | Log |
| --- | --- | --- | --- |
| macOS | launchd job `baseline-refresh` | At sign-in and every 24 hours | `~/Library/Logs/baseline-refresh.log` |
| Linux or WSL with systemd | systemd user timer `baseline-refresh.timer` | 2 minutes after sign-in, then daily | `journalctl --user -u baseline-refresh` |
| Linux or WSL without systemd | cron | At start-up and daily at 12:00, while the cron service runs | `~/.local/state/baseline/refresh.log` |
| Windows, in Git Bash | Task Scheduler task `baseline-refresh` | Daily at 12:00, or once the computer is on after a missed run | `~/.local/state/baseline/refresh.log` |

`--unschedule` removes the refresh and leaves the copy and the links.
`sh ~/.baseline/install.sh --help` lists the options and these settings, each an environment variable:

- `BASELINE_HOME` names the copy's folder, `~/.baseline` by default.
  Every project's push hook looks for the copy there too, so set it for every program that runs git, not only for the script.
- `BASELINE_BIN` names the folder for the command, `~/.local/bin` by default, or `~/bin` in Git Bash.
- `BASELINE_URL` names the project the first run clones, such as a fork.

On Windows, run the script in Git Bash.
Git Bash makes no real links by default, so the command in `~/bin` is a two-line script that starts the copy's program, and the skill folder is a junction.
The script prints a note when the installed command does not start, such as when no Python 3.9 or newer is on the PATH.
In WSL, run the script inside the Linux system, and turn on systemd in `/etc/wsl.conf` for the timer; without it the refresh falls back to cron.

To remove baseline, run `sh ~/.baseline/install.sh --unschedule`, then delete the copy, the command and the skill link.
They are `~/.baseline`, `baseline` in `~/.local/bin` or in `~/bin` in Git Bash, and `~/.claude/skills/baseline`, or the folders `BASELINE_HOME` and `BASELINE_BIN` name instead.

## Quick start

Start the skill in the project's folder:

```
/baseline
```

Or run the program directly:

```
baseline
baseline check .
baseline compliance .
baseline apply .
```

With no command the program prints the project's state with its compliance figure, a two-line summary of the rule file setup and the link to this page.
`baseline help` lists the current commands and options.

### The compliance figure

The figure is the rules met over the rules that apply, written `N of M (P%)` with the percent rounded down.
A rule is met when it passes; a warning or a gap counts in M and not in N, and a rule not yet asked, or one a work project turns off, counts in neither.
At 100% nothing is left to do: a warning counts against the figure like a gap.
`baseline compliance` prints each rule, then one fix for each cause, who acts (`apply`, `profile` or `you`), and the figure.

## What it needs

- A git working copy.
- Python 3.9 or newer. The program adds no packages. A profile that names a `checks_file` needs Python 3.11 or newer, which reads TOML.
- A system that runs `sh`: macOS, Linux, Git Bash on a Windows PC, or Ubuntu on WSL.
  Plain PowerShell and `cmd` are not supported.
- The `baseline` command on your PATH and a copy of this project in `~/.baseline`, or the folder named by `BASELINE_HOME`. The install script sets up both (see Install).
- `baseline doctor` lists the eleven tools and the per-computer pieces as present or missing, names the Python and the shell it found, and warns about a WSL working copy on a Windows drive and about a lint tool that is a Windows program. It installs nothing.
  kun and vision are skills with no command, so doctor counts each one as present when `~/.claude/skills/<name>/SKILL.md` exists; the other nine are commands on your PATH.

The eleven tools are no-mistakes, backpass, kun, lavish-axi, quota-axi, chrome-devtools-axi, gh-axi, vision, treehouse, tasks-axi and cargo-llvm-cov.
Nine of them only need to be on the computer.
backpass and vision also leave a file in a project, once the project can use it.

### Windows and WSL

- **Git Bash on a Windows PC**: the install script puts the command in `~/bin` as a two-line script, because Git Bash copies a link instead of making one; adding `~/.baseline/bin` to PATH works too.
  The `baseline` command and the shell scripts start under Git Bash when only `python` exists or `python3` is the Microsoft Store stub.
  It tries `python3`, then `python`, then `py`, and takes the first that is Python 3.9 or newer.
- **Ubuntu on WSL**: keep the working copy under your Linux home folder, not under `/mnt/c`, and install the lint tools in Ubuntu so they read Linux paths.
  `baseline doctor` warns about both.
- **Line endings**: a `.gitattributes` keeps every script, hook, template and test sample in LF, so a clone made with `core.autocrlf=true`, the default of Git for Windows, still runs.
  `baseline apply` adds the line `.githooks/* text eol=lf` to a project's own `.gitattributes`, unless a line already keeps LF for the hooks.

## Use at work

A work project lives on Bitbucket, builds on Bamboo, tracks work in Jira and uses Copilot Chat in VS Code, without Copilot CLI.
One profile fact marks it: `"work": true` in `.baseline/profile.json`.
The skill proposes it from the files, such as a Bamboo spec, a Bitbucket remote or Jira keys in the branches and commits, and you confirm.
Personal projects never see these rules, and nothing about an employer is in this project: the Jira key pattern is Jira's own, and each project's profile names its branch prefixes and its secret store.

Nothing commits, pushes or opens a pull request by itself in a work project, and `no-mistakes` is never used.
You review the changes, then commit, push and open the pull request by hand.
`baseline apply` writes the pieces and leaves them uncommitted, then prints the command that commits them, with a message that starts with the Jira key of the branch.
Every run names each piece that is still uncommitted, so the command from the last run commits the whole setup.
On the default branch, or on a branch without a key, it stops and asks you for a branch named `<prefix>/<KEY>-<topic>`.

| Rule | At work |
| --- | --- |
| 1 | `AGENTS.md` only, with a work block; no `CLAUDE.md` is written. Text in `.github/copilot-instructions.md` stops `apply`: decide with the team where the rules live first |
| 4 | A Copilot `preToolUse` guard refuses `--no-verify`, force pushes, `core.hooksPath` changes, git aliases that hide them and joined line continuations. In a work project it also refuses every `git commit`, `git push`, `git merge`, `git pull`, `git rebase`, `git revert`, `git cherry-pick` and `git am` the agent runs, so you make each commit and push by hand, in your own terminal; the project is the folder the agent works in, read from its profile. It sits in `~/.copilot/hooks/baseline-guard.json`, which VS Code's Copilot and Local session targets both read, so no teammate is blocked; with `COPILOT_HOME` set it sits in `$COPILOT_HOME/hooks`, which only the Copilot target reads; `baseline guard --write` puts it there and removes the copy earlier versions kept in `~/.copilot/settings.json`, and `baseline doctor` checks it |
| 7 | Branches are `<prefix>/<KEY>-<topic>` with the prefixes the project's profile names (`branch_prefixes`, read from the project's branches), plus `release/<version>` and `hotfix/<version>`. A `commit-msg` hook refuses a subject that does not start with a Jira key. The push hook reads only the commits a push adds |
| 8 | Reads nothing: a Bitbucket project's settings are the team's |
| 9 | The profile's `secret_store` names where secrets live, and the work block says so |
| 19 | The work block tells the agent never to commit, push or open a pull request, and to stop for your review; `no-mistakes` is never used |
| 14, 15 | Off |
| 21 | Report only: the untested lines of a change are listed and never refused |

Doctor, in a work project, lists git, Python, the hook path, the guard and the project's linters, and none of the personal tools.

### Install on a Windows PC, by hand

In Git Bash:

```
git clone https://github.com/rojcarranza/baseline.git ~/.baseline
echo 'export PATH="$HOME/.baseline/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
baseline guard --write
```

In Ubuntu on WSL, run the same lines: WSL keeps its own copy in its Linux home folder.
Keep work clones in the Linux home, not under `/mnt/c`, and install the project's linters inside WSL.
If the clone stops on an ssh error, your git settings rewrite https to ssh: put `GIT_CONFIG_GLOBAL=/dev/null` in front of the clone once.
Then run `baseline doctor` inside a work clone once its profile has `"work": true`: doctor reads the profile, so it lists only the work pieces from then on.
In a new clone with no profile yet, it shows the personal list instead (the eleven tools and the personal rule file, ending "add the missing items" with exit 1).
Ignore that list at work: the Copilot Chat setup below writes the profile, and doctor run after it lists the work pieces.
Update later with `git -C ~/.baseline pull --ff-only`.

### Turn the hooks on in every new clone

Git keeps the hook path in each clone's own settings, so a new clone of a work project starts with its hooks off: a commit without a Jira key and a push with no gate run both go through.
Run this once in every new clone, on any branch, before your first commit, on a computer where baseline is installed:

```
git config core.hooksPath .githooks
```

That covers a teammate's clone, your second computer and a fresh clone of your own.
Until you run it, `baseline doctor` in the clone lists the hook path as missing and names this command.
The gate's first run also sets it, so until then a commit without a key is caught only when you push, and a push made before that run is not checked at all.

### Let Copilot Chat set up a project

1. On a Windows PC with Git Bash, add this entry to your VS Code user `settings.json` (Preferences: Open User Settings (JSON)), so the agent's commands run in Git Bash, where `baseline` is on the PATH:

   ```json
   "chat.tools.terminal.terminalProfile.windows": { "path": "C:\\Program Files\\Git\\bin\\bash.exe" }
   ```

   That path is where Git for Windows installs by default; use yours if it differs.

   For WSL, open the project with the WSL extension instead; its agent runs bash already.
2. Optional: copy `~/.baseline/skills/baseline` into `~/.copilot/skills` to get `/baseline` in the chat menu.
3. Open the project and trust its folder when VS Code asks: a new clone opens in Restricted Mode, which turns agents off.
   Then pick the chat's Session Target: **Local** in Git Bash, **Copilot** in WSL.
   The Copilot target runs its commands in PowerShell and ignores the setting from step 1, so in Git Bash it cannot find `baseline`.
   VS Code removes the Local target in February 2027.
   Last, open Hooks in VS Code's Agent Customizations editor and check that the guard is listed under User: both targets read it from `~/.copilot/hooks/baseline-guard.json`, and an organization can turn hooks off, in which case rule 4 can pass while the guard never runs.
4. In the project's terminal, create and switch to the keyed branch yourself, such as `git switch -c feature/PROJ-123-baseline-setup`, with a prefix the project's branches already use.
5. Switch Copilot Chat to agent mode, and paste the prompt below with your Jira key.
6. When it finishes, read every change on the branch.
   Then run the commit command the last `apply` printed, run `baseline gate`, run `git push origin <branch>`, and open the Bitbucket pull request with the key in its title.

The prompt:

```
Set up this repository to my baseline standard.
Use agent mode and run every command in this terminal; Copilot CLI is not available.
1. Run `baseline help`. If the command is not found, stop and tell me; do not install anything.
2. Read ~/.baseline/skills/baseline/SKILL.md and follow it from top to bottom, using its work steps. It is the whole contract, and its stop list wins over anything below.
3. This is a work project: it lives on Bitbucket, builds on Bamboo and tracks work in Jira. Say so in .baseline/profile.json as the skill's work steps describe, and show me what you read before you write it.
4. The Jira key for this setup is PROJ-123. Never create or switch branches: if the current branch carries no key, stop and tell me.
5. Read each profile value from this repository's files, and branch_prefixes and default_branch from its remote branches, as the work steps say. Ask me before you write any value you could not read there.
6. `baseline apply` sets core.hooksPath to .githooks, which turns on the hook that refuses a commit without the key: keep that setting. Never unset or change core.hooksPath yourself, never use --no-verify and never force a push.
7. Stop for my review only after every work step, filling the AGENTS.md placeholders included. Never commit, push or open a pull request: I review the changes and commit them by hand.
8. Never edit Bamboo Specs or Bitbucket settings. Never install a tool, print a secret or open a website.
Finish with what you found, what the program wrote, what you wrote, and what is left for me.
```

Copilot Free is enough: it includes agent mode and skills, so `/baseline` shows in the chat menu after step 2, and one setup run uses a few of its monthly AI credits.
Copilot Pro is needed only if that allowance runs out.

## How it works

```mermaid
flowchart LR
    read["Read the project<br/>languages, tests, lint,<br/>rule files, hooks, long files<br/>(the skill)"]
    check["Report 21 rules<br/>baseline compliance: the figure,<br/>a fix for each cause<br/>(the program)"]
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
2. Run `baseline gate`, then `git push origin <branch>`.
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
   In a terminal the rows are grouped by status, gaps last and just above the summary, with a long message wrapped under its own row; through a pipe, as an agent reads it, each rule keeps its one line.
4. **It adds.** On a new branch, never pushed: `AGENTS.md` with the baseline block, a one-line `CLAUDE.md`, `.githooks/pre-push`, a deny rule that keeps the agent from skipping the push hook with `git push --no-verify` in any position (the blanket `Bash(git push:*)` it wrote before is removed; a project's own entries stay), `.env` in `.gitignore`, the list of code files already over 900 lines and the list of today's lint findings. A project's own `CLAUDE.md` moves into `AGENTS.md` with its history kept. Outside the branch, it sets the hook folder in the working copy and, where a `no-mistakes` remote names a gate repository with a hooks folder, puts the hook's shim there too.
   It writes no gate settings file, and it never changes one a project already holds.
5. **It asks you** only for what is yours: a command it cannot find, two rule files that both hold text, a hook the project wrote (in `.githooks` or the gate's hooks folder), a suspected secret.
6. **It starts a README from the template:** when the project has no README, or you ask it to tidy one, the skill starts from `templates/README.md` and keeps to the budgets in [docs/readme-rules.md](docs/readme-rules.md).
   The budgets: an opening sentence of 25 words or fewer, 150 words or fewer above Install, the first command within 60 lines, 5 to 8 sections, under 1,200 words, 0 to 3 badges and one sentence per line.
   It adds no rule and no check.

## No gate settings file

`baseline gate` takes its lint from `baseline lint` and its tests from the profile, so no settings file for another tool is part of the standard.
`baseline apply` writes none and `baseline check` reads none: the report is the same with a `.no-mistakes.yaml` in the project and without one.
A settings file a project already holds stays as it is.
The tool itself is an optional second opinion outside the app: run it by hand when you want an AI review of a change, and the hook still lets that push reach its remote.

## Pushes to origin

One command, `baseline gate`, owns a crew push's checks, so no second tool sits in the push path and each check runs once.
It refuses a working copy with uncommitted changes, so it checks what the push carries.
On the committed tree it runs the profile's lint steps through `baseline lint`, then the project's test entry, and lists every failure in one report.
The test entry is `baseline tests` where the profile names the picker, else the profile's `test_command`, then each command in the profile's `extra_tests` list.
Where the profile names a `coverage_file` and the gate runs the full suite, a coverage step follows the tests and lists the change's untested lines (see "Changed-line coverage"); it never fails the gate under the shipped `report` form.
Extra tests are for checks the picker and the test command do not reach, such as guard scripts; they always run, ci project included.
A project whose ci owns the proof runs the picker and the extra tests, never `test_command`.
It does not rebase and needs no intent file.
The gate runs nothing of no-mistakes.

On a pass it writes a record named for the checked tree in the clone's shared git folder, under `baseline/gate-records`, so every linked worktree of the clone sees it.
A second run at a tree with a record passes at once, and a commit that leaves the tree alone, such as a reworded message or a rebase onto the same files, keeps it.
Every run appends one line to `baseline/gate.log` there: the time, the tree, the result (`pass`, `pass-recorded`, `fail` or `refused-dirty`) and the seconds each step took.
The first run in a clone turns the push hook on, `core.hooksPath` set to `.githooks`, when the shim is there and the setting is unset.

The shared hook lets a push reach the gate's remote, `no-mistakes`, as before: the owner's own pushes there only have their branch name checked.
It lets a branch reach `origin` when its tip's tree has a record.
Three pushes to `origin` need no record: a `tmp/<words>` branch, which the app pushes only to request checks, a commit of a project whose ci owns the proof (see "Who owns the proof"), and a commit already on origin's default branch, such as the dry run a task makes before its first edit (git runs the hook on `--dry-run`).
Any other push to `origin` is refused, as is any other remote.
The refusal says there is no gate record for the tree, names the proof owner's reason, and says to run `baseline gate`.
The baseline block's rule line says it: run `baseline gate`, then `git push origin <branch>`.
`baseline apply` rewrites a `no-mistakes axi run` text in `AGENTS.md` or `CLAUDE.md`, and a `git push -o no-mistakes.skip=... no-mistakes <branch>` one, to `baseline gate`.
`baseline check` shows a line that still starts a no-mistakes run or pushes to its remote as a gap on rule 19, with its file and line; apply leaves a plain push as written, because the words around it, such as "then PR" or "never origin", must change with it.
A `gate_command` in the profile is no longer read, and rule 19 shows it as a gap.
The quick check (rule 11) is the same run: the rule file names `baseline gate`.

## Who owns the proof

Every project has one proof owner, named in `.baseline/profile.json` as `proof_owner`.
`local` is the default: the push hook asks for a gate record for the pushed tree, as above.
`ci:<workflow file>`, such as `ci:.github/workflows/ci.yml`, says the project's own workflow runs the gate on every pull request.
The hook then asks for no record.
One reader, `baseline proof-owner`, decides, and the hook, `baseline check`, `baseline apply`, `baseline gate` and rules 10 and 13 all ask it.
It answers `ci` only when all three hold, read from the pushed commit when the hook asks and from the working copy otherwise:
1. the named file is under `.github/workflows` and is in the project;
2. it gives a pull request checks: it runs on `pull_request` or `merge_group` for main or master, or on a push that every branch other than main and master gets, with `branches`, `branches-ignore` and `!` read as GitHub reads them;
3. one line of it starts a command that is one of the project's test entries whole: the profile's `test_command`, never the picker; `pip install pytest` does not run a `pytest` entry, nor `make test-deps` a `make test` entry.

A workflow that gives the pushed commit no run on a pull request, such as one on pushes to main only, or only on tags, a schedule, a manual start or a comment, gives a pull request no checks.
A `types`, `paths` or `paths-ignore` filter, or `pull_request_target` alone, leaves the answer `local`.
The last runs the base branch's file, not the pushed one.

In every other case, a wrong claim included, it answers `local` with the reason, so a claim fails closed.
The hook prints that reason when it refuses a push.
`baseline check` shows the fact under rule 20.
A `ci` claim the files do not back is a gap there.
In a ci project the tests-lint rule asks for lint only.
The gate run of such a project is lint, picked tests and extra tests, never the whole suite.
The nightly suite (rule 13) may be `none: <reason>` when the claimed workflow also runs on pushes to main, because that run counts as the nightly suite.

### Baseline's own checks

Baseline's workflow, `.github/workflows/checks.yml`, runs `scripts/gate` under coverage.py, then `baseline coverage` on the LCOV file it writes, then `baseline lint .` on every pull request to main and on every push to main, on Linux, macOS and Windows, where the suite and lint run in Git Bash.
A second workflow, `.github/workflows/install.yml`, runs the install script's whole journey with each system's real scheduler on Linux, macOS and Windows, when the script or that workflow changes.
Baseline is a public repository, so GitHub's standard runners cost nothing.
No step calls a model.
Baseline's profile names `proof_owner` as `ci:.github/workflows/checks.yml`, so its push hook asks for no gate record and its gate runs lint only.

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

The record lives in the clone's shared git folder, so a gate run in any worktree of the clone covers a push from any other worktree at the same tree.

## Lint

The gate's lint is one command, `baseline lint .`, so every step runs and every failure is listed.
The project's own lint commands live in the profile as named `lint_steps`, one command each.
A step that fails is a finding when its output names a file and line, as compilers and linters do.
The file and line may start the line, as in `path:line: message`, or sit on a line of their own under the message, as in ruff's default `--> path:line:col`, and both count the same.
ESLint's default format names the file alone on a line with each finding's `line:col` under it, and shellcheck's default writes `In path line N:` with one `^--` line under it for each finding; both count as many findings as a one-line format, such as `shellcheck -f gcc` or ESLint's `unix` formatter, which ESLint 9 moved out of its core into the eslint-formatter-unix package.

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

Each language needs a step that runs its linter: swift-format or swiftlint for Swift, ruff for Python, golangci-lint for Go, eslint or biome for JavaScript and TypeScript, checkstyle, spotbugs, pmd or spotless for Java, shellcheck for shell, and for Rust both `cargo fmt --check` and `cargo clippy` with warnings as errors (`-D warnings`).
A step that runs a package script by name, such as `npm run lint`, `pnpm lint` or `npm --prefix web run lint`, counts the linter that script names in its package.json, and a script that runs another script by name counts that one's linter too.
A run the check does not follow, such as one across a workspace's packages or through turbo or npm-run-all, counts only when the step names its linter itself, such as `npx eslint .`.
A file generator gets a step that runs it and fails when its output differs from the committed files.
Where the code has layers, a step checks their imports: golangci-lint's depguard for Go, package targets for Swift.

A folder whose files a tool writes, such as a design tool's export, is named in the profile's `generated_folders`, such as `["docs/design-export"]`.
The size limit, the six searches and the linter for each language skip it, as they skip dependency and build folders such as `node_modules`.
The secret scanner still reads it.

The six searches:

| Search | Finds | In |
| --- | --- | --- |
| `one-sentence` | A line of prose with more than one sentence | Markdown files, outside code, tables and the baseline's own blocks |
| `test-asserts` | A test function that asserts nothing | Python, Go, Swift, Rust, Java and JavaScript tests |
| `test-sleep` | A fixed sleep; a test waits for state instead | All tests |
| `test-process` | A test that starts a program | Unit tests; UI, end-to-end and integration folders may |
| `ui-structure` | A control found by its place on screen, not its name or role | UI and end-to-end tests |
| `test-retry` | A test retry setting, such as pytest reruns, a Jest or Vitest retry count, Xcode's retry on failure, Surefire's `rerunFailingTestsCount` above 0 or a `retries` setting in cargo-nextest's `nextest.toml`; never listed, so each one fails | Tests and test runner settings |

In Rust a file in `tests/` or named `*_test.rs` is searched whole, helpers included.
Any other Rust file is searched only inside the functions marked `#[test]` or `#[tokio::test]`, since the product's own code may sleep, start programs or hold retry text.
A file in the crate's `tests/` folder is an integration test, which may start programs; a `tests` folder under `src` is unit test code.

A line that must stay takes the marker `baseline:allow-<search>`, such as `baseline:allow-test-sleep`.
`baseline lint --fix` puts each sentence on its own line, indented under its list item.
It rewrites only a doc that fails, so a doc within its listed count stays as it is.

## Public projects and the project's own check file

A project that is public sets `"public": true` in its profile.
Its block then names the test rules by their public address, `https://github.com/rojcarranza/baseline/blob/main/rules/test-rules.md`, so no line points at `~/.baseline`.
The profile's `test_rules` overrides that: a path inside the project, an address, or `none` to leave the test rules to the project.
A public profile with `"uses_secrets": false` also gets no Infisical line in its block; a private project keeps it whatever its profile says.
Cargo's `target` folder is never read.

A project that keeps its check commands in its own file names it as `checks_file` in the profile, such as `"checks_file": "roj.toml"`.
The file's `[checks]` table gives each command a name: `test` is the test entry and every other name is a lint step.
The profile then holds no `test_command` or `lint_steps` of its own, and a second copy is an error.
The proof owner reads the same test entry, so a workflow that runs `cargo nextest run` on pull requests, on any number of systems, makes `ci:<workflow>` hold.

## Changed-line coverage

Rule 21 asks that every line a change adds or edits is run by a test, deleted, or marked.
A whole-project percentage is not the rule: 100% or 90% of everything punishes old code the change never touched.
The form lives in `rules/rules.json` under `coverage`: `"form": "report"` lists each untested line and never refuses; `"refuse"` also fails a change whose share of run lines is under `min_changed_percent`.
It ships as `report`.

`baseline coverage` reads the coverage file the profile names as `coverage_file`: LCOV, a Go cover profile or JaCoCo XML.
It compares the committed branch with the default branch, as the picker does (`--base=<ref>` names it), and keeps the changed lines the coverage tool counts as coverable.
Rule 21 is also a gap while git does not ignore the coverage file, because the gate refuses a working copy with untracked files; ignore it and the coverage tool's data files, such as `.coverage`.
It prints the share run, `untested: file:line` for each other line, the marked lines, a changed code file the coverage file does not hold, and the coverage file's own total, which is never gated.

A line the tests cannot run where they run, such as Windows-only code on a Mac, takes the marker `baseline:no-cover <reason>` in a comment.
After code it marks that line; alone on a comment line it marks the next code line.
A marked line that ends in a colon or an opening brace marks its body too, the lines indented deeper.
For a brace, the closing line counts as part of the block, as LLVM and V8 count it.
The report lists each marked line with its reason; a marker with no reason leaves nothing out.
Test rule T5 says what to do with an untested line: test the intent it serves, delete it when no intent needs it, or mark it, and never write a test only to cover a line.

Coverage is measured only where the full suite runs, never on the picker's subset:
- A project whose ci owns the proof runs `baseline coverage` as a workflow step after the test entry, and the proof-owner reader confirms that step as it confirms the test entry.
  A runner has no baseline, so an earlier step downloads one fixed version of the public repository and puts its `bin` folder on the path:
  ```
  - name: Put baseline on the path
    run: |
      git clone -q https://github.com/rojcarranza/baseline "$RUNNER_TEMP/baseline"
      git -C "$RUNNER_TEMP/baseline" checkout -q <full commit id of a baseline version>
      echo "$RUNNER_TEMP/baseline/bin" >> "$GITHUB_PATH"
  - name: Changed-line coverage
    run: baseline coverage
  ```
  The pinned commit keeps the project's checks the same from run to run; raise it when you want baseline's fixes.
  Rule 21 is a gap when the claimed workflow has no such step.
  Fetch the full history in that workflow (`fetch-depth: 0`) so the default branch is there to compare with.
- A local project's gate reads the file its full `test_command` wrote, after the profile's `coverage_command` when it names one.
  The file must be newer than the gate's start, so a stale file is a note, not a reading.
  Under the shipped `report` form the gate never fails on coverage, and a failure to measure is a note.
- A local project whose gate runs only the picker names `coverage_command`, a full-suite run that writes the coverage file, or writes `none: <reason>`.

## Test rules

`rules/test-rules.md` holds the rules for whoever writes or fixes a test, and the seventh working rule points every project to it.
It asks three things of each test: it answers to six words (intent, fixture, failure, layer, owner and gate), it can fail, and its author saw it fail once.
T5 covers an untested changed line: test the intent it serves, delete it when no intent needs it, or mark it with a reason, and never write a test only to cover a line.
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
| `baseline` | State of the project with its compliance figure, the two-line rule file summary, this page's link |
| `baseline check [project]` | One line per rule, ending with the words of each fix, grouped by status and wrapped to the window in a terminal. Exit 1 when a gap exists. Changes nothing |
| `baseline compliance [project]` | How far the project is from every rule that applies, and what to do. Prints one line per rule, then one fix for each cause (`apply`: `baseline apply` writes it; `profile`: a fact for `.baseline/profile.json`, read from the project's files; `you`: the owner's decision or a change to the project), then the figure as N of M rules met and a percent rounded down, then the first step. Rules met are passes: a warning keeps the project below 100%, and a rule that is not yet applicable, or that a work project turns off, counts for nothing. Runs no lint or test and changes nothing. Exit 1 when a gap exists |
| `baseline apply [project]` | Writes and commits missing pieces on the current branch, or on a new `chore/baseline-setup` from the default branch or a detached head. Never pushes. In a work project it commits nothing: it writes the pieces and prints the command that commits every piece still uncommitted |
| `baseline gate [project]` | The one run before a push. Refuses uncommitted changes, runs lint then the test entry on the committed tree, lists every failure, and on a pass writes a record for the tree that the push hook reads. A second run at the same tree passes at once. Exit 1 on a refusal or a failure |
| `baseline coverage [--base=<ref>] [project]` | Lists the lines the change adds or edits that no test runs, read from the profile's coverage file (see "Changed-line coverage"). Prints totals, never gates on them; when it cannot measure it prints a note and exits 0, as the gate does |
| `baseline lint [project]` | Runs every lint step in the profile, then the baseline's searches, the size check and the scanner, and lists every failure. Exit 1 when a finding is new or a listed count grew. With `--fix` it first splits doc lines that hold more than one sentence, in each doc that fails |
| `baseline doctor` | Tools and per-computer pieces, present or missing; in a work project, git, Python, the hook path, the Copilot guard and the project's linters |
| `baseline guard [--write]` | A work computer's Copilot `preToolUse` guard: says whether it is in place, and with `--write` writes it to `hooks/baseline-guard.json` in the Copilot folder and removes the copy earlier versions kept in its `settings.json`, keeping every other setting |
| `baseline commit-msg <file>` | The `commit-msg` hook's check: refuses a message whose first line does not start with a Jira key |
| `baseline push-check --commit=<sha> --ref=<ref> --remote-sha=<sha> [project]` | The pre-push hook's question: `work` or `personal` on the first line, then, for a work project, each refused branch name or commit subject the push adds |
| `baseline fleet [list \| add [folder]... \| remove <name or folder>...]` | Checks every project on this computer's watch list at its default branch as origin has it, one line each with its compliance figure and the short commit it checked, for the weekly audit; an empty or absent list says how to add one and exits 0. `add` and `remove` change the list and `list` shows it (see "Choosing the projects baseline watches"). A project whose check fails to run shows as ERROR. Exit 1 when one is out of step, in error or not found |
| `baseline gated [repo]` | The gated projects, or one project's push-guard checks as JSON lines. Exit 1 when it is not gated |
| `baseline scan [project]` | The secret scanner. Never prints a value. A line that is not a secret takes the marker `baseline:allow-secret`; only you decide that |
| `baseline size [project]` | The size check: a warning from 900 lines, a failure for a file over 1,000 lines that is new, or any listed file that grew |
| `baseline tests [project]` | The test picker for a project's gate test entry, which runs only the tests the change reaches (see "The test picker"); `--list` prints the choice and runs nothing, `--base=<ref>` names the branch to compare with, and it exits 1 when a run fails or the time budget runs out |
| `baseline proof-owner [--commit=<ref>] [project]` | Who owns the project's proof, `ci` or `local`, with the reason on one line; reads the pushed commit when `--commit` is given (see "Who owns the proof") |
| `baseline readme` | Checks this page's seven rules against `rules/rules.json` |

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

A work project follows the work versions of rules 1, 4, 7, 8, 9, 14, 15, 19 and 21 in "Use at work".

## Choosing the projects baseline watches

`baseline fleet` checks only the projects you put on this computer's watch list, so you choose what the weekly audit looks at and change it whenever you like.
The rules hold no watch list.

- The list is the file `$XDG_CONFIG_HOME/baseline/projects`, or `~/.config/baseline/projects` when that variable is unset.
  It lives outside the baseline copy, so an update never touches it.
  It holds one project folder per line; a line that starts with `#` is a comment and stays when you add or remove.
- `baseline fleet add [folder]...` adds each folder, by default the current one.
  It stores the top of the main working copy, so a subfolder, a gate run worktree or a task worktree adds its main clone.
  A folder under your home folder is written as `~/...`.
  A folder outside a git working copy is refused and the list stays as it was.
- `baseline fleet remove <name or folder>...` takes a project off the list and never touches the project: its hook, gate and rules stay.
  A name that matches two entries is refused and both folders are listed; give the folder instead.
  A project's name is its folder's name.
- `baseline fleet list` prints each entry's name and folder, MISSING where the folder is gone, then the count.
- `baseline fleet` fetches each listed project's default branch and checks that commit, never the folder as it is, so a clone that lags origin, or sits on a task branch, answers for main.
  The branch is the one `origin/HEAD` names, else the one the remote names, else `main` or `master`.
  Each line carries the compliance figure and the short commit it checked, such as `GAP      beta     2 of 10 (20%)  1a2b3c4: push-hook, size-limit`.
  The fetch moves only the branch's remote-tracking ref: no working copy file, local branch, tag, `FETCH_HEAD` or `origin/HEAD` changes, and it never waits for a password: git's own prompts are off and, on macOS, Linux and WSL, git and ssh run without a terminal.
  When the fetch fails, the line checks the last fetched branch and says why it was not fetched, for example `1a2b3c4 (not fetched: ... does not appear to be a git repository; last fetched origin/main)`.
  A folder with no origin, or none that names a branch, is checked as it is and the line says so.
  The rules that read the clone's own setup, such as the push hook turned on in the clone, still read the clone.
- The file is written whole beside itself and renamed, so a crash never leaves half a list.
  Another computer keeps its own list; copy the file where the folder layout matches.
## The test picker

`baseline tests` is the gate's test entry in a project whose profile names `"test_picker": "baseline tests"`.
It is the gate's test entry: the profile's `test_picker` names it, and `baseline gate` runs it in place of the whole suite.
`baseline check` reports a gap when the picker block is broken.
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
`run` names the picked tests with `{files}` (paths), `{dirs}` (Go packages such as `./internal/store`), `{modules}` (Python modules), `{only}` (`-only-testing:Target/Class` for `xcodebuild`) `{classes}` (comma-separated class names, as Maven's `-Dtest=` takes them) or `{tests}` (`--test name` for each picked file under `tests/`, as cargo and cargo-nextest take them).
A file in a folder of `tests/` is that folder's target only when the folder holds a `main.rs`; any other file there, such as `tests/common/mod.rs`, is shared setup and runs the whole suite.
`{tests}` names `tests/` targets only, so a picker `run` that should also run the unit tests in `src` carries `--lib` beside it, such as `cargo nextest run --lib {tests}`.
`run_all` is the full suite, and `shared` is optional.
`baseline gate` runs the entry with this copy's `bin` folder first on `PATH`, so `baseline tests` is found.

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
docs/readme-rules.md       the twelve README rules and their budgets
tests/                     sample projects and the report each one must print
scripts/gate               the test entry the checks workflow runs: the project's own check and tests
ARCHITECTURE.md            how the parts fit together, drawn in Mermaid
```
