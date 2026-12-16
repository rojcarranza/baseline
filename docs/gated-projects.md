# Gated projects

The projects whose checks a push guard runs before a push.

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
