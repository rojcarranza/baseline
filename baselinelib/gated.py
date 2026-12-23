"""gated: the projects whose push guard runs checks before a push, and each one's checks, from this computer's gated.json.

The list is the owner's own, so it lives in the baseline config folder on each computer, beside the watch list, and never in the public rules.
A push guard can ask for it here instead of keeping its own list,
so the output is for a program: names one per line, or one JSON list of words per line.
"""
import json

from .fleet import config_dir

FILE = "gated.json"


def load():
    """The object in gated.json, {name: {"checks": [...]}}, or {} when the file is absent; a ValueError names a file that is not valid JSON."""
    path = config_dir() / FILE
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError("%s is not valid JSON: %s" % (path, error))


def projects(gated):
    """The gated.json object as {name: [argv, ...]}; a ValueError names the first entry a guard could not run."""
    if not isinstance(gated, dict) or not gated:
        raise ValueError("no gated projects are listed")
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
        gated = projects(load())
    except ValueError as error:
        out("error: %s: %s" % (FILE, error))
        out("next: fix %s in %s; no push guard can read it until then" % (FILE, config_dir()))
        return 2
    if repo is None:
        for name in sorted(gated):
            out(name)
        return 0
    if repo not in gated:
        out("%s is not a gated project; gated: %s" % (repo, ", ".join(sorted(gated))))
        out("next: a project gets push checks from an entry in %s" % (config_dir() / FILE))
        return 1
    for argv in gated[repo]:
        out(json.dumps(argv))
    return 0
