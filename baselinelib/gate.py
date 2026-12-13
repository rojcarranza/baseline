"""gate: the one command a crew push runs. Lint, then the test entry, on the committed tree; a pass leaves a record the push hook reads.

The record is a file named for the checked tree in the clone's shared git folder, so every linked worktree
of a clone sees it, a rebase or an amend that leaves the tree alone keeps it, and a second run at the same
tree passes at once. hooks/pre-push reads the same folder: keep RECORDS equal to the path it checks.
"""
import os
import subprocess
import time
from pathlib import Path

from . import checks, lint
from .project import HOME, git

RECORDS = "baseline/gate-records"
LOG = "baseline/gate.log"
TAIL = 40


def _stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _write_log(folder, tree, result, seconds):
    steps = "".join(" %s=%.1fs" % (name, took) for name, took in seconds)
    try:
        (folder / LOG).parent.mkdir(parents=True, exist_ok=True)
        with open(folder / LOG, "a") as handle:
            handle.write("%s tree=%s result=%s%s\n" % (_stamp(), tree, result, steps))
    except OSError:
        pass


def _turn_hook_on(p, out):
    """The first run in a clone sets the hook folder when the shim is there and nothing sets it yet."""
    shim = p.root / ".githooks" / "pre-push"
    if git(p.root, "config", "--get", "core.hooksPath", check=False).stdout.strip():
        return
    if shim.is_file() and os.access(shim, os.X_OK) and "baseline" in shim.read_text():
        git(p.root, "config", "--local", "core.hooksPath", ".githooks")
        out("hook: set core.hooksPath to .githooks in this clone")


def test_commands(p):
    """The commands that run the project's tests, in order: the gates entries after the test step, else the picker,
    else the profile's test command, else the gate's commands.test. A project whose ci owns the proof runs
    only a baseline tests entry, from the gates or the profile, because ci runs the whole suite."""
    ci = checks.proof_owner(p).owner == "ci"
    gates = [g["command"] for g in p.gates() if g.get("after") == "test" and g.get("command")]
    if ci:
        gates = [c for c in gates if c.startswith("baseline tests")]
    if gates:
        return gates
    picker = p.profile().get("test_picker")
    if isinstance(picker, str) and picker.startswith("baseline tests"):
        return [picker]
    if ci:
        return []
    own = p.profile().get("test_command") or p.gate_commands().get("test")
    return [own] if isinstance(own, str) and own.strip() else []


def _lint(p):
    lines = []
    code = lint.run(p, lines.append)
    return code, [l for l in lines if not l.startswith("next:")]


def _tests(p):
    commands = test_commands(p)
    if not commands:
        return None, ["no test entry: the profile names none, or the project's ci runs the whole suite"]
    # A gates entry written as `baseline tests` must reach this program, wherever the shell's PATH has it.
    env = {**os.environ, "PATH": "%s%s%s" % (HOME / "bin", os.pathsep, os.environ.get("PATH", ""))}
    code, shown = 0, []
    for command in commands:
        result = subprocess.run(["sh", "-c", command], cwd=p.root, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, env=env, check=False)
        if result.returncode != 0:
            code = 1
            tail = (result.stdout + result.stderr).splitlines()[-TAIL:]
            shown += ["`%s` exited %d" % (command, result.returncode)] + tail
    return code, shown


def run(p, out):
    _turn_hook_on(p, out)
    common = Path(git(p.root, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip())
    tree = git(p.root, "rev-parse", "HEAD^{tree}").stdout.strip()
    dirty = git(p.root, "status", "--porcelain", "--untracked-files=all").stdout.splitlines()
    if dirty:
        _write_log(common, tree, "refused-dirty", [])
        out("gate: refused: the working copy has uncommitted changes (%s); commit them, so the gate checks what the push carries" % dirty[0][3:])
        return 1
    record = common / RECORDS / tree
    if record.is_file():
        _write_log(common, tree, "pass-recorded", [])
        out("gate: passed at once: tree %s has a record from an earlier run" % tree)
        return 0
    seconds, failed = [], []
    for name, step in (("lint", _lint), ("tests", _tests)):
        started = time.monotonic()
        code, lines = step(p)
        seconds.append((name, time.monotonic() - started))
        status = "none" if code is None else "pass" if code == 0 else "FAIL"
        out("%-6s %s (%.1f s)" % (name, status, seconds[-1][1]))
        if code is None:
            lines = ["  " + l for l in lines]
        elif code != 0:
            failed.append(name)
            lines = ["  " + l for l in lines]
        else:
            lines = []
        for line in lines:
            out(line)
    # A step that rewrote a tracked file leaves a tree that never passed as committed, so no record names it.
    changed = git(p.root, "status", "--porcelain", "--untracked-files=no").stdout.splitlines()
    if changed and not failed:
        failed.append("changed tracked files (%s)" % ", ".join(l[3:] for l in changed))
    if failed:
        _write_log(common, tree, "fail", seconds)
        out("gate: failed: %s; no record written" % ", ".join(failed))
        out("next: fix each failure, commit, then run baseline gate again")
        return 1
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("passed %s\n" % _stamp())
    _write_log(common, tree, "pass", seconds)
    out("gate: passed; record written for tree %s" % tree)
    out("next: git push origin <branch>")
    return 0
