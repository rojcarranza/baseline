"""fleet: check every project on the fleet list in rules/rules.json, one line each, for the weekly audit."""
import os
from pathlib import Path

from . import checks
from .project import Project, UsageError, load_rules


def project_folders():
    """Folders searched for each project, in order: BASELINE_PROJECTS (separated like PATH) or the owner's two places."""
    given = os.environ.get("BASELINE_PROJECTS")
    if given:
        return [Path(f) for f in given.split(os.pathsep) if f]
    home = Path.home()
    return [home / "Dev" / "github.com" / "rojcarranza", home / "Library" / "Application Support" / "infinitary" / "fleet"]


def _open(folder):
    try:
        return Project(folder)
    except UsageError:
        return None


def run(out):
    names = load_rules().get("fleet_projects")
    if not isinstance(names, list) or not names:
        raise UsageError("fleet_projects is missing or empty in rules/rules.json")
    folders = project_folders()
    stray = 0
    for name in names:
        project = next((found for found in (_open(f / name) for f in folders) if found), None)
        if project is None:
            out("MISSING  %-22s no git working copy in %s" % (name, ", ".join(str(f) for f in folders)))
            stray += 1
            continue
        try:
            results = checks.run(project)
        except Exception as error:  # one project's unreadable profile must not hide the rest
            out("ERROR    %-22s %s: %s" % (name, type(error).__name__, error))
            stray += 1
            continue
        gaps = [r[1] for r in results if r[2] == checks.GAP]
        warnings = [r[1] for r in results if r[2] == checks.WARNING]
        if gaps:
            stray += 1
            out("GAP      %-22s %s" % (name, ", ".join(gaps)))
        elif warnings:
            out("WARNING  %-22s %s" % (name, ", ".join(warnings)))
        else:
            out("OK       %s" % name)
    out("fleet: %d of %d projects out of step or not found" % (stray, len(names)))
    out("next: %s" % ("start one baseline task for each project listed as GAP or ERROR; clone each MISSING one or add its folder to BASELINE_PROJECTS" if stray else "nothing to fix"))
    return 1 if stray else 0
