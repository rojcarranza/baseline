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
    gate[no-mistakes gate]
    gh[GitHub]

    owner -->|/baseline, approves one PR| agent
    agent -->|runs| base
    base -->|reads, then writes one branch| proj
    proj -->|push through the hook| gate
    gate -->|passed commit| gh
    owner -->|merges| gh
```

baseline never pushes, never installs a tool, never changes a GitHub setting and never reads a secret value.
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

    skill -->|writes| prof
    skill -->|runs| cli
    cli --> libs
    libs -->|reads| rules
    libs -->|reads| prof
    libs -->|installs shim that points to| hook
```

| Part | Path | Job |
| --- | --- | --- |
| Skill | `skills/baseline/SKILL.md` | Tells the agent what to read, ask and stop on. Names no command options. |
| Entry point | `bin/baseline`, `baselinelib/cli.py` | Parses the command, sends it to a module, never asks a question. |
| Checks | `baselinelib/checks.py`, `block.py`, `project.py` | One result per rule: pass, gap, warning or not yet. Reads the gate's runs with `no-mistakes axi status`, as the hook does. Holds the one proof-owner reader, over the working copy or one commit. Changes nothing. |
| Apply | `baselinelib/apply.py` | Writes and commits the missing pieces on the current branch; from the default branch or a detached head, on a new `chore/baseline-setup`. Puts the hook's shim in the gate's own hooks folder. A second run changes nothing. |
| Lint, size, scan | `baselinelib/lint.py`, `size.py`, `scan.py` | The gate's lint: project steps, six searches, the size check and the secret scanner. |
| Test picker | `baselinelib/picker.py` | Runs only the tests a change reaches. |
| Per-computer | `baselinelib/doctor.py`, `fleet.py`, `gated.py` | Tools present or missing, the weekly audit, the push guard's check list. |
| README rules | `baselinelib/readme.py` | Keeps the README's seven working rules equal to the rules file. |
| Rules | `rules/rules.json`, `rules/test-rules.md` | The 22 rules, the seven working rules, the tool list, the gated and fleet projects, and the test rules. |
| Hook | `hooks/pre-push`, `templates/` | The shared pre-push hook, its one-line project shim and the starter `AGENTS.md`. |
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
    Skill->>Prog: check
    Prog-->>Skill: one line per rule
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
    name -->|yes, no-mistakes| gate[gate runs]
    name -->|yes, origin| skip{tmp/ branch, or commit<br/>already on the default branch?}
    skip -->|yes| origin
    skip -->|no| owner{baseline proof-owner<br/>on the pushed commit: ci?}
    owner -->|yes| origin
    owner -->|no, local| run{newest gate run passed<br/>at this exact commit,<br/>lint and gate steps run?}
    run -->|no| refuse
    run -->|yes| origin[branch reaches origin]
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
- baseline installs no tool, changes no GitHub setting and reads no secret value.
- The program writes only the marked baseline block of a shared file, and every byte outside it stays the owner's.
- A second `apply` changes nothing.
- A test states the exact report it expects, and never computes it with the code under test.
- `rules/rules.json` owns every rule, and the README's seven working rules are produced from it.
- One reader, `proof_owner` in `baselinelib/checks.py`, decides who owns a project's proof; the hook, check and apply ask it and nothing keeps a second flag.
- No code file passes 1,000 lines.
- The project's lint skips fenced code, so diagrams in Markdown pass it.

## 6. Decisions

- **Skill plus program.**
  The program does what is fixed and testable, so the skill spends judgment only on what depends on the project.
- **One rule file, `AGENTS.md`, with a `CLAUDE.md` pointer.**
  One file then serves every coding agent.
- **One copy per computer.**
  Projects keep short files that point to it, so one change reaches every project.
- **Python standard library only.**
  The program installs nothing, so it runs on any computer with Python 3.9.
- **Lint starts strict through a known list.**
  Today's findings are listed once and may shrink, never grow, so a new linter needs no mass fix first.
- **Automatic fixes stay off.**
  The gate never commits a fix on its own, so a failing check returns to whoever pushed.
- **The picker reads its rules from the default branch.**
  A change cannot loosen its own gate.
- **On Windows the picker holds each run in a job object.**
  Windows has no process groups; a job ends every process the run started, even when the picker itself is killed.
- **Diagrams are Mermaid in Markdown.**
  GitHub draws them from text, pull requests diff them line by line, and nothing needs installing.
  Each stays under about ten boxes.
