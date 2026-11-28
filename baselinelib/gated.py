"""gated: the projects whose push guard runs checks before a push, and each one's checks, from rules/rules.json.

The push guards in both dotfiles projects read this instead of keeping their own list,
so the output is for a program: names one per line, or one JSON list of words per line.
"""
import json

from .project import load_rules


def projects(rules):
    """gated_projects as {name: [argv, ...]}; a ValueError names the first entry a guard could not run."""
    gated = rules.get("gated_projects")
    if not isinstance(gated, dict) or not gated:
        raise ValueError("gated_projects is missing or empty")
    found = {}
    for name, entry in gated.items():
        checks = entry.get("checks") if isinstance(entry, dict) else None
        runnable = isinstance(checks, list) and checks and all(
            isinstance(argv, list) and argv and argv[0] and all(isinstance(word, str) for word in argv)
            for argv in checks)
        if not name or not runnable:
            raise ValueError("gated project '%s' needs checks: a list of commands, each a list of words" % name)
        found[name] = checks
    return found


def run(repo, out):
    try:
        gated = projects(load_rules())
    except ValueError as error:
        out("error: rules/rules.json: %s" % error)
        out("next: fix gated_projects in rules/rules.json; no push guard can read it until then")
        return 2
    if repo is None:
        for name in sorted(gated):
            out(name)
        return 0
    if repo not in gated:
        out("%s is not a gated project; gated: %s" % (repo, ", ".join(sorted(gated))))
        out("next: a project gets push checks from an entry under gated_projects in rules/rules.json")
        return 1
    for argv in gated[repo]:
        out(json.dumps(argv))
    return 0
