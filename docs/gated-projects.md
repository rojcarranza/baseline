# Gated projects

The projects whose checks a push guard runs before a push.

`gated.json` in the baseline config folder (`~/.config/baseline`, or `$XDG_CONFIG_HOME/baseline`), beside the watch list, lists the gated projects: the projects whose checks a push guard runs before a push from Claude Code.
The list is yours and stays on your computer, so `rules/rules.json` names no project.
Each project's checks mirror its own CI workflow, or its test command where it has none.
A push guard can ask the program for the list instead of keeping a copy by hand.

```mermaid
flowchart LR
    rules["gated.json in the baseline config folder<br/>name to checks"]
    cmd["baseline gated [repo]<br/>no repo: the names<br/>a repo: its checks as JSON lines"]
    guard["A push guard<br/>runs the checks before a push"]
    rules --> cmd --> guard
```

A repo that is not gated exits with 1.
A missing file, or a list a guard could not run, such as a check written as one string, exits with 2 for every repo, so a guard never runs half of it.
To gate a project, add `"<name>": {"checks": [["go", "test", "./..."]]}` to `gated.json`, with the commands its CI runs, each written as a list of words.
