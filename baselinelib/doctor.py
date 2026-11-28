"""doctor: list each tool and each per-computer piece as present or missing. It installs nothing."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .project import HOME, load_rules


REVIEW_GATE = Path.home() / ".no-mistakes" / "review-gate" / "review-gate.py"
# Claude Code loads personal skills from this folder; a tool that is only a skill has no command to find.
SKILLS = Path.home() / ".claude" / "skills"


def baseline_home():
    return Path(os.environ.get("BASELINE_HOME", str(Path.home() / ".baseline")))


def _git_identity():
    name, email = (subprocess.run(["git", "config", "--global", key], capture_output=True, text=True).stdout.strip()
                   for key in ("user.name", "user.email"))
    return "set" if name and email else None


def pieces():
    """Per-computer pieces as (name, found detail or None)."""
    hook = baseline_home() / "hooks" / "pre-push"
    return [
        ("baseline copy", str(baseline_home()) if os.access(hook, os.X_OK) else None),
        ("baseline on PATH", shutil.which("baseline")),
        ("personal rule file", str(Path.home() / ".claude" / "CLAUDE.md") if (Path.home() / ".claude" / "CLAUDE.md").is_file() else None),
        ("review gate", str(REVIEW_GATE) if REVIEW_GATE.is_file() else None),
        ("git identity", _git_identity()),
        ("infisical", shutil.which("infisical")),
        ("python 3.9 or newer", sys.executable if sys.version_info >= (3, 9) else None),
    ]


def tools():
    """Each tool as (name, found detail or None, where a skill is looked for). A skill tool counts only as an installed skill."""
    rules = load_rules()
    rows = []
    for tool in rules["tools"]:
        if tool in rules["skill_tools"]:
            skill = SKILLS / tool
            rows.append((tool, str(skill) if (skill / "SKILL.md").is_file() else None, "a skill in ~/.claude/skills"))
        else:
            rows.append((tool, shutil.which(tool), None))
    return rows


def run(out):
    rows = tools() + [(name, found, None) for name, found in pieces()]
    missing = 0
    for name, found, sought in rows:
        if found:
            out("present  %-20s %s" % (name, found))
        else:
            missing += 1
            out("missing  %-20s %sinstalled by your dotfiles project, not by baseline" % (name, sought + ", " if sought else ""))
    if missing:
        out("next: add the %d missing items through your dotfiles project" % missing)
    else:
        out("next: nothing is missing on this computer")
    return 1 if missing else 0
