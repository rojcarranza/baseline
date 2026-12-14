"""The marked baseline block in AGENTS.md: the only part of a shared file the program writes."""
import re

BLOCK_RE = re.compile(
    r"<!-- baseline:start v(\d+) - kept current by baseline -->\n.*?<!-- baseline:end -->\n?", re.S)


def working_rules(rules, profile):
    """The working rules a project's block carries. A public project that says it uses no secrets gets no Infisical line.
    The test rules are named by the profile's test_rules (a path or address in the project, or none to leave them to
    the project), else by the public address when the profile says public, else by the owner's own copy."""
    found = []
    for rule in rules["working_rules"]:
        if rule == rules["block"]["secrets_rule"] and profile.get("public") is True and profile.get("uses_secrets") is False:
            continue
        if rule == rules["block"]["test_rules_rule"]:
            named = profile.get("test_rules")
            if named is None and profile.get("public") is True:
                named = rules["block"]["public_test_rules"]
            if named == "none":
                continue
            if isinstance(named, str) and named:
                rule = rule.replace(rules["block"]["private_test_rules"], named if "://" in named else "`%s`" % named)
        found.append(rule)
    return found


def render(rules, profile=None):
    lines = ["<!-- baseline:start v%d - kept current by baseline -->" % rules["version"], "## Working rules"]
    lines += ["- " + r for r in working_rules(rules, profile or {})]
    lines.append("<!-- baseline:end -->")
    return "\n".join(lines) + "\n"


def find(text):
    """Return (version, matched text) of the block, or None."""
    m = BLOCK_RE.search(text or "")
    return (int(m.group(1)), m.group(0)) if m else None


def replace(text, rules, profile=None):
    new = render(rules, profile)
    if BLOCK_RE.search(text):
        return BLOCK_RE.sub(lambda _: new, text, count=1)
    marker = "## Project rules"
    if marker in text:
        return text.replace(marker, new + marker, 1)
    return text.rstrip("\n") + "\n" + new


def has_placeholders(text):
    return bool(re.search(r"<(Project name|One paragraph|folder>|how to run|how to test|Rules that are)", text))
