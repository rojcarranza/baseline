# Architecture

How baseline is built, one small diagram per question.
For what it does and how to use it, read the [README](README.md).
For the agent's step-by-step contract, read [`skills/baseline/SKILL.md`](skills/baseline/SKILL.md).

## 1. Bird's-eye view

Who and what baseline talks to.

```mermaid
flowchart LR
    owner([Owner])
    agent[Coding agent]
    base[baseline<br/>skill + program]
    proj[(Project<br/>working copy)]
    rec[(gate record<br/>in the clone's git folder)]
    gh[GitHub]

    owner -->|/baseline, approves one PR| agent
    agent -->|runs| base
    base -->|reads, then writes one branch| proj
    base -->|baseline gate writes| rec
    proj -->|push through the hook, which reads| rec
    rec -->|branch with a record| gh
    owner -->|merges| gh
```

The skill and the program never push, never install a tool, never change a GitHub setting and never read a secret value.
The owner's approval of the pull request is the only way a change reaches the project's default branch.

## 2. Parts

The skill holds the judgment, the program holds everything fixed, and the rules file is the one list both follow.

```mermaid
flowchart TB
    skill[skills/baseline<br/>agent's contract]
    cli[bin/baseline<br/>baselinelib/cli.py]
    libs[baselinelib<br/>checks, apply, lint, picker, ...]
    rules[rules/rules.json<br/>the rule list]
    prof[.baseline/profile.json<br/>facts about one project]
    hook[hooks/pre-push<br/>shared hook]
    inst[install.sh<br/>the copy on this computer]

    skill -->|writes| prof
    skill -->|runs| cli
    cli --> libs
    libs -->|reads| rules
    libs -->|reads| prof
    libs -->|installs shim that points to| hook
    inst -->|links the command to| cli
    inst -->|links the skill to| skill
```

