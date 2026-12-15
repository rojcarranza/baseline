"""guard: the Copilot preToolUse guard of a work computer, kept in the user's Copilot folder so no teammate is blocked.

The guard has a hook file of its own, hooks/baseline-guard.json in the Copilot folder (~/.copilot, or COPILOT_HOME when
that is set). VS Code's Copilot session target reads that folder. Its Local target reads only ~/.copilot/hooks, never
COPILOT_HOME, and never reads the inline hooks of settings.json where earlier versions put the guard. The Copilot target
reads both and runs every hook it finds, so the guard leaves settings.json. The guard program itself stays in this
baseline copy.
"""
import json
import os
from pathlib import Path

from .project import HOME, UsageError, write_lf

GUARD = "copilot-guard.py"
HOOK_FILE = "baseline-guard.json"
# Copilot's hook format names events in camelCase; VS Code flags a file with the PascalCase PreToolUse as the
# deprecated Local format.
EVENT = "preToolUse"


def copilot_home():
    return Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot")


def hook_path():
    return copilot_home() / "hooks" / HOOK_FILE


def settings_path():
    return copilot_home() / "settings.json"


def entry():
    """The hook entry for this baseline copy: one command for bash, one for PowerShell."""
    script = HOME / "hooks" / GUARD
    # PowerShell reports a program's exit 2 as 1, which Copilot shows as "hook errored" without the reason.
    # A python that cannot start leaves $LASTEXITCODE as it was, and a profile may have left 0, which would allow the call.
    powershell = '$global:LASTEXITCODE = 1; python "%s"; exit $LASTEXITCODE' % script
    # Git Bash and WSL read forward slashes in a Windows path too, so the bash command uses them.
    bash = '"$(command -v python3 || command -v python)" "%s"' % script.as_posix()
    return {"type": "command", "bash": bash, "powershell": powershell, "timeoutSec": 10}


def hook_file():
    """The whole hook file. baseline owns it, so --write replaces it."""
    return {"version": 1, "hooks": {EVENT: [entry()]}}


def _read_hook_file():
    try:
        return json.loads(hook_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _read_settings():
    path = settings_path()
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    try:
        data = json.loads(text) if text.strip() else {}
    except ValueError:
        raise UsageError("%s is not valid JSON; fix it, then run baseline guard again" % path)
    if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict):
        raise UsageError("%s holds hooks that are not an object; fix it, then run baseline guard again" % path)
    return data


def _runs_guard(item):
    return isinstance(item, dict) and any(GUARD in str(item.get(k, "")) for k in ("bash", "powershell", "command"))


def _guard_events(settings):
    """The events in settings.json whose hook list holds an entry that runs the guard."""
    return [event for event, items in settings.get("hooks", {}).items()
            if isinstance(items, list) and any(_runs_guard(i) for i in items)]


def problem():
    """Why Copilot's agent would not run this copy's guard once, from its hook file, or None when it would."""
    found = _read_hook_file()
    if found != hook_file():
        if not hook_path().is_file():
            return "Copilot's hooks folder has no %s: run baseline guard --write" % HOOK_FILE
        return "%s in Copilot's hooks folder is not this copy's guard: run baseline guard --write" % HOOK_FILE
    try:
        settings = _read_settings()
    except UsageError as error:
        return str(error)
    if _guard_events(settings):
        return "Copilot's settings.json still holds the inline guard an earlier version wrote, so it runs twice: run baseline guard --write"
    if not (HOME / "hooks" / GUARD).is_file():
        return "%s is missing from this baseline copy" % GUARD
    return None


def run(write, out):
    """baseline guard: say whether the guard is in place; with --write, put it there and keep every other setting."""
    bad = problem()
    if bad is None:
        out("guard: %s runs %s on every Copilot agent tool call" % (hook_path(), GUARD))
        return 0
    if not write:
        out("guard: " + bad)
        return 1
    # settings.json is read before anything is written, so a file that is not JSON stops the run with no change.
    settings = _read_settings()
    if _read_hook_file() != hook_file():
        hook_path().parent.mkdir(parents=True, exist_ok=True)
        write_lf(hook_path(), json.dumps(hook_file(), indent=2) + "\n")
        out("guard: wrote the %s hook to %s" % (EVENT, hook_path()))
    events = _guard_events(settings)
    if events:
        hooks = settings["hooks"]
        # A hook entry the user wrote stays; an event list the guard alone filled goes, and so does a hooks field left empty.
        for event in events:
            hooks[event] = [i for i in hooks[event] if not _runs_guard(i)]
            if not hooks[event]:
                del hooks[event]
        if not hooks:
            del settings["hooks"]
        write_lf(settings_path(), json.dumps(settings, indent=2) + "\n")
        out("guard: removed the inline guard from %s" % settings_path())
    bad = problem()
    if bad:
        out("guard: " + bad)
        return 1
    return 0
