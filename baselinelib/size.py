"""The one size check: no code file over the limit, a warning from the warning line; listed long files may shrink but not grow."""

LIST_FILE = ".baseline-long-files"
HEADER = "# Code files over the size warning line when this list was written: path, tab, lines.\n# A listed file may shrink but not grow. Remove a line when its file is under the warning line.\n"


def line_count(path):
    with open(path, "rb") as handle:
        return sum(1 for _ in handle)


def read_list(project):
    listed = {}
    for line in (project.read(LIST_FILE) or "").splitlines():
        if line.strip() and not line.startswith("#"):
            path, _, count = line.rpartition("\t")
            if path and count.strip().isdigit():
                listed[path] = int(count)
    return listed


def measure(project):
    """Return (long, problems, notes): files over the warning line, failures and warnings.

    A file over the limit must be listed and may not grow.
    A file between the warning line and the limit warns, and may not grow once listed.
    """
    limit, warn = project.rules["size_limit"], project.rules["size_warn_line"]
    listed = read_list(project)
    long = {}
    for rel in project.code_files():
        count = line_count(project.root / rel)
        if count > warn:
            long[rel] = count
    problems, notes = [], []
    for rel, count in sorted(long.items()):
        if rel not in listed:
            if count > limit:
                problems.append("%s has %d lines and is not on the list" % (rel, count))
            else:
                notes.append("%s has %d lines, past the %d-line warning line; split it before it reaches %d" % (rel, count, warn, limit))
        elif count > listed[rel]:
            problems.append("%s grew from %d to %d lines" % (rel, listed[rel], count))
        elif count < listed[rel]:
            notes.append("%s shrank from %d to %d lines; update the list" % (rel, listed[rel], count))
    for rel in sorted(listed):
        if rel not in long:
            notes.append("%s is under the warning line or gone; remove it from the list" % rel)
    return long, problems, notes


def render_list(long):
    return HEADER + "".join("%s\t%d\n" % (p, n) for p, n in sorted(long.items()))
