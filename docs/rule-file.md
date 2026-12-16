# How the rule file is set up

Where each project's rules live and which part the program writes.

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

- The coding agent reads `CLAUDE.md`, which loads `AGENTS.md`.
  Agents that read `AGENTS.md` directly get the same text.
- Your personal rule file holds rules that are true in every project.
  Projects do not repeat them.
- `AGENTS.md` holds project facts, the baseline block, project-only rules and a note on keeping the file small.
- Rules needed only for some tasks move into project skills, which cost nothing in other sessions.

The baseline block is the only part of `AGENTS.md` the program writes.
It starts with `<!-- baseline:start v2 ... -->` and ends with `<!-- baseline:end -->`.
Every byte outside it stays yours.
The check reports a block older than the baseline's version, and warns when the file passes 1,200 words, refuses one past 1,500 words, and refuses a path the file names that does not exist.
