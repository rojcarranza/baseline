"""The one size check: no code file over the limit; listed long files may shrink but not grow."""

LIST_FILE = ".baseline-long-files"
HEADER = "# Code files over the size limit when this list was written: path, tab, lines.\n# A listed file may shrink but not grow. Remove a line when its file is under the limit.\n"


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
    """Return (over, problems, notes): files over the limit, failures and shrink notes."""
    limit = project.rules["size_limit"]
    listed = read_list(project)
    over = {}
    for rel in project.code_files():
        count = line_count(project.root / rel)
        if count > limit:
            over[rel] = count
    problems, notes = [], []
    for rel, count in sorted(over.items()):
        if rel not in listed:
            problems.append("%s has %d lines and is not on the list" % (rel, count))
        elif count > listed[rel]:
            problems.append("%s grew from %d to %d lines" % (rel, listed[rel], count))
        elif count < listed[rel]:
            notes.append("%s shrank from %d to %d lines; update the list" % (rel, listed[rel], count))
    for rel in sorted(listed):
        if rel not in over:
            notes.append("%s is under the limit or gone; remove it from the list" % rel)
    return over, problems, notes


def render_list(over):
    return HEADER + "".join("%s\t%d\n" % (p, n) for p, n in sorted(over.items()))
