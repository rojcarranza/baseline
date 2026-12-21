"""gate: the one command a crew push runs. Lint, then the test entry, on the committed tree; a pass leaves a record the push hook reads.

The record is a file named for the checked tree in the clone's shared git folder, so every linked worktree
of a clone sees it, a rebase or an amend that leaves the tree alone keeps it, and a second run at the same
tree passes at once. hooks/pre-push reads the same folder: keep RECORDS equal to the path it checks.
"""
import os
import time
from pathlib import Path

from . import checks, coverage, gatelock, lint
from .project import HOME, UsageError, git

RECORDS = "baseline/gate-records"
LOG = "baseline/gate.log"
TAIL = 40


def _stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _write_log(folder, tree, result, seconds):
    steps = "".join(" %s=%.1fs" % (name, took) for name, took in seconds)
    try:
        (folder / LOG).parent.mkdir(parents=True, exist_ok=True)
        with open(folder / LOG, "a", encoding="utf-8") as handle:
            handle.write("%s tree=%s result=%s%s\n" % (_stamp(), tree, result, steps))
    except OSError:
        pass


def _turn_hook_on(p, out):
    """The first run in a clone sets the hook folder when the shim is there and nothing sets it yet."""
    shim = p.root / ".githooks" / "pre-push"
    if git(p.root, "config", "--get", "core.hooksPath", check=False).stdout.strip():
        return
    if shim.is_file() and os.access(shim, os.X_OK) and "baseline" in shim.read_text(encoding="utf-8"):
        git(p.root, "config", "--local", "core.hooksPath", ".githooks")
        out("hook: set core.hooksPath to .githooks in this clone")


def test_commands(p):
    """The commands that run the project's tests, in order: the picker when the profile names baseline tests, else the
    profile's test command, then each of the profile's extra_tests. A project whose ci owns the proof runs only the
    picker, because ci runs the whole suite; extra tests are checks that ci does not run, so they always run."""
    picker = p.profile().get("test_picker")
    main = []
    if isinstance(picker, str) and picker.startswith("baseline tests"):
        main = [picker]
    elif checks.proof_owner(p).owner != "ci":
        own = p.profile().get("test_command")
        main = [own] if isinstance(own, str) and own.strip() else []
    return main + checks.extra_tests(p)


def _lint(p):
    lines = []
    code = lint.run(p, lines.append)
    return code, [l for l in lines if not l.startswith("next:")]


def _env():
    # The profile's `baseline tests` picker must reach this program, wherever the shell's PATH has it.
    return {**os.environ, "PATH": "%s%s%s" % (HOME / "bin", os.pathsep, os.environ.get("PATH", ""))}


def _cover(p, started):
    """Measure the change's coverage where the gate runs the full suite: read the coverage file the test entry wrote,
    after the profile's coverage_command when it names one. None when the gate does not measure: a ci-proof project
    measures in its workflow, and a picker-only gate needs coverage_command. A report-form rule never fails the gate;
    a failure to measure is then a note, and under the refuse form it fails."""
    path = coverage.coverage_path(p)
    command = p.profile().get("coverage_command")
    has_command = isinstance(command, str) and bool(command.strip()) and not command.startswith("none")
    picker = p.profile().get("test_picker")
    if path is None or checks.proof_owner(p).owner == "ci":
        return None
    if isinstance(picker, str) and picker.startswith("baseline tests") and not has_command:
        return None
    refuses = coverage.form(p) == "refuse"
    lines, problem = [], None
    if has_command:
        result = gatelock.shell(command, p.root, _env())
        if result.returncode != 0:
            problem = "`%s` exited %d" % (command, result.returncode)
            lines += (result.stdout + result.stderr).splitlines()[-TAIL:]
    if problem is None and (not path.is_file() or path.stat().st_mtime < started):
        problem = "the test run did not write %s" % path.relative_to(p.root).as_posix()
    code = 0
    if problem is None:
        try:
            code = coverage.run(p, None, lines.append)
        except UsageError as error:
            problem = str(error)
    if problem is not None:
        lines.insert(0, "note: coverage not measured: %s" % problem)
        code = 1 if refuses else 0
    return code, lines


def _tests(p):
    commands = test_commands(p)
    if not commands:
        return None, ["no test entry: the profile names none, or the project's ci runs the whole suite"]
    env = _env()
    code, shown = 0, []
    for command in commands:
        result = gatelock.shell(command, p.root, env)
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
    lock = gatelock.lock_path(p.root)
    older = gatelock.take(lock)
    if older is not None:
        out("gate: stopped the older run (pid %d) in this working copy" % older)
    seconds, failed = [], []
    try:
        wall = time.time()
        steps = [("lint", _lint), ("tests", _tests), ("cover", lambda project: _cover(project, wall))]
        for name, step in steps:
            if name == "cover" and failed:
                continue
            started = time.monotonic()
            result = step(p)
            if result is None:
                continue
            code, lines = result
            seconds.append((name, time.monotonic() - started))
            status = "none" if code is None else "pass" if code == 0 else "FAIL"
            out("%-6s %s (%.1f s)" % (name, status, seconds[-1][1]))
            if code is None:
                lines = ["  " + l for l in lines]
            elif code != 0:
                failed.append(name)
                lines = ["  " + l for l in lines]
            elif name == "cover":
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
    except gatelock.Stopped:
        _write_log(common, tree, "stopped", seconds)
        out("gate: stopped: a newer run or baseline gate --stop ended this run; no record written")
        return 1
    finally:
        gatelock.release(lock)


def stop(p, out):
    """baseline gate --stop: end the run in this working copy, and only this one."""
    pid = gatelock.stop(gatelock.lock_path(p.root))
    out("gate: stopped the run (pid %d) in this working copy" % pid if pid is not None else "gate: no run in this working copy")
    return 0
