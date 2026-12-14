"""guard: the Copilot preToolUse guard of a work computer, kept in the user's Copilot settings so no teammate is blocked.

Copilot's harness reads inline hooks from the top-level hooks field of settings.json in the Copilot folder
(~/.copilot, or COPILOT_HOME when that is set). The guard program itself stays in this baseline copy.
"""
import json
import os
from pathlib import Path

from .project import HOME, UsageError, write_lf

GUARD = "copilot-guard.py"
EVENT = "PreToolUse"


def settings_path():
    return Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot") / "settings.json"


def entry():
    """The hook entry for this baseline copy: one command for bash, one for PowerShell."""
    script = HOME / "hooks" / GUARD
    # PowerShell reports a program's exit 2 as 1, which Copilot shows as "hook errored" without the reason.
    # A python that cannot start leaves $LASTEXITCODE as it was, and a profile may have left 0, which would allow the call.
    powershell = '$global:LASTEXITCODE = 1; python "%s"; exit $LASTEXITCODE' % script
    # Git Bash and WSL read forward slashes in a Windows path too, so the bash command uses them.
    bash = '"$(command -v python3 || command -v python)" "%s"' % script.as_posix()
    return {"type": "command", "bash": bash, "powershell": powershell, "timeoutSec": 10}


def _read(path):
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    try:
        data = json.loads(text) if text.strip() else {}
    except ValueError:
        raise UsageError("%s is not valid JSON; fix it, then run baseline guard again" % path)
    if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict) \
            or not isinstance(data.get("hooks", {}).get(EVENT, []), list):
        raise UsageError("%s holds hooks that are not a PreToolUse list; fix it, then run baseline guard again" % path)
    return data


def _runs_guard(item):
    return isinstance(item, dict) and any(GUARD in str(item.get(k, "")) for k in ("bash", "powershell", "command"))


def problem():
    """Why Copilot's agent would not run the guard from this computer's settings, or None when it would."""
    path = settings_path()
    try:
        data = _read(path)
    except UsageError as error:
        return str(error)
    found = [i for i in data.get("hooks", {}).get(EVENT, []) if _runs_guard(i)]
    if not found:
        return "no %s hook runs %s in Copilot's settings.json: run baseline guard --write" % (EVENT, GUARD)
    if entry() not in found:
        return "the %s hook in Copilot's settings.json names another baseline copy: run baseline guard --write" % EVENT
    if not (HOME / "hooks" / GUARD).is_file():
        return "%s is missing from this baseline copy" % GUARD
    return None


def run(write, out):
    """baseline guard: say whether the guard is in place; with --write, put it there and keep every other setting."""
    path = settings_path()
    bad = problem()
    if bad is None:
        out("guard: %s runs %s on every Copilot agent tool call" % (path, GUARD))
        return 0
    if not write:
        out("guard: " + bad)
        return 1
    data = _read(path)
    hooks = data.setdefault("hooks", {})
    # A hook entry the user wrote stays; only entries that run this guard are replaced by the current one.
    hooks[EVENT] = [i for i in hooks.get(EVENT, []) if not _runs_guard(i)] + [entry()]
    path.parent.mkdir(parents=True, exist_ok=True)
    write_lf(path, json.dumps(data, indent=2) + "\n")
    out("guard: wrote the %s hook to %s" % (EVENT, path))
    return 0
