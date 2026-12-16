"""doctor: list each tool and each per-computer piece as present or missing. It installs nothing."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import guard
from .lint import LINTERS
from .project import HOME, Project, UsageError, git, load_rules


# Claude Code loads personal skills from this folder; a tool that is only a skill has no command to find.
SKILLS = Path.home() / ".claude" / "skills"


def baseline_home():
    return Path(os.environ.get("BASELINE_HOME", str(Path.home() / ".baseline")))


def _git_identity():
    try:
        name, email = (subprocess.run(["git", "config", "--global", key], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
                       for key in ("user.name", "user.email"))
    except OSError:
        return None
    return "set" if name and email else None


# The baseline copy and its command come from install.sh, which also puts the skill in place; doctor says so
# for those two and leaves every other missing item to the owner.
INSTALLED = "run install.sh from the baseline project's README"
NOT_OURS = "not installed by baseline"


def shell_command(name):
    """Where the command name is on PATH, or None.

    Windows Python's shutil.which finds a name only with a PATHEXT extension, such as .EXE or .CMD, but Git Bash also
    counts a file with no extension as executable by its first bytes. This takes such a file only when it begins with
    #!, the form the copy's bin/baseline and install.sh's two-line script take."""
    found = shutil.which(name)
    if found or sys.platform != "win32":
        return found
    for folder in filter(None, os.environ.get("PATH", "").split(os.pathsep)):
        path = Path(folder, name)
        try:
            with path.open("rb") as file:
                if file.read(2) == b"#!":
                    return str(path)
        except OSError:
            continue
    return None


def pieces():
    """Per-computer pieces as (name, found detail or None, how a missing one is installed)."""
    hook = baseline_home() / "hooks" / "pre-push"
    return [
        ("baseline copy", str(baseline_home()) if os.access(hook, os.X_OK) else None, INSTALLED),
        ("baseline on PATH", shell_command("baseline"), INSTALLED),
        ("personal rule file", str(Path.home() / ".claude" / "CLAUDE.md") if (Path.home() / ".claude" / "CLAUDE.md").is_file() else None, NOT_OURS),
        ("git identity", _git_identity(), NOT_OURS),
        ("infisical", shutil.which("infisical"), NOT_OURS),
        ("python 3.9 or newer", sys.executable if sys.version_info >= (3, 9) else None, NOT_OURS),
    ]


def tools():
    """Each tool as (name, found detail or None, how a missing one is installed). A skill tool counts only as an installed skill."""
    rules = load_rules()
    rows = []
    for tool in rules["tools"]:
        if tool in rules["skill_tools"]:
            skill = SKILLS / tool
            rows.append((tool, str(skill) if (skill / "SKILL.md").is_file() else None, "a skill in ~/.claude/skills, " + NOT_OURS))
        else:
            rows.append((tool, shutil.which(tool), NOT_OURS))
    return rows


# A WSL path on a Windows drive, such as /mnt/c/Users/me/app.
WINDOWS_PATH = re.compile(r"^/mnt/[a-z]/")


def system():
    """The place baseline runs in: WSL, Git Bash, Windows without Git Bash, macOS or Linux."""
    if os.environ.get("WSL_DISTRO_NAME"):
        return "WSL"
    try:
        if "microsoft" in Path("/proc/version").read_text(encoding="utf-8").lower():
            return "WSL"
    except OSError:
        pass
    if sys.platform in ("win32", "cygwin", "msys"):
        return "Git Bash" if os.environ.get("MSYSTEM") else "Windows without Git Bash"
    return "macOS" if sys.platform == "darwin" else "Linux"


def environment(kind):
    """The Python and the shell this run found, as report lines."""
    shell = shutil.which("sh")
    version = "%d.%d.%d" % sys.version_info[:3]
    return ["using    %-20s %s (%s)" % ("python", sys.executable, version),
            "using    %-20s %s (%s)" % ("shell", shell or "no sh on PATH", kind)]


