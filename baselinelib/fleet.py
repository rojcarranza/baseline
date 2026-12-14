"""fleet: check each project on this computer's watch list, one line each, for the weekly audit; add, remove and list what is watched."""
import os
from pathlib import Path

from . import checks
from .project import Project, UsageError, git, write_lf


class Refused(Exception):
    """A request the list cannot honor; it is reported on its own line and exits 1, leaving the list as it was."""


def list_file():
    """The watch list: one project folder per line, kept per computer so the public rules name none of the owner's projects."""
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base and os.path.isabs(base) else Path.home() / ".config"
    return root / "baseline" / "projects"


def _homes():
    # HOME can sit behind a link (a temp home under /var on macOS) or have a short name on Windows, so a resolved folder is also tried against the resolved home.
    home = Path.home()
    return [home, home.resolve()]


def _entry(line):
    text = line.strip()
    if not text or text.startswith("#"):
        return None
    # Resolved so every folder prints in one form even when HOME sits behind a link; resolve needs no existing folder.
    return (Path.home() / text[2:] if text.startswith("~/") else Path(text)).resolve()


def _lines():
    path = list_file()
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def read_list():
    return [e for e in (_entry(line) for line in _lines()) if e is not None]


def _stored(folder):
    for home in _homes():
        try:
            return "~/" + folder.relative_to(home).as_posix()
        except ValueError:
            continue
    return str(folder)


def _write_lines(lines):
    """Written whole beside the list and renamed over it, so a crash never leaves half a list; comments stay as written."""
    path = list_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(path.name + ".tmp")
    write_lf(scratch, "".join(line + "\n" for line in lines))
    os.replace(scratch, path)


def _main_clone(folder):
    """The top of the main working copy: a subfolder, a gate run worktree or a task worktree gives its main clone."""
    common = git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir", check=False)
    if common.returncode != 0:
        return None
    path = Path(common.stdout.strip())
    if path.name == ".git":
        return path.parent.resolve()
    top = git(folder, "rev-parse", "--show-toplevel", check=False)
    return Path(top.stdout.strip()).resolve() if top.returncode == 0 else None


def _open(folder):
    try:
        return Project(folder)
    except UsageError:
        return None


def _count(folders):
    return "fleet list: %d project%s on this computer" % (len(folders), "" if len(folders) == 1 else "s")


def _empty_hint():
    return "no project is listed on this computer: run baseline fleet add <folder> (watch list: %s)" % list_file()


def _labels(folders):
    """A project's name is its folder's name; two entries with one name show their folders."""
    names = [f.name for f in folders]
    return [f.name if names.count(f.name) == 1 else "%s (%s)" % (f.name, f) for f in folders]


def add(folders, out):
    lines = _lines()
    listed = [e.resolve() for e in read_list()]
    notes = []
    for given in folders or ["."]:
        start = Path(given).expanduser().resolve()
        clone = _main_clone(start) if start.is_dir() else None
        if clone is None:
            raise Refused("%s is not inside a git working copy" % given)
        if clone in listed:
            notes.append("already listed: %s %s" % (clone.name, clone))
            continue
        listed.append(clone)
        lines.append(_stored(clone))
        notes.append("added %s %s" % (clone.name, clone))
    _write_lines(lines)
    for note in notes:
        out(note)
    out(_count(listed))
    return 0


def remove(names, out):
    lines = _lines()
    entries = [(i, _entry(line)) for i, line in enumerate(lines) if _entry(line) is not None]
    dropped, notes = set(), []
    for given in names:
        by_name = [(i, e) for i, e in entries if e.name == given and i not in dropped]
        where = Path(given).expanduser().resolve()
        by_path = [(i, e) for i, e in entries if e.resolve() in (where, _main_clone(where)) and i not in dropped]
        found = by_name or by_path
        if len(found) > 1:
            raise Refused("%s matches %d entries, so none is removed: %s" % (given, len(found), ", ".join(str(e) for _, e in found)))
        if not found:
            raise Refused("%s is not on the watch list" % given)
        dropped.add(found[0][0])
        notes.append("removed %s %s; the project itself is unchanged" % (found[0][1].name, found[0][1]))
    _write_lines([line for i, line in enumerate(lines) if i not in dropped])
    for note in notes:
        out(note)
    out(_count([e for i, e in entries if i not in dropped]))
    return 0


def show(out):
    listed = read_list()
    if not listed:
        out(_empty_hint())
        return 0
    for label, folder in zip(_labels(listed), listed):
        out("%-22s %s%s" % (label, folder, "" if folder.is_dir() else "  MISSING"))
    out(_count(listed))
    return 0


def run(args, out):
    sub, rest = (args[0], args[1:]) if args else ("", [])
    try:
        if sub == "add":
            return add(rest, out)
        if sub == "remove" and rest:
            return remove(rest, out)
        if sub == "list" and not rest:
            return show(out)
        if args:
            raise UsageError("usage: baseline fleet [list | add [folder]... | remove <name or folder>...]")
        return check(out)
    except Refused as refusal:
        out("error: %s" % refusal)
        return 1


def check(out):
    folders = read_list()
    if not folders:
        out(_empty_hint())
        return 0
    stray = 0
    for name, folder in zip(_labels(folders), folders):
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
