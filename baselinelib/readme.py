"""README.md carries the seven working rules between two markers, produced from rules/rules.json."""
import re

from .project import HOME, load_rules, write_lf

START, END = "<!-- baseline:rules:start -->", "<!-- baseline:rules:end -->"
GATE_WORDS = "<this project's gate command>"


def expected(rules):
    items = ["%d. %s" % (i, r.replace("{gate}", GATE_WORDS)) for i, r in enumerate(rules["working_rules"], 1)]
    return "\n".join(items) + "\n"


def run(path, write, out):
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(START) + r"\n(.*?)" + re.escape(END), re.S)
    match = pattern.search(text)
    if not match:
        out("error: %s has no %s ... %s markers" % (path.name, START, END))
        return 2
    want = expected(load_rules())
    if match.group(1) == want:
        out("README rules match rules/rules.json")
        return 0
    if write:
        write_lf(path, text[:match.start(1)] + want + text[match.end(1):])
        out("README rules rewritten from rules/rules.json")
        return 0
    out("README rules differ from rules/rules.json")
    for line in sorted(set(match.group(1).splitlines()) ^ set(want.splitlines())):
        out("  differs: " + line)
    out("next: run baseline readme --write")
    return 1
