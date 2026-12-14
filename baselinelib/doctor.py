"""doctor: list each tool and each per-computer piece as present or missing. It installs nothing."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .lint import LINTERS
from .project import HOME, load_rules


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


def pieces():
    """Per-computer pieces as (name, found detail or None, how a missing one is installed)."""
    hook = baseline_home() / "hooks" / "pre-push"
    return [
        ("baseline copy", str(baseline_home()) if os.access(hook, os.X_OK) else None, INSTALLED),
        ("baseline on PATH", shutil.which("baseline"), INSTALLED),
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


def run(out):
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
