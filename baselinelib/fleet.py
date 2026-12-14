"""fleet: check each project on this computer's watch list, one line each, for the weekly audit; add, remove and list what is watched."""
import os
from pathlib import Path

from . import checks
from .project import Project, UsageError, write_lf


def list_file():
    """The watch list: one project folder per line, kept per computer so the public rules name none of the owner's projects."""
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base and os.path.isabs(base) else Path.home() / ".config"
    return root / "baseline" / "projects"


def read_list():
    path = list_file()
    if not path.is_file():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [Path(line) for line in lines if line and not line.startswith("#")]


def _write_list(folders):
    path = list_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_lf(path, "".join("%s\n" % f for f in folders))


def _open(folder):
    try:
        return Project(folder)
    except UsageError:
        return None


def _empty_hint():
    return "no projects are watched on this computer: run baseline fleet add <folder> (watch list: %s)" % list_file()


def add(folders, out):
    """Every folder is checked before any is written or reported, so a refusal changes nothing."""
    listed = read_list()
    notes = []
    for given in folders:
        folder = Path(given).expanduser().resolve()
        if _open(folder) is None:
            raise UsageError("%s is not a git working copy" % given)
        if folder in listed:
            notes.append("already watched: %s" % folder.name)
            continue
        clash = next((f for f in listed if f.name == folder.name), None)
        if clash:
            raise UsageError("%s is already watched as %s; remove it first" % (folder.name, clash))
        listed.append(folder)
        notes.append("added %s" % folder.name)
    _write_list(listed)
    for note in notes:
        out(note)
    return 0


def remove(names, out):
    listed = read_list()
    notes = []
    for given in names:
        match = next((f for f in listed if f.name == given or str(f) == given), None)
        if match is None:
            raise UsageError("%s is not on the watch list" % given)
        listed.remove(match)
        notes.append("removed %s" % match.name)
    _write_list(listed)
    for note in notes:
        out(note)
    return 0


def show(out):
    listed = read_list()
    if not listed:
        out(_empty_hint())
        return 0
    for folder in listed:
        out("%-22s %s" % (folder.name, folder))
    return 0


def run(args, out):
    sub, rest = (args[0], args[1:]) if args else ("", [])
    if sub == "add" and rest:
        return add(rest, out)
    if sub == "remove" and rest:
        return remove(rest, out)
    if sub == "list" and not rest:
        return show(out)
    if args:
        raise UsageError("usage: baseline fleet [list | add <folder>... | remove <name>...]")
    return check(out)


def check(out):
    folders = read_list()
    if not folders:
        raise UsageError(_empty_hint())
    stray = 0
    for folder in folders:
        name = folder.name
        project = _open(folder)
        if project is None:
            out("MISSING  %-22s no git working copy at %s" % (name, folder))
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
    out("fleet: %d of %d projects out of step or not found" % (stray, len(folders)))
    out("next: %s" % ("start one baseline task for each project listed as GAP or ERROR; clone each MISSING one or take it off with baseline fleet remove <name>" if stray else "nothing to fix"))
    return 1 if stray else 0