def warnings(kind, folder, linters):
    """Report lines for a WSL working copy on a Windows drive and each lint tool that is a Windows program.

    linters maps a tool name to the path the shell resolves it to, or None.
    """
    found = []
    if kind == "WSL" and WINDOWS_PATH.match(str(folder)):
        found.append("warning  working copy %s is on a Windows drive: git, the tests and file modes are slow or wrong "
                     "there; clone the project under your Linux home folder instead" % folder)
    if kind == "WSL":
        for tool, path in sorted(linters.items()):
            if path and WINDOWS_PATH.match(path):
                found.append("warning  %s resolves to the Windows program %s: install the Linux one in WSL so "
                             "it reads LF files and Linux paths" % (tool, path))
    return found


def work_project():
    """The project whose profile, in the current folder or the nearest one above it, marks a work project, else None.

    The profile is found by walking up the folders: a folder with no profile above it starts no git process.
    Building the Project runs git, and a git that cannot start, as with a PATH of stub programs on Windows,
    counts as not a work project, which is why OSError is caught."""
    here = Path(os.getcwd()).resolve()
    for folder in [here, *here.parents]:
        if (folder / ".baseline" / "profile.json").is_file():
            try:
                project = Project(folder)
                return project if project.is_work() else None
            except (UsageError, OSError):
                return None
    return None


BY_HAND = "set up by hand: see docs/work.md in the baseline project"
# Git keeps the hook path in each clone's own config, so every new clone starts without it. A new clone starts on the
# default branch, where a work apply stops before it sets the path, so doctor names the git command instead.
HOOK_PATH = "run once in this clone: git config core.hooksPath .githooks"


def work_pieces(project):
    """What a work computer needs, as (name, found detail or None, how a missing one is set up): git, Python, the
    project's hook path, the Copilot guard and the program each lint step runs. The personal tools are not asked for."""
    hooks = git(project.root, "config", "--local", "core.hooksPath", check=False).stdout.strip()
    guard_problem = guard.problem()
    steps = project.profile().get("lint_steps")
    commands = [c.split()[0] for c in steps.values() if isinstance(c, str) and c.split()] if isinstance(steps, dict) else []
    rows = [
        ("git", shutil.which("git"), BY_HAND),
        ("python 3.9 or newer", sys.executable if sys.version_info >= (3, 9) else None, BY_HAND),
        ("hook path", ".githooks" if hooks == ".githooks" else None, HOOK_PATH),
        ("copilot guard", str(guard.hook_path()) if guard_problem is None else None, guard_problem),
    ]
    return rows + [("linter " + name, shutil.which(name), BY_HAND) for name in dict.fromkeys(commands)]


def run_work(project, out):
    missing = 0
    for name, found, how in work_pieces(project):
        if found:
            out("present  %-20s %s" % (name, found))
        else:
            missing += 1
            out("missing  %-20s %s" % (name, how))
    kind = system()
    for line in environment(kind):
        out(line)
    linters = {name: found for name, found, _ in work_pieces(project) if name.startswith("linter ")}
    for line in warnings(kind, os.getcwd(), {name[len("linter "):]: found for name, found in linters.items()}):
        out(line)
    out("next: fix the %d missing items by hand" % missing if missing else "next: nothing is missing on this computer")
    return 1 if missing else 0


def run(out):
    project = work_project()
    if project is not None:
        return run_work(project, out)
    missing = 0
    for name, found, how in tools() + pieces():
        if found:
            out("present  %-20s %s" % (name, found))
        else:
            missing += 1
            out("missing  %-20s %s" % (name, how))
    kind = system()
    for line in environment(kind):
        out(line)
    linters = {t: shutil.which(t) for _, (_, names) in LINTERS.items() for t in names}
    for line in warnings(kind, os.getcwd(), linters):
        out(line)
    if missing:
        out("next: add the %d missing items" % missing)
    else:
        out("next: nothing is missing on this computer")
    return 1 if missing else 0
