"""coverage: do the lines a change adds or edits run in the tests?

The reader counts the change's coverable lines against the default branch and lists each untested file:line.
Totals are printed and never gated. The form of the rule lives in rules/rules.json under "coverage": "report"
only lists, "refuse" also fails a change whose share of run lines is under min_changed_percent.
A coverage file is LCOV, a Go cover profile or JaCoCo XML, read with the standard library.
"""
import os
import re
import xml.etree.ElementTree as ET

from .picker import _base
from .project import UsageError, git

MARKER = "baseline:no-cover"
HUNK_RE = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")
GO_BLOCK_RE = re.compile(r"^(.+):(\d+)\.(\d+),(\d+)\.(\d+) \d+ (\d+)$")
# The marker counts only inside a comment, so text that merely names it, such as this program's own messages, marks nothing.
MARKER_RE = re.compile(r"(?:#|//|--|/\*|<!--)\s*" + re.escape(MARKER) + r"(?:\s+(.*))?$")


def _add(lines, number, hits):
    lines[number] = max(lines.get(number, 0), hits)


def _lcov(text):
    files, current = {}, None
    for raw in text.splitlines():
        if raw.startswith("SF:"):
            current = files.setdefault(raw[3:].replace("\\", "/"), {})
        elif raw.startswith("DA:") and current is not None:
            parts = raw[3:].split(",")
            _add(current, int(parts[0]), int(parts[1]))
    return files


def _go(text):
    files = {}
    for raw in text.splitlines()[1:]:
        match = GO_BLOCK_RE.match(raw.strip())
        if not match:
            raise UsageError("not a Go cover profile line: %s" % raw)
        name, first, _, last, last_col, count = match.groups()
        first, last = int(first), int(last)
        # A block that ends at column 1 stops before that line's first character, so the line is not part of it.
        if last > first and last_col == "1":
            last -= 1
        lines = files.setdefault(name, {})
        for number in range(first, last + 1):
            _add(lines, number, int(count))
    return files


def _jacoco(text):
    files, root = {}, ET.fromstring(text)
    if root.tag != "report":
        raise UsageError("the XML coverage file is %s, not JaCoCo: write JaCoCo's jacoco.xml, or LCOV" % root.tag)
    for package in root.iter("package"):
        for source in package.iter("sourcefile"):
            name = "%s/%s" % (package.get("name"), source.get("name")) if package.get("name") else source.get("name")
            lines = files.setdefault(name, {})
            for line in source.iter("line"):
                _add(lines, int(line.get("nr")), int(line.get("ci")))
    return files


def read(text):
    """A coverage file as {path: {line: times run}}; only lines the tool counts as coverable are present."""
    head = text.lstrip()
    try:
        if head.startswith("mode:"):
            return _go(head)
        if head.startswith("<"):
            return _jacoco(text)
        if "SF:" in text:
            return _lcov(text)
    except (ET.ParseError, ValueError, TypeError) as error:
        raise UsageError("the coverage file cannot be read: %s" % error)
    raise UsageError("the coverage file is not LCOV, a Go cover profile or JaCoCo XML")


def find(files, rel):
    """The coverage entry for a repository path. Tools write absolute, module or package-relative names, so a
    name matches when one ends at a folder boundary of the other. An exact name wins; then the shortest longer name,
    which is the nearest to the project's top; then the longest shorter name. A deeper file of the same name
    (conftest.py and tests/conftest.py) is never taken for the one asked about."""
    if rel in files:
        return files[rel]
    longer = [n for n in files if n.endswith("/" + rel)]
    if longer:
        return files[min(longer, key=len)]
    shorter = [n for n in files if rel.endswith("/" + n)]
    return files[max(shorter, key=len)] if shorter else None


def changed_lines(root, ref):
    """{path: set of new-side line numbers} the committed HEAD adds or edits since it forked from ref."""
    fork = git(root, "merge-base", "HEAD", ref, check=False)
    if fork.returncode != 0:
        raise UsageError("this branch shares no history with %s" % ref)
    diff = git(root, "-c", "core.quotepath=false", "diff", "-U0", "--no-color", "--no-ext-diff",
               "--src-prefix=a/", "--dst-prefix=b/",
               fork.stdout.strip(), "HEAD").stdout
    changed, path = {}, None
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            path = raw[6:] if raw.startswith("+++ b/") else None
        elif path and (match := HUNK_RE.match(raw)):
            start, count = int(match.group(1)), int(match.group(2) if match.group(2) is not None else 1)
            changed.setdefault(path, set()).update(range(start, start + count))
    return changed


