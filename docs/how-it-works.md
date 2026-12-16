# How it works

What the skill and the program do, in order, and what you get when you start the skill.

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

## What you get when you start the skill

1. **It reads.**
   The project's languages, how its tests and lint run, its rule files, hooks, secret handling and files over the size limit.
   It writes them to `.baseline/profile.json`.
2. **It shows.**
   The two-line rule file summary and the link to the README, before anything else.
3. **It checks.**
   One line per rule: pass, gap, warning or not yet.
   Not yet means the rule applies later, such as a vision file after about 30 merged pull requests.
   In a terminal the rows are grouped by status, gaps last and just above the summary, with a long message wrapped under its own row; through a pipe, as an agent reads it, each rule keeps its one line.
4. **It adds.**
   On a new branch, never pushed: `AGENTS.md` with the baseline block, a one-line `CLAUDE.md`, `.githooks/pre-push`, a deny rule that keeps the agent from skipping the push hook with `git push --no-verify` in any position (the blanket `Bash(git push:*)` it wrote before is removed; a project's own entries stay), `.env` in `.gitignore`, the list of code files already over 900 lines and the list of today's lint findings.
   A project's own `CLAUDE.md` moves into `AGENTS.md` with its history kept.
   Outside the branch, it sets the hook folder in the working copy and, where a `no-mistakes` remote names a gate repository with a hooks folder, puts the hook's shim there too.
   It writes no gate settings file, and it never changes one a project already holds.
5. **It asks you** only for what is yours: a command it cannot find, two rule files that both hold text, a hook the project wrote (in `.githooks` or the gate's hooks folder), a suspected secret.
6. **It starts a README from the template:** when the project has no README, or you ask it to tidy one, the skill starts from `templates/README.md` and keeps to the budgets in [readme-rules.md](readme-rules.md).
   The budgets: an opening sentence of 25 words or fewer, 150 words or fewer above Install, the first command within 60 lines, 5 to 8 sections, under 1,200 words, 0 to 3 badges and one sentence per line.
   It adds no rule and no check.
