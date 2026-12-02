"""fleet: check every project on the fleet list in rules/rules.json, one line each, for the weekly audit."""
import os
from pathlib import Path

from . import checks
from .project import Project, UsageError, load_rules


def projects_home():
    return Path(os.environ.get("BASELINE_PROJECTS", str(Path.home() / "Dev" / "github.com" / "rojcarranza")))


def run(out):
    names = load_rules().get("fleet_projects")
    if not isinstance(names, list) or not names:
        raise UsageError("fleet_projects is missing or empty in rules/rules.json")
    home = projects_home()
    stray = 0
    for name in names:
        folder = home / name
        try:
            project = Project(folder)
        except UsageError:
            out("MISSING  %-22s no git working copy at %s" % (name, folder))
            stray += 1
            continue
        results = checks.run(project)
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
    out("next: %s" % ("start one baseline task for each project listed as GAP or MISSING" if stray else "nothing to fix"))
    return 1 if stray else 0
