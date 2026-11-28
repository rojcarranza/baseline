"""The marked baseline block in AGENTS.md: the only part of a shared file the program writes."""
import re

BLOCK_RE = re.compile(
    r"<!-- baseline:start v(\d+) - kept current by baseline -->\n.*?<!-- baseline:end -->\n?", re.S)


def render(rules, gate):
    lines = ["<!-- baseline:start v%d - kept current by baseline -->" % rules["version"], "## Working rules"]
    lines += ["- " + r.replace("{gate}", gate) for r in rules["working_rules"]]
    lines.append("<!-- baseline:end -->")
    return "\n".join(lines) + "\n"


def find(text):
    """Return (version, matched text) of the block, or None."""
    m = BLOCK_RE.search(text or "")
    return (int(m.group(1)), m.group(0)) if m else None


def replace(text, rules, gate):
    new = render(rules, gate)
    if BLOCK_RE.search(text):
        return BLOCK_RE.sub(lambda _: new, text, count=1)
    marker = "## Project rules"
    if marker in text:
        return text.replace(marker, new + marker, 1)
    return text.rstrip("\n") + "\n" + new


def has_placeholders(text):
    return bool(re.search(r"<(Project name|One paragraph|folder>|how to run|how to test|Rules that are)", text))
