"""One gate run per working copy: a new run stops the older one in that copy, and `baseline gate --stop` stops it.

The lock is a file in the working copy's own git folder (not the clone's shared one), so another worktree of the
same clone keeps its own run. It names the run's pid and the process start time, so a pid the system reused
for another program is never signalled. The lock needs ps and process groups, so on Windows it is not taken
and a run is never stopped.
"""
import os
import signal
import subprocess
import time
from pathlib import Path

from .project import git

LOCK = "baseline/gate.run"
WAIT = 15.0


class Stopped(BaseException):
    """Raised in the run that a newer run or `gate --stop` told to end."""


def lock_path(root):
    return Path(git(root, "rev-parse", "--absolute-git-dir").stdout.strip()) / LOCK


def _process(pid):
    """The process start time as ps prints it, or None when no live process has that pid (a zombie is gone)."""
    if os.name == "nt":
        return None
    try:
        shown = subprocess.run(["ps", "-o", "stat=", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, check=False).stdout.strip()
    except OSError:
        return None
    state, _, started = shown.partition(" ")
    return None if not shown or state.startswith("Z") else started.strip()


def holder(path):
    """The pid of the live run the lock names, or None."""
    try:
        pid, _, started = path.read_text(encoding="utf-8").strip().partition(" ")
        pid = int(pid)
    except (OSError, ValueError):
        return None
    return pid if started and _process(pid) == started else None


def stop(path):
    """End the run the lock names and wait for it to go: SIGTERM, then SIGKILL after WAIT seconds. Its pid, or None when none ran."""
    pid = holder(path)
    if pid is None or pid == os.getpid():
        return None
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.kill(pid, sig)
        except OSError:
            break
        deadline = time.monotonic() + WAIT
        while _process(pid) is not None and time.monotonic() < deadline:
            time.sleep(0.05)
        if _process(pid) is None:
            break
    return pid


def take(path):
    """Stop any older run in this working copy, then name this process as the run. Returns the stopped pid or None."""
    if os.name == "nt":
        return None
    stopped = stop(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("%d %s\n" % (os.getpid(), _process(os.getpid()) or ""), encoding="utf-8")
    signal.signal(signal.SIGTERM, _raise_stopped)
    return stopped


def _raise_stopped(signum, frame):
    raise Stopped()


def release(path):
    """Drop the lock only while it still names this process: a newer run has replaced it otherwise."""
    try:
        if path.read_text(encoding="utf-8").split()[0] == str(os.getpid()):
            path.unlink()
    except (OSError, IndexError):
        pass


def shell(command, cwd, env=None):
    """Run `sh -c command` in its own process group and return the finished process. A Stopped run ends the whole group,
    so a stopped gate leaves no lint or test process running."""
    own = {"start_new_session": True} if os.name != "nt" else {}
    process = subprocess.Popen(["sh", "-c", command], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                               encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, env=env, **own)
    try:
        out, err = process.communicate()
    except BaseException:
        if os.name != "nt":
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except OSError:
                pass
        process.kill()
        process.wait()
        raise
    return subprocess.CompletedProcess(process.args, process.returncode, out, err)