def marks(text):
    """Return (marks, unreasoned): marks maps the anchor line of each baseline:no-cover marker to (reason, set of
    left-out lines); unreasoned lists marker lines with no reason, which leave nothing out.
    A marker after code marks that line. A marker alone on a comment marks the next code line. A marked line that
    ends in a colon or an opening brace marks its body too: the lines indented deeper than it, and for a brace
    the closing line."""
    lines = text.splitlines()
    found, unreasoned = {}, []
    for index, line in enumerate(lines):
        found_marker = MARKER_RE.search(line)
        if not found_marker:
            continue
        reason = (found_marker.group(1) or "").strip().removesuffix("*/").removesuffix("-->").strip()
        if not reason:
            unreasoned.append(index + 1)
            continue
        code = line[:found_marker.start()].rstrip()
        anchor = index
        if not code.strip():
            anchor = next((i for i in range(index + 1, len(lines)) if lines[i].strip()), None)
            if anchor is None:
                continue
            code = lines[anchor].rstrip()
        left = {anchor + 1}
        if code.endswith((":", "{")):
            indent = len(lines[anchor]) - len(lines[anchor].lstrip())
            end = len(lines)
            for i in range(anchor + 1, len(lines)):
                if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= indent:
                    end = i
                    break
                left.add(i + 1)
            # LLVM and V8 count the closing brace as a line of the block.
            if code.endswith("{") and end < len(lines) and lines[end].lstrip().startswith("}"):
                left.add(end + 1)
        found[anchor + 1] = (reason, left)
    return found, unreasoned


def measure(p, ref, files):
    """Score the change against a coverage file read into files. Returns a dict of the facts the report prints."""
    untested, left_out, unreasoned, absent = [], [], [], []
    run = coverable = 0
    for rel, lines in sorted(changed_lines(p.root, ref).items()):
        if not p.is_code(rel):
            continue
        entry = find(files, rel)
        if entry is None:
            absent.append(rel)
            continue
        text = p.read(rel) or ""
        found, bad = marks(text)
        unreasoned += [(rel, n) for n in bad]
        for anchor, (reason, left) in sorted(found.items()):
            hit = sorted(n for n in left & lines if n in entry)
            if hit:
                left_out.append((rel, anchor, reason, len(hit)))
        skipped = set().union(*(left for _, left in found.values())) if found else set()
        for number in sorted(n for n in lines if n in entry and n not in skipped):
            coverable += 1
            if entry[number] > 0:
                run += 1
            else:
                untested.append((rel, number))
    total_lines = sum(len(f) for f in files.values())
    total_run = sum(1 for f in files.values() for hits in f.values() if hits > 0)
    return {"run": run, "coverable": coverable, "untested": untested, "left_out": left_out,
            "unreasoned": unreasoned, "absent": absent, "total": (total_run, total_lines)}


def report(facts):
    """The lines the command prints; the totals are information, never a verdict."""
    run, coverable = facts["run"], facts["coverable"]
    marked = sum(n for *_, n in facts["left_out"])
    if coverable == 0:
        head = "coverage: no coverable changed lines"
    else:
        head = "coverage: %d of %d changed lines run by a test (%.1f%%)" % (run, coverable, 100.0 * run / coverable)
    if marked:
        head += ", %d left out by %s" % (marked, MARKER)
    out = [head]
    out += ["untested: %s:%d" % item for item in facts["untested"]]
    out += ["marked: %s:%d %s (%d line%s)" % (rel, anchor, reason, n, "" if n == 1 else "s")
            for rel, anchor, reason, n in facts["left_out"]]
    out += ["no reason: %s:%d %s needs a reason, so it leaves nothing out" % (rel, n, MARKER) for rel, n in facts["unreasoned"]]
    if facts["absent"]:
        out.append("note: not in the coverage file: %s" % ", ".join(facts["absent"]))
    total_run, total = facts["total"]
    if total:
        out.append("total: %.1f%% of %d lines in the coverage file run; printed, never gated" % (100.0 * total_run / total, total))
    if facts["untested"]:
        out.append("next: test the intent each untested line serves, delete it when no intent needs it, or mark it "
                   "%s <reason>; never write a test only to cover a line" % MARKER)
    return out


def form(p):
    """The rule's form for this project: a work project lists untested lines and never refuses, whatever the form is."""
    return p.rules["work"]["coverage_form"] if p.is_work() else p.rules["coverage"]["form"]


def gated(p, facts):
    """True when the rule's form refuses this change: form refuse and a share under min_changed_percent."""
    rule = p.rules["coverage"]
    if form(p) != "refuse" or facts["coverable"] == 0:
        return False
    return 100.0 * facts["run"] / facts["coverable"] < rule["min_changed_percent"]


def coverage_path(p):
    """The profile's coverage_file as a path, or None when the profile names none or says none: <reason>."""
    value = p.profile().get("coverage_file")
    if not isinstance(value, str) or not value.strip() or value.startswith("none"):
        return None
    return p.root / value


def run(p, base, out):
    """baseline coverage: exit 0 for a report, 1 when the rule's form refuses the change. When it cannot measure, the
    report form prints a note and exits 0, as the gate does, so a broken setup never turns a project's checks red;
    the refuse form exits 2."""
    try:
        return _measure(p, base, out)
    except UsageError as error:
        if form(p) != "report":
            raise
        out("note: coverage not measured: %s" % error)
        return 0


def _measure(p, base, out):
    path = coverage_path(p)
    if path is None:
        raise UsageError("the profile names no coverage_file to read: add coverage_file to .baseline/profile.json")
    if not path.is_file():
        raise UsageError("the coverage file %s is not there: run the tests with coverage first" % os.path.relpath(path, p.root))
    ref, tried = _base(p.root, base)
    if ref is None:
        raise UsageError("no base branch resolves (tried %s)" % ", ".join(tried))
    facts = measure(p, ref, read(path.read_text(errors="replace")))
    for line in report(facts):
        out(line)
    return 1 if gated(p, facts) else 0