| Part | Path | Job |
| --- | --- | --- |
| Skill | `skills/baseline/SKILL.md` | Tells the agent what to read, ask and stop on. Names no command options. |
| Entry point | `bin/baseline`, `baselinelib/cli.py` | Parses the command, sends it to a module, never asks a question. |
| Checks | `baselinelib/checks.py`, `workflow.py`, `block.py`, `project.py` | One result per rule: pass, gap, warning or not yet, and one fix per cause, each naming who acts: apply, the profile or the owner. Holds the one proof-owner reader, over the working copy or one commit; every reader of file content goes through the project, so a check can answer for a commit. Changes nothing. |
| Report | `baselinelib/report.py` | Lays out the results: one line per rule through a pipe, grouped by status and wrapped to the window in a terminal. For `baseline compliance` it adds each fix, the figure (rules met over rules that apply) and the first step. |
| Apply | `baselinelib/apply.py` | Writes and commits the missing pieces on the current branch; from the default branch or a detached head, on a new `chore/baseline-setup`. Puts the hook's shim in the gate's own hooks folder, for the owner's pushes there. A second run changes nothing. |
| Gate | `baselinelib/gate.py` | The one run before a push: refuses a dirty tree, runs lint then the test entry on the committed tree, then the change's coverage, lists every failure, writes a record named for the tree in the clone's shared git folder and one log line per run, and turns the hook on in a clone. |
| Lint, size, scan | `baselinelib/lint.py`, `size.py`, `scan.py` | The gate's lint: project steps, six searches, the size check and the secret scanner. |
| Test picker | `baselinelib/picker.py` | Runs only the tests a change reaches. |
| Coverage | `baselinelib/coverage.py` | Reads LCOV, a Go cover profile or JaCoCo XML, counts the lines a change adds or edits against the default branch, and lists the untested ones. The gate runs it after the full test run; a ci workflow runs it after the test entry. |
| Install | `install.sh` | Clones or updates the copy in `~/.baseline` over HTTPS, links the command and the skill, and adds or removes a daily refresh with the system's scheduler. Runs on macOS, Linux, WSL and Git Bash, and asks no questions. |
| Work projects | `baselinelib/work.py`, `guard.py`, `hooks/copilot-guard.py`, `hooks/commit-msg` | A profile's `work` fact turns on the work versions of rules 1, 4, 7, 8, 9, 14, 15, 19 and 21. `work.py` holds the Jira key rule for branches and commit subjects; `guard.py` puts the Copilot `preToolUse` guard in its own hook file in the computer's Copilot folder, which VS Code's Copilot session target reads, and its Local target too unless `COPILOT_HOME` moves the folder; the guard also refuses every agent `git commit`, `git push`, `git merge`, `git pull`, `git rebase`, `git revert`, `git cherry-pick` and `git am` where the folder's profile says work. |
| Per-computer | `baselinelib/doctor.py`, `fleet.py`, `gated.py` | Tools present or missing, the weekly audit and its watch list (it fetches each project's default branch and checks that commit, reading the clone only for its own setup), the push guard's check list. In a work project, doctor lists git, Python, the hook path, the guard and the linters only. |
| README rules | `baselinelib/readme.py` | Keeps the README's seven working rules equal to the rules file. |
| Rules | `rules/rules.json`, `rules/test-rules.md` | The 21 rules, the seven working rules, the tool list, the gated projects, and the test rules. |
| Hook | `hooks/pre-push`, `hooks/commit-msg`, `templates/` | The shared hooks, their one-line project shims and the starter `AGENTS.md` and the starter `README.md`. |
| Tests | `tests/` | Sample projects and the exact report each must print. |

## 3. Flows

### A `/baseline` run

```mermaid
sequenceDiagram
    actor Owner
    participant Skill as Skill (agent)
    participant Prog as Program
    participant Proj as Project

    Owner->>Skill: /baseline
    Skill->>Prog: state, then doctor
    Skill->>Proj: read languages, tests, lint, rule files
    Skill->>Proj: write .baseline/profile.json
    Skill->>Prog: compliance
    Prog-->>Skill: one line per rule, each fix, the figure
    Skill->>Prog: apply
    Prog->>Proj: commit pieces on the task branch
    Skill->>Proj: tailor commands and facts
    Skill-->>Owner: hand over, one pull request through the gate
```

### A push through the shared hook

```mermaid
flowchart TD
    push[git push] --> agent{NO_MISTAKES_GATE set?}
    agent -->|yes| refuse
    agent -->|no| where{in a gate<br/>run worktree?}
    where -->|yes, push to a URL| step[the gate's push step<br/>reaches the project]
    where -->|yes, to a named remote| refuse
    where -->|no| remote{which remote?}
    remote -->|other| refuse[refused]
    remote -->|no-mistakes| name{branch named<br/>type/topic?}
    remote -->|origin| name
    name -->|no| refuse
    name -->|yes, no-mistakes| gate[the owner's gate runs]
    name -->|yes, origin| skip{tmp/ branch, or commit<br/>already on the default branch?}
    skip -->|yes| origin
    skip -->|no| owner{baseline proof-owner<br/>on the pushed commit: ci?}
    owner -->|yes| origin
    owner -->|no, local| run{record for the tip's tree<br/>in the clone's git folder?}
    run -->|no| refuse
    run -->|yes| origin[branch reaches origin]
```

### A work project's commit and push

A work project's profile says `work: true`.
Nothing here commits or pushes for the owner: `apply` leaves its files uncommitted, and the guard denies the agent any commit or push, so the hooks below run only for the owner's own commands.

```mermaid
flowchart TD
    agent[Copilot agent tool call] --> guard{guard in the computer's<br/>Copilot hooks folder}
    guard -->|--no-verify, force push, core.hooksPath, alias,<br/>commit, push, merge, pull, rebase,<br/>revert, cherry-pick, am| deny[denied, exit 2]
    guard -->|any other command| run[the command runs]
    commit[git commit] --> msg{subject starts<br/>with a Jira key?}
    msg -->|no| refuse[refused]
    push[git push] --> check{branch named prefix/KEY-topic<br/>or release or hotfix version,<br/>and a key in each commit<br/>the push adds?}
    check -->|no| refuse
    check -->|yes| rec{gate record<br/>for the tree?}
    rec -->|yes| origin[branch reaches the team's host]
```

### Lint

```mermaid
flowchart LR
    steps[profile lint_steps] --> lint[baseline lint]
    search[six searches, size check,<br/>secret scanner] --> lint
    lint --> known{finding on the<br/>known list?}
    known -->|new, or count grew| fail[fail]
    known -->|listed, not grown| ok[pass]
```

### Test picker

```mermaid
flowchart LR
    diff[branch vs default branch<br/>+ uncommitted files] --> all{empty, unreadable<br/>or shared setup?}
    all -->|yes| full[run_all]
    all -->|no| pick[edited tests 3 times + alone,<br/>tests that read changed files once]
```

## 4. States

baseline has no state machine today.
Each run reads the project again, and `apply` writes the same result when run twice.
This section will hold one diagram per state machine when one exists.

## 5. Rules that always hold

- The program asks no questions and never reads stdin.
- Nothing pushes: `apply` stops on a local branch, and the owner approves the pull request.
- The program installs no tool, changes no GitHub setting and reads no secret value; `install.sh` installs only baseline itself.
- In a work project nothing commits either: `apply` leaves its files uncommitted and unstaged, stops on the default branch and on a branch with no Jira key, and the owner reviews, commits, pushes and opens the pull request by hand.
- The program writes only the marked baseline block of a shared file, and every byte outside it stays the owner's.
- A second `apply` changes nothing.
- A test states the exact report it expects, and never computes it with the code under test.
- `rules/rules.json` owns every rule, and the README's seven working rules are produced from it.
- Coverage judges the lines a change adds or edits, never a project-wide percentage, and it is printed, never gated.
  It is measured only where the full suite runs, because the picker's subset would call every unpicked line untested.
- `baseline gate` is the only writer of gate records, and the hook only reads them; nothing in the push path calls another tool.
- One reader, `proof_owner` in `baselinelib/checks.py` (reading workflow files with `workflow.py`), decides who owns a project's proof; the hook, check and apply ask it and nothing keeps a second flag.
- No code file passes 1,000 lines.
- The project's lint skips fenced code, so diagrams in Markdown pass it.

## 6. Decisions

- **Skill plus program.**
  The program does what is fixed and testable, so the skill spends judgment only on what depends on the project.
- **One rule file, `AGENTS.md`, with a `CLAUDE.md` pointer.**
  One file then serves every coding agent.
- **A work project's checks run where baseline is installed.**
  Each computer keeps its own copy, the project commits only short shims, and the Copilot guard sits in the computer's Copilot folder, so a teammate without baseline is never blocked.
- **One copy per computer.**
  Projects keep short files that point to it, so one change reaches every project.
  `install.sh` in this project puts the copy in place and keeps it current, so installing baseline needs no other project.
- **Python standard library only.**
  The program installs nothing, so it runs on any computer with Python 3.9.
- **Lint starts strict through a known list.**
  Today's findings are listed once and may shrink, never grow, so a new linter needs no mass fix first.
- **One gate command, with a record keyed by the tree.**
  The checks run once per tree, a rebase or a reworded commit that leaves the tree alone keeps the proof, and the hook reads a file instead of parsing another tool's status text.
  The shape follows Infinitary's `pnpm check:changed`, which keeps its proof the same way.
- **Automatic fixes stay off.**
  The gate never commits a fix on its own, so a failing check returns to whoever pushed.
- **The picker reads its rules from the default branch.**
  A change cannot loosen its own gate.
- **On Windows the picker holds each run in a job object.**
  Windows has no process groups; a job ends every process the run started, even when the picker itself is killed.
- **A fix is owned by the check that finds the cause.**
  A check returns each cause beside its status, with one fix naming who acts: apply when `baseline apply` writes it, the profile for a fact read from the project's files, the owner for a decision or a change to the project's own code.
  A check reports every cause it finds, not the first.
  A fix names apply only when apply's whole rewrite would clear the cause.
  The check calls the code apply shares for the rule-file block (`block.replace`, `block.crew_flow`, `block.holds_text`) and classifies each cause against its result.
  The shim and gate hook install and the long-file list are not shared: the check copies apply's decisions, so they can drift when apply changes; the tests that run apply and recheck are the guard, and a cause apply cannot clear is named for the owner instead.
  `baseline compliance` runs no lint or test and never plans an apply, because the checks only read.
  In a work project apply refuses before writing on a Copilot instructions file that holds text, and off the default branch only with a Jira key; `apply.work_refusals` is the one reader of both, and compliance's next names each step first.
- **The check prints two views.**
  A terminal gets the rows grouped by status, gaps last and just above the summary, each long message wrapped under its own row, and color unless `NO_COLOR` or `TERM=dumb` turns it off.
  A pipe gets one line per rule, because agents, scripts and the tests read it line by line.
  Each row of `baseline check` ends with the words of its fixes, so the check still says what to do; `baseline compliance` prints those words once, as FIX lines.
- **Diagrams are Mermaid in Markdown.**
  GitHub draws them from text, pull requests diff them line by line, and nothing needs installing.
  Each stays under about ten boxes.
